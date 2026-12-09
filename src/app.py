"""FastAPI application for the offline PDF-to-DOCX converter."""

import json
import os
import re
import tempfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.converter import (
    ConversionError,
    cleanup_directory,
    cleanup_stale_jobs,
    convert_pdf_to_docx,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = Path(__file__).resolve().parent / "public"
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
TEMP_ROOT = Path(tempfile.gettempdir()) / "pdf2docx_jobs"


def load_settings() -> dict[str, Any]:
    """Load runtime configuration from config/settings.json and env overrides."""
    defaults: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 8000,
        "maxUploadMb": 50,
        "tempTtlSeconds": 900,
    }
    if SETTINGS_PATH.exists():
        with suppress(OSError, json.JSONDecodeError):
            defaults.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))

    defaults["host"] = os.environ.get("HOST", str(defaults["host"]))
    defaults["port"] = int(os.environ.get("PORT", str(defaults["port"])))
    defaults["maxUploadMb"] = int(os.environ.get("MAX_UPLOAD_MB", str(defaults["maxUploadMb"])))
    defaults["tempTtlSeconds"] = int(
        os.environ.get("TEMP_TTL_SECONDS", str(defaults["tempTtlSeconds"]))
    )
    return defaults


SETTINGS = load_settings()


def sanitize_stem(filename: Optional[str]) -> str:
    """Create a filesystem-safe download stem from an uploaded PDF filename."""
    raw_stem = Path(filename or "converted").stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_stem).strip("._-")
    return cleaned or "converted"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare and clean temporary workspace on startup and shutdown."""
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=SETTINGS["tempTtlSeconds"])
    yield
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=0)


app = FastAPI(
    title="Offline PDF to DOCX Converter",
    version="1.0.0",
    description="100% offline PDF to Word (.docx) conversion service.",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(PUBLIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """Serve the single-page offline converter UI."""
    return FileResponse(PUBLIC_DIR / "index.html")


@app.get("/health")
async def health_check() -> JSONResponse:
    """Return service health and offline runtime status."""
    return JSONResponse(
        {
            "status": "ok",
            "service": "pdf-to-docx-converter",
            "offline": True,
            "version": app.version,
            "maxUploadMb": SETTINGS["maxUploadMb"],
        }
    )


@app.post("/convert")
async def convert_endpoint(
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
    password: Annotated[Optional[str], Form()] = None,
) -> FileResponse:
    """Upload a PDF, convert it offline to DOCX, stream it back, and delete temp files."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=SETTINGS["tempTtlSeconds"])

    job_dir = Path(tempfile.mkdtemp(prefix="pdf2docx_", dir=str(TEMP_ROOT)))
    safe_stem = sanitize_stem(file.filename)
    input_pdf = job_dir / f"{safe_stem}.pdf"
    output_docx = job_dir / f"{safe_stem}.docx"
    max_bytes = SETTINGS["maxUploadMb"] * 1024 * 1024

    try:
        total_written = 0
        with input_pdf.open("wb") as out_fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise ConversionError(
                        f"File exceeds the {SETTINGS['maxUploadMb']} MB upload limit.",
                        status_code=413,
                    )
                out_fh.write(chunk)

        clean_password = password if password else None
        result = await run_in_threadpool(
            convert_pdf_to_docx, input_pdf, output_docx, clean_password
        )
    except ConversionError as exc:
        cleanup_directory(job_dir)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception as exc:
        cleanup_directory(job_dir)
        raise HTTPException(status_code=500, detail=f"Unexpected conversion error: {exc}") from exc
    finally:
        await file.close()

    background_tasks.add_task(cleanup_directory, job_dir)
    return FileResponse(
        path=str(result.output_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{safe_stem}.docx",
        headers={
            "X-Page-Count": str(result.page_count),
            "X-Output-Size": str(result.output_size_bytes),
        },
        background=background_tasks,
    )
