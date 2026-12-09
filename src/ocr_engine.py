"""Bilingual (Hindi + English) OCR engine with CUDA GPU / multi-threaded CPU support."""

import os
import re
import threading
import unicodedata
from dataclasses import dataclass
from typing import Any, Optional

import easyocr
import fitz
import torch

from src.docx_builder import PageContent, TextBlock
from src.preprocessor import detect_table_regions, preprocess_scan_image, render_page_bgr

SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?%।])")
MULTI_SPACE_RE = re.compile(r"\s{2,}")
DEVANAGARI_LETTER_RE = re.compile(r"[\u0900-\u0965\u0970-\u097F]")
DEVANAGARI_DIGITS_MAP = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass(frozen=True)
class HardwareProfile:
    """Detected local inference accelerator and CPU configuration."""

    use_gpu: bool
    device: str
    device_label: str
    cpu_threads: int


def detect_hardware() -> HardwareProfile:
    """Detect NVIDIA CUDA GPU or fall back to multi-threaded CPU."""
    cpu_threads = max(1, os.cpu_count() or 4)
    if torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)
        return HardwareProfile(
            use_gpu=True,
            device="cuda",
            device_label=f"GPU ({gpu_name})",
            cpu_threads=cpu_threads,
        )

    torch.set_num_threads(cpu_threads)
    return HardwareProfile(
        use_gpu=False,
        device="cpu",
        device_label=f"CPU ({cpu_threads} threads)",
        cpu_threads=cpu_threads,
    )


_READER_LOCK = threading.Lock()
_CACHED_READER: Optional[easyocr.Reader] = None
_CACHED_HW: Optional[HardwareProfile] = None


def get_hardware_profile() -> HardwareProfile:
    """Return cached hardware profile without forcing model weight load."""
    global _CACHED_HW
    if _CACHED_HW is None:
        _CACHED_HW = detect_hardware()
    return _CACHED_HW


def get_ocr_reader() -> tuple[easyocr.Reader, HardwareProfile]:
    """Lazily initialize and cache the EasyOCR bilingual (hi + en) reader."""
    global _CACHED_READER, _CACHED_HW
    with _READER_LOCK:
        if _CACHED_HW is None:
            _CACHED_HW = detect_hardware()
        if _CACHED_READER is None:
            _CACHED_READER = easyocr.Reader(
                ["hi", "en"],
                gpu=_CACHED_HW.use_gpu,
                verbose=False,
            )
        return _CACHED_READER, _CACHED_HW


def clean_ocr_text(raw: str) -> str:
    """Normalize Devanagari Unicode and clean stray OCR spacing."""
    normalized = unicodedata.normalize("NFC", raw or "")
    collapsed = MULTI_SPACE_RE.sub(" ", normalized).strip()
    cleaned = SPACE_BEFORE_PUNCT_RE.sub(r"\1", collapsed)
    if not DEVANAGARI_LETTER_RE.search(cleaned):
        cleaned = cleaned.translate(DEVANAGARI_DIGITS_MAP)
    return cleaned


def is_scanned_page(page: fitz.Page) -> bool:
    """Determine whether a PDF page requires image OCR instead of native text extraction."""
    raw_text = (page.get_text("text") or "").strip()
    if len(raw_text) < 30:
        return True

    page_area = max(1.0, float(page.rect.width * page.rect.height))
    largest_img_ratio = 0.0
    for info in page.get_image_info(xrefs=False):
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        w = max(0.0, float(bbox[2]) - float(bbox[0]))
        h = max(0.0, float(bbox[3]) - float(bbox[1]))
        largest_img_ratio = max(largest_img_ratio, (w * h) / page_area)

    return largest_img_ratio >= 0.45 and len(raw_text) < 250


