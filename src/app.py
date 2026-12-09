"""FastAPI application for the offline bilingual (Hindi + English) PDF-to-DOCX converter."""

import asyncio
import json
import os
import re
import tempfile
import uuid
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from src.converter import (
    ConversionError,
    cleanup_directory,
    cleanup_stale_jobs,
    convert_pdf_to_docx,
)
from src.job_manager import JobManager
from src.ocr_engine import get_hardware_profile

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
        "ocrDpi": 300,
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
    defaults["ocrDpi"] = int(os.environ.get("OCR_DPI", str(defaults["ocrDpi"])))
    return defaults


SETTINGS = load_settings()
JOB_MANAGER = JobManager()


def sanitize_stem(filename: Optional[str]) -> str:
    """Create a filesystem-safe download stem from an uploaded PDF filename."""
    raw_stem = Path(filename or "converted").stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_stem).strip("._-")
    return cleaned or "converted"


async def _save_upload_to_path(file: UploadFile, target: Path, max_mb: int) -> None:
    """Stream an uploaded file safely to disk while enforcing size limits."""
    max_bytes = max_mb * 1024 * 1024
    total_written = 0
    with target.open("wb") as out_fh:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total_written += len(chunk)
            if total_written > max_bytes:
                raise ConversionError(
                    f"File exceeds the {max_mb} MB upload limit.",
                    status_code=413,
                )
            out_fh.write(chunk)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare and clean temporary workspace on startup and shutdown."""
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=SETTINGS["tempTtlSeconds"])
    yield
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=0)


app = FastAPI(
    title="Offline Bilingual PDF to DOCX Converter",
    version="2.0.0",
    description="100% offline Hindi + English OCR & PDF to Word (.docx) conversion service.",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(PUBLIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """Serve the single-page offline converter UI."""
    return FileResponse(PUBLIC_DIR / "index.html")


@app.get("/health")
async def health_check() -> JSONResponse:
    """Return service health, offline status, and detected GPU/CPU accelerator."""
    hw = get_hardware_profile()
    return JSONResponse(
        {
            "status": "ok",
            "service": "pdf-to-docx-converter",
            "offline": True,
            "version": app.version,
            "maxUploadMb": SETTINGS["maxUploadMb"],
            "ocrDpi": SETTINGS["ocrDpi"],
            "ocrEngine": "easyocr (hi+en)",
            "useGpu": hw.use_gpu,
            "device": hw.device,
            "deviceLabel": hw.device_label,
            "cpuThreads": hw.cpu_threads,
        }
    )


@app.post("/convert")
async def convert_endpoint(
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
    password: Annotated[Optional[str], Form()] = None,
    mode: Annotated[str, Form()] = "auto",
) -> FileResponse:
    """Upload a PDF, convert it offline to editable DOCX, stream it back, and clean up."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=SETTINGS["tempTtlSeconds"])

    job_dir = Path(tempfile.mkdtemp(prefix="pdf2docx_", dir=str(TEMP_ROOT)))
    safe_stem = sanitize_stem(file.filename)
    input_pdf = job_dir / f"{safe_stem}.pdf"
    output_docx = job_dir / f"{safe_stem}.docx"

    try:
        await _save_upload_to_path(file, input_pdf, SETTINGS["maxUploadMb"])
        clean_password = password if password else None
        result = await run_in_threadpool(
            convert_pdf_to_docx,
            input_pdf,
            output_docx,
            clean_password,
            mode,
            SETTINGS["ocrDpi"],
            None,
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
            "X-OCR-Pages": str(result.ocr_pages),
            "X-Device": result.device_label,
        },
        background=background_tasks,
    )


