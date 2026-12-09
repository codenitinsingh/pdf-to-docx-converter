"""Offline PDF-to-DOCX conversion orchestrator with scan detection & OCR."""

import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import fitz  # PyMuPDF

from src.docx_builder import PageContent, build_docx_from_pages
from src.ocr_engine import extract_page_content, get_hardware_profile


class ConversionError(Exception):
    """Base error for PDF validation and conversion failures."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class InvalidPDFError(ConversionError):
    """Raised when the uploaded file is not a valid or non-empty PDF."""

    def __init__(self, message: str = "The uploaded file is corrupted or not a valid PDF.") -> None:
        super().__init__(message, status_code=400)


class EncryptedPDFError(ConversionError):
    """Raised when a PDF is password-protected and cannot be unlocked."""

    def __init__(
        self,
        message: str = "This PDF is password-protected. Enter the PDF password and try again.",
    ) -> None:
        super().__init__(message, status_code=422)


@dataclass(frozen=True)
class ConversionResult:
    """Metadata produced by a successful PDF-to-DOCX conversion."""

    output_path: Path
    page_count: int
    output_size_bytes: int
    ocr_pages: int
    digital_pages: int
    device_label: str


ProgressCallback = Callable[..., None]


def open_and_validate_pdf(pdf_path: Path, password: Optional[str] = None) -> fitz.Document:
    """Validate PDF integrity and encryption status, returning an open fitz.Document."""
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise InvalidPDFError("Uploaded file is empty.")

    with pdf_path.open("rb") as fh:
        header = fh.read(5)
    if header != b"%PDF-":
        raise InvalidPDFError("Invalid file format: missing PDF header signature.")

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as exc:
        raise InvalidPDFError(f"Could not open PDF file (it may be corrupted): {exc}") from exc

    if doc.needs_pass and (not password or not doc.authenticate(password)):
        doc.close()
        raise EncryptedPDFError()

    if doc.page_count <= 0:
        doc.close()
        raise InvalidPDFError("The PDF contains zero pages.")

    return doc


def convert_pdf_to_docx(
    pdf_path: Path,
    output_path: Path,
    password: Optional[str] = None,
    mode: str = "auto",
    dpi: int = 300,
    progress_cb: Optional[ProgressCallback] = None,
) -> ConversionResult:
    """Convert a scanned or digital PDF into a 100% editable Word (.docx) document."""
    doc = open_and_validate_pdf(pdf_path, password=password)
    force_ocr = mode.lower() == "ocr"
    hw = get_hardware_profile()

    pages_content: list[PageContent] = []
    ocr_pages = 0
    digital_pages = 0

    try:
        total_pages = doc.page_count
        for idx in range(total_pages):
            page = doc[idx]
            content, used_ocr = extract_page_content(
                page=page,
                page_index=idx,
                total_pages=total_pages,
                force_ocr=force_ocr,
                dpi=dpi,
                progress_cb=progress_cb,
            )
            pages_content.append(content)
            if used_ocr:
                ocr_pages += 1
            else:
                digital_pages += 1
    finally:
        doc.close()

    if progress_cb:
        progress_cb(
            stage="building_docx",
            message="Building Editable DOCX (Noto Sans Devanagari + Poppins)...",
            current_page=len(pages_content),
            total_pages=len(pages_content),
        )

    build_docx_from_pages(pages_content, output_path)

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise ConversionError("Conversion produced an empty DOCX file.", status_code=500)

    return ConversionResult(
        output_path=output_path,
        page_count=len(pages_content),
        output_size_bytes=output_path.stat().st_size,
        ocr_pages=ocr_pages,
        digital_pages=digital_pages,
        device_label=hw.device_label,
    )


def cleanup_directory(path: Path) -> None:
    """Safely remove a temporary working directory."""
    shutil.rmtree(path, ignore_errors=True)


def cleanup_stale_jobs(temp_root: Path, max_age_seconds: int = 900) -> int:
    """Delete leftover temporary job directories older than max_age_seconds."""
    if not temp_root.exists():
        return 0

    now = time.time()
    removed = 0
    for child in temp_root.iterdir():
        if not child.is_dir() or not child.name.startswith("pdf2docx_"):
            continue
        try:
            age = now - child.stat().st_mtime
            if age >= max_age_seconds:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed
