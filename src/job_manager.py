"""Thread-safe in-memory job tracking for real-time OCR progress updates."""

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class JobState:
    """Progress and output metadata for an active or completed conversion job."""

    job_id: str
    job_dir: Path
    output_path: Path
    download_name: str
    status: str = "queued"  # queued | running | completed | failed
    stage: str = "queued"
    message: str = "Queued for conversion..."
    percent: int = 5
    current_page: int = 0
    total_pages: int = 0
    error: Optional[str] = None
    error_code: int = 500
    page_count: int = 0
    output_size_bytes: int = 0
    ocr_pages: int = 0
    digital_pages: int = 0
    device_label: str = ""
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, object]:
        return {
            "jobId": self.job_id,
            "status": self.status,
            "stage": self.stage,
            "message": self.message,
            "percent": self.percent,
            "currentPage": self.current_page,
            "totalPages": self.total_pages,
            "error": self.error,
            "errorCode": self.error_code,
            "pageCount": self.page_count,
            "outputSizeBytes": self.output_size_bytes,
            "ocrPages": self.ocr_pages,
            "digitalPages": self.digital_pages,
            "deviceLabel": self.device_label,
            "downloadName": self.download_name,
        }


class JobManager:
    """Manages active conversion jobs and computes percentage milestones."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, JobState] = {}

    def create(self, job_id: str, job_dir: Path, output_path: Path, download_name: str) -> JobState:
        job = JobState(
            job_id=job_id,
            job_dir=job_dir,
            output_path=output_path,
            download_name=download_name,
        )
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Optional[JobState]:
        with self._lock:
            return self._jobs.get(job_id)

    def delete(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def update_progress(
        self,
        job_id: str,
        stage: str,
        message: str,
        current_page: int = 0,
        total_pages: int = 0,
    ) -> None:
        stage_offsets = {
            "rendering": 0.15,
            "preprocessing": 0.35,
            "ocr": 0.75,
            "extracting_digital": 0.75,
            "building_docx": 0.95,
        }
        pct = 10
        if stage == "building_docx":
            pct = 94
        elif total_pages > 0 and current_page > 0:
            base = (current_page - 1) / total_pages
            step = stage_offsets.get(stage, 0.5) / total_pages
            pct = min(92, max(10, int((base + step) * 85) + 8))

        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "running"
            job.stage = stage
            job.message = message
            job.percent = pct
            job.current_page = current_page
            job.total_pages = total_pages
            job.updated_at = time.time()

    def mark_completed(
        self,
        job_id: str,
        page_count: int,
        output_size_bytes: int,
        ocr_pages: int,
        digital_pages: int,
        device_label: str,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "completed"
            job.stage = "completed"
            job.message = "Editable DOCX ready for download!"
            job.percent = 100
            job.current_page = page_count
            job.total_pages = page_count
            job.page_count = page_count
            job.output_size_bytes = output_size_bytes
            job.ocr_pages = ocr_pages
            job.digital_pages = digital_pages
            job.device_label = device_label
            job.updated_at = time.time()

    def mark_failed(self, job_id: str, error: str, error_code: int = 500) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "failed"
            job.stage = "failed"
            job.message = error
            job.error = error
            job.error_code = error_code
            job.updated_at = time.time()