async def _run_async_job(
    job_id: str,
    input_pdf: Path,
    output_docx: Path,
    job_dir: Path,
    password: Optional[str],
    mode: str,
) -> None:
    """Execute PDF conversion in a worker thread while updating JobManager progress."""

    def on_progress(stage: str, message: str, current_page: int = 0, total_pages: int = 0) -> None:
        JOB_MANAGER.update_progress(
            job_id=job_id,
            stage=stage,
            message=message,
            current_page=current_page,
            total_pages=total_pages,
        )

    try:
        result = await run_in_threadpool(
            convert_pdf_to_docx,
            input_pdf,
            output_docx,
            password,
            mode,
            SETTINGS["ocrDpi"],
            on_progress,
        )
        JOB_MANAGER.mark_completed(
            job_id=job_id,
            page_count=result.page_count,
            output_size_bytes=result.output_size_bytes,
            ocr_pages=result.ocr_pages,
            digital_pages=result.digital_pages,
            device_label=result.device_label,
        )
    except ConversionError as exc:
        cleanup_directory(job_dir)
        JOB_MANAGER.mark_failed(job_id, exc.message, error_code=exc.status_code)
    except Exception as exc:
        cleanup_directory(job_dir)
        JOB_MANAGER.mark_failed(job_id, f"Unexpected conversion error: {exc}", error_code=500)


@app.post("/api/convert")
async def start_async_convert(
    file: Annotated[UploadFile, File(...)],
    password: Annotated[Optional[str], Form()] = None,
    mode: Annotated[str, Form()] = "auto",
) -> JSONResponse:
    """Start an asynchronous conversion job and return its jobId for live progress."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_stale_jobs(TEMP_ROOT, max_age_seconds=SETTINGS["tempTtlSeconds"])

    job_id = uuid.uuid4().hex
    job_dir = Path(tempfile.mkdtemp(prefix="pdf2docx_", dir=str(TEMP_ROOT)))
    safe_stem = sanitize_stem(file.filename)
    input_pdf = job_dir / f"{safe_stem}.pdf"
    output_docx = job_dir / f"{safe_stem}.docx"

    try:
        await _save_upload_to_path(file, input_pdf, SETTINGS["maxUploadMb"])
    except ConversionError as exc:
        cleanup_directory(job_dir)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        await file.close()

    JOB_MANAGER.create(
        job_id=job_id,
        job_dir=job_dir,
        output_path=output_docx,
        download_name=f"{safe_stem}.docx",
    )
    clean_password = password if password else None
    asyncio.create_task(
        _run_async_job(job_id, input_pdf, output_docx, job_dir, clean_password, mode)
    )
    return JSONResponse({"jobId": job_id})


@app.get("/api/jobs/{job_id}")
async def get_job_status(job_id: str) -> JSONResponse:
    """Return current progress snapshot for a conversion job."""
    job = JOB_MANAGER.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Conversion job not found.")
    return JSONResponse(job.to_dict())


@app.get("/api/jobs/{job_id}/progress")
async def stream_job_progress(job_id: str) -> StreamingResponse:
    """Stream Server-Sent Events (SSE) progress updates until job completion."""
    if not JOB_MANAGER.get(job_id):
        raise HTTPException(status_code=404, detail="Conversion job not found.")

    async def event_stream():
        last_payload = ""
        while True:
            job = JOB_MANAGER.get(job_id)
            if not job:
                break
            snapshot = job.to_dict()
            encoded = json.dumps(snapshot)
            if encoded != last_payload:
                last_payload = encoded
                yield f"data: {encoded}\n\n"
            if snapshot["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/jobs/{job_id}/download")
async def download_job_result(job_id: str, background_tasks: BackgroundTasks) -> FileResponse:
    """Download the generated editable DOCX and delete temp job files immediately."""
    job = JOB_MANAGER.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Conversion job not found.")
    if job.status == "failed":
        raise HTTPException(status_code=job.error_code, detail=job.error or "Conversion failed.")
    if job.status != "completed" or not job.output_path.exists():
        raise HTTPException(status_code=409, detail="Conversion is still in progress.")

    def cleanup_after_download() -> None:
        cleanup_directory(job.job_dir)
        JOB_MANAGER.delete(job_id)

    background_tasks.add_task(cleanup_after_download)
    return FileResponse(
        path=str(job.output_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=job.download_name,
        headers={
            "X-Page-Count": str(job.page_count),
            "X-Output-Size": str(job.output_size_bytes),
            "X-OCR-Pages": str(job.ocr_pages),
            "X-Device": job.device_label,
        },
        background=background_tasks,
    )
