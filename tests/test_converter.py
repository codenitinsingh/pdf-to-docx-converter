"""Automated test suite for the offline PDF-to-DOCX converter."""

from io import BytesIO
from pathlib import Path
from typing import Optional

import fitz
import pytest
from docx import Document
from fastapi.testclient import TestClient

from src.app import TEMP_ROOT, app


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def make_sample_pdf(password: Optional[str] = None) -> bytes:
    """Create a small in-memory PDF with heading, body text, and table borders."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Offline PDF to DOCX Test Report", fontsize=16)
    page.insert_text(
        (72, 110),
        "This paragraph verifies local PyMuPDF and pdf2docx extraction.",
        fontsize=11,
    )

    # Simple 2x2 table grid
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


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["offline"] is True


def test_index_serves_html(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "PDF to Word (.docx) Converter" in resp.text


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
    full_text = "\n".join(p.text for p in docx_doc.paragraphs)
    for table in docx_doc.tables:
        for row in table.rows:
            full_text += "\n" + " ".join(cell.text for cell in row.cells)

    assert "Offline PDF to DOCX Test Report" in full_text
    assert "Offline OK" in full_text

    # Verify background task cleaned up temporary job folder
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
