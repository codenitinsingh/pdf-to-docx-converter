"""Automated test suite for the offline bilingual PDF-to-DOCX converter."""

import time
from io import BytesIO
from pathlib import Path
from typing import Optional

import cv2
import fitz
import numpy as np
import pytest
from docx import Document
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from src.app import TEMP_ROOT, app
from src.docx_builder import (
    ENGLISH_FONT,
    HINDI_FONT,
    PageContent,
    TextBlock,
    build_docx_from_pages,
    split_script_runs,
)
from src.preprocessor import detect_table_regions, preprocess_scan_image


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def make_sample_pdf(password: Optional[str] = None) -> bytes:
    """Create a small digital PDF with English + Devanagari text."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Offline PDF to DOCX Test Report", fontsize=16)
    page.insert_text(
        (72, 110),
        "This paragraph verifies native text and font styling extraction.",
        fontsize=11,
    )

    page.draw_rect(fitz.Rect(72, 140, 320, 200))
    page.draw_line((196, 140), (196, 200))
    page.draw_line((72, 170), (320, 170))
    page.insert_text((80, 160), "Item", fontsize=10)
    page.insert_text((204, 160), "Status", fontsize=10)
    page.insert_text((80, 190), "Converter", fontsize=10)
    page.insert_text((204, 190), "Offline OK", fontsize=10)

    if password:
        buf = doc.tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=password,
            owner_pw=password,
        )
    else:
        buf = doc.tobytes()
    doc.close()
    return buf


def make_scanned_image_pdf(text: str = "OFFLINE OCR TEST 2026") -> bytes:
    """Render clean high-contrast text into a raster image PDF with zero selectable text."""
    canvas = np.full((500, 1400, 3), 255, dtype=np.uint8)
    cv2.putText(
        canvas,
        text,
        (70, 180),
        cv2.FONT_HERSHEY_SIMPLEX,
        2.0,
        (15, 15, 15),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        "Editable DOCX Output",
        (70, 310),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.5,
        (20, 20, 20),
        3,
        cv2.LINE_AA,
    )
    ok, png_buf = cv2.imencode(".png", canvas)
    assert ok

    doc = fitz.open()
    page = doc.new_page(width=700, height=250)
    page.insert_image(page.rect, stream=png_buf.tobytes())
    raw = doc.tobytes()
    doc.close()
    return raw


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["offline"] is True
    assert "deviceLabel" in body
    assert "easyocr" in body["ocrEngine"]


def test_index_serves_html(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "PDF to Word (.docx) Converter" in resp.text


def test_script_splitting_and_bilingual_fonts(tmp_path: Path) -> None:
    sample = "आवेदन संख्या APP-2026 जमा करें"
    runs = split_script_runs(sample)
    assert any(is_hi and "आवेदन" in seg for seg, is_hi in runs)
    assert any((not is_hi) and "APP-2026" in seg for seg, is_hi in runs)

    out_docx = tmp_path / "bilingual.docx"
    page = PageContent(
        page_index=0,
        width=1000.0,
        height=1400.0,
        blocks=[
            TextBlock(x1=100, y1=100, x2=800, y2=140, text=sample),
        ],
        tables=[],
        native_tables=[],
    )
    build_docx_from_pages([page], out_docx)

    doc = Document(str(out_docx))
    assert len(doc.inline_shapes) == 0
    para = doc.paragraphs[0]
    assert para.text == sample
    fonts_used = []
    for run in para.runs:
        r_fonts = run._element.rPr.find(qn("w:rFonts"))
        fonts_used.append((run.text, r_fonts.get(qn("w:cs")), r_fonts.get(qn("w:ascii"))))
    assert any("आवेदन" in txt and cs == HINDI_FONT for txt, cs, _ in fonts_used)
    assert any("APP-2026" in txt and asc == ENGLISH_FONT for txt, _, asc in fonts_used)


def test_opencv_preprocess_and_table_detection() -> None:
    img = np.full((600, 800, 3), 245, dtype=np.uint8)
    # Draw a 2x2 bordered table
    cv2.rectangle(img, (80, 100), (700, 400), (10, 10, 10), 3)
    cv2.line(img, (80, 250), (700, 250), (10, 10, 10), 3)
    cv2.line(img, (390, 100), (390, 400), (10, 10, 10), 3)

    enhanced_bgr, enhanced_gray, _angle = preprocess_scan_image(img)
    assert enhanced_bgr.shape == img.shape
    tables = detect_table_regions(enhanced_gray)
    assert len(tables) == 1
    assert len(tables[0].row_ys) >= 3
    assert len(tables[0].col_xs) >= 3


def test_convert_valid_dummy_pdf_and_cleanup(client: TestClient) -> None:
    pdf_bytes = make_sample_pdf()
    resp = client.post(
        "/convert",
        files={"file": ("sample-report.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 200
    assert resp.headers.get("X-Page-Count") == "1"
    assert resp.content[:2] == b"PK"

    docx_doc = Document(BytesIO(resp.content))
    assert len(docx_doc.inline_shapes) == 0
    full_text = "\n".join(p.text for p in docx_doc.paragraphs)
    for table in docx_doc.tables:
        for row in table.rows:
            full_text += "\n" + " ".join(cell.text for cell in row.cells)

    assert "Offline PDF to DOCX Test Report" in full_text
    assert "Offline OK" in full_text

    leftovers = [p for p in Path(TEMP_ROOT).glob("pdf2docx_*") if p.is_dir()]
    assert leftovers == []


def test_scanned_pdf_async_ocr_job_pipeline(client: TestClient) -> None:
    scanned_pdf = make_scanned_image_pdf("OFFLINE OCR TEST 2026")
    start_resp = client.post(
        "/api/convert",
        files={"file": ("scanned-page.pdf", scanned_pdf, "application/pdf")},
        data={"mode": "ocr"},
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["jobId"]

    snapshot = None
    for _ in range(360):
        poll = client.get(f"/api/jobs/{job_id}")
        assert poll.status_code == 200
        snapshot = poll.json()
        if snapshot["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)

    assert snapshot is not None
    assert snapshot["status"] == "completed", snapshot
    assert snapshot["ocrPages"] == 1

    dl = client.get(f"/api/jobs/{job_id}/download")
    assert dl.status_code == 200
    assert dl.content[:2] == b"PK"

    docx_doc = Document(BytesIO(dl.content))
    assert len(docx_doc.inline_shapes) == 0
    extracted = "\n".join(p.text for p in docx_doc.paragraphs).upper()
    assert "OFFLINE" in extracted
    assert "2026" in extracted

    leftovers = [p for p in Path(TEMP_ROOT).glob("pdf2docx_*") if p.is_dir()]
    assert leftovers == []


def test_convert_corrupted_pdf_returns_400(client: TestClient) -> None:
    resp = client.post(
        "/convert",
        files={"file": ("corrupt.pdf", b"not-a-valid-pdf-payload", "application/pdf")},
    )
    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_convert_non_pdf_extension_rejected(client: TestClient) -> None:
    resp = client.post(
        "/convert",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 400


def test_convert_password_protected_pdf(client: TestClient) -> None:
    secret_pdf = make_sample_pdf(password="secret123")

    missing_pw = client.post(
        "/convert",
        files={"file": ("locked.pdf", secret_pdf, "application/pdf")},
    )
    assert missing_pw.status_code == 422
    assert "password" in missing_pw.json()["detail"].lower()

    unlocked = client.post(
        "/convert",
        files={"file": ("locked.pdf", secret_pdf, "application/pdf")},
        data={"password": "secret123"},
    )
    assert unlocked.status_code == 200
    assert unlocked.content[:2] == b"PK"