def _extract_native_page(page: fitz.Page, page_index: int) -> PageContent:
    """Extract structured native text blocks and tables from a digital PDF page."""
    native_tables: list[list[list[str]]] = []
    table_rects: list[fitz.Rect] = []

    if hasattr(page, "find_tables"):
        try:
            found = page.find_tables()
            for tbl in found.tables:
                extracted = tbl.extract()
                if extracted:
                    native_tables.append(
                        [[(cell or "").strip() for cell in row] for row in extracted]
                    )
                    table_rects.append(fitz.Rect(tbl.bbox))
        except Exception:
            native_tables = []
            table_rects = []

    blocks: list[TextBlock] = []
    text_dict: dict[str, Any] = page.get_text("dict")
    for blk in text_dict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for line in blk.get("lines", []):
            bbox = line.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            line_rect = fitz.Rect(bbox)
            if any(line_rect.intersects(tr) for tr in table_rects):
                continue
            line_text = "".join(span.get("text", "") for span in line.get("spans", []))
            cleaned = clean_ocr_text(line_text)
            if not cleaned:
                continue
            blocks.append(
                TextBlock(
                    x1=float(bbox[0]),
                    y1=float(bbox[1]),
                    x2=float(bbox[2]),
                    y2=float(bbox[3]),
                    text=cleaned,
                    confidence=1.0,
                )
            )

    return PageContent(
        page_index=page_index,
        width=float(page.rect.width),
        height=float(page.rect.height),
        blocks=blocks,
        tables=[],
        native_tables=native_tables,
    )


def extract_page_content(
    page: fitz.Page,
    page_index: int,
    total_pages: int,
    force_ocr: bool = False,
    dpi: int = 300,
    progress_cb: Optional[Any] = None,
) -> tuple[PageContent, bool]:
    """Extract editable PageContent via OCR (scanned) or native text (digital).

    Returns (PageContent, used_ocr).
    """
    if not force_ocr and not is_scanned_page(page):
        if progress_cb:
            progress_cb(
                stage="extracting_digital",
                message=(
                    f"Extracting Digital Text & Tables (Page {page_index + 1}/{total_pages})..."
                ),
                current_page=page_index + 1,
                total_pages=total_pages,
            )
        return _extract_native_page(page, page_index), False

    if progress_cb:
        progress_cb(
            stage="rendering",
            message=f"Rendering Page {page_index + 1}/{total_pages} at {dpi} DPI...",
            current_page=page_index + 1,
            total_pages=total_pages,
        )
    bgr_img = render_page_bgr(page, dpi=dpi)

    if progress_cb:
        progress_cb(
            stage="preprocessing",
            message=(
                f"Preprocessing Page {page_index + 1}/{total_pages} "
                "(deskew, denoise, contrast)..."
            ),
            current_page=page_index + 1,
            total_pages=total_pages,
        )
    enhanced_bgr, enhanced_gray, _skew_deg = preprocess_scan_image(bgr_img)
    tables = detect_table_regions(enhanced_gray)

    reader, hw = get_ocr_reader()
    if progress_cb:
        progress_cb(
            stage="ocr",
            message=(
                f"Extracting Hindi/English Text via {hw.device_label} "
                f"(Page {page_index + 1}/{total_pages})..."
            ),
            current_page=page_index + 1,
            total_pages=total_pages,
        )

    batch_size = 8 if hw.use_gpu else 4
    results = reader.readtext(enhanced_bgr, detail=1, paragraph=False, batch_size=batch_size)

    blocks: list[TextBlock] = []
    for quad, raw_text, conf in results:
        if float(conf) < 0.12:
            continue
        cleaned = clean_ocr_text(raw_text)
        if not cleaned:
            continue
        xs = [float(pt[0]) for pt in quad]
        ys = [float(pt[1]) for pt in quad]
        blocks.append(
            TextBlock(
                x1=min(xs),
                y1=min(ys),
                x2=max(xs),
                y2=max(ys),
                text=cleaned,
                confidence=float(conf),
            )
        )

    img_h, img_w = enhanced_gray.shape[:2]
    return (
        PageContent(
            page_index=page_index,
            width=float(img_w),
            height=float(img_h),
            blocks=blocks,
            tables=tables,
            native_tables=[],
        ),
        True,
    )
