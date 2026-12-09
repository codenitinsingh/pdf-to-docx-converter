"""Offline PDF-to-DOCX conversion engine built on PyMuPDF and pdf2docx."""

import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF
from pdf2docx import Converter

# pdf2docx 0.5.8 uses Rect.get_area(), which newer PyMuPDF releases deprecated/removed.
if not hasattr(fitz.Rect, "get_area"):
    fitz.Rect.get_area = lambda self, *_args, **_kwargs: abs(self)  # type: ignore[attr-defined]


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


def validate_pdf(pdf_path: Path, password: Optional[str] = None) -> int:
    """Validate PDF integrity and encryption status, returning page count."""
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

    try:
        if doc.needs_pass and (not password or not doc.authenticate(password)):
            raise EncryptedPDFError()

        page_count = doc.page_count
        if page_count <= 0:
            raise InvalidPDFError("The PDF contains zero pages.")
        return page_count
    finally:
        doc.close()


def convert_pdf_to_docx(
    pdf_path: Path,
    output_path: Path,
    password: Optional[str] = None,
) -> ConversionResult:
    """Convert an offline PDF file into an editable DOCX document."""
    page_count = validate_pdf(pdf_path, password=password)

    converter: Optional[Converter] = None
    try:
        converter = Converter(str(pdf_path), password=password)
        converter.convert(str(output_path), start=0, end=None)
    except ConversionError:
        raise
    except Exception as exc:
        msg = str(exc)
        if "password" in msg.lower() or "encrypt" in msg.lower():
            raise EncryptedPDFError() from exc
        raise InvalidPDFError(f"PDF conversion failed due to malformed content: {msg}") from exc
    finally:
        if converter is not None:
            converter.close()

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise ConversionError("Conversion produced an empty DOCX file.", status_code=500)

    return ConversionResult(
        output_path=output_path,
        page_count=page_count,
        output_size_bytes=output_path.stat().st_size,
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
