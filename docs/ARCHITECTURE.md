# Architecture Overview

## System Architecture
The application runs as a single-process FastAPI server serving the offline UI and running the bilingual 300 DPI OCR & layout reconstruction pipeline on local NVIDIA CUDA GPU or multi-threaded CPU.

```mermaid
flowchart LR
    Browser["Browser UI (HTML5 / SSE)"] -->|"POST /api/convert"| FastAPI["FastAPI Server (src/app.py)"]
    Browser -->|"GET /api/jobs/{id}/progress"| FastAPI
    FastAPI -->|"Validate & Inspect Page"| Router["Scan vs Digital Router (src/ocr_engine.py)"]
    Router -->|"Scanned Page"| Preproc["300 DPI Render + OpenCV Deskew/Denoise/Table Grid (src/preprocessor.py)"]
    Preproc -->|"Enhanced Image + Grids"| EasyOCR["EasyOCR Bilingual Reader hi+en (CUDA GPU / CPU)"]
    Router -->|"Digital Page"| Native["PyMuPDF Native Text & Table Extractor"]
    EasyOCR -->|"Sorted TextBlocks + Tables"| Builder["python-docx Builder: Noto Sans Devanagari + Poppins (src/docx_builder.py)"]
    Native -->|"TextBlocks + Tables"| Builder
    Builder -->|"Editable .docx"| Cleanup["Stream Download + Immediate Temp Cleanup"]
```

## Pipeline Data Flow
1. **Validation & Smart Scan Detection (`src/converter.py`, `src/ocr_engine.py`):** Validates `%PDF-` signature, handles password-protected PDFs (`422`), and inspects each page (`auto` mode checks selectable text length and raster image coverage; `ocr` mode forces OCR on all pages).
2. **300 DPI Rendering & OpenCV Preprocessing (`src/preprocessor.py`):** Renders scanned pages at 300 DPI, removes scanner speckle with `bilateralFilter`, estimates and corrects skew angles via Hough/minAreaRect, applies CLAHE local contrast normalization + unsharp masking, and extracts bordered table grid coordinates via morphological horizontal/vertical kernels.
3. **Bilingual OCR & Layout Sorting (`src/ocr_engine.py`):** Runs `easyocr.Reader(["hi", "en"])` on CUDA GPU (or multi-threaded CPU fallback), normalizes Devanagari Unicode (`NFC`), and clusters bounding boxes into reading-order rows, paragraphs, headings, and table cells.
4. **Native Editable DOCX Assembly (`src/docx_builder.py`):** Splits each text line at Devanagari (`\u0900-\u097F`) vs Latin boundaries, sets `Noto Sans Devanagari` (`w:cs`/`w:ascii`) for Hindi and `Poppins` for English, creates native Word headings, aligned paragraphs, and `Table Grid` tables—with zero full-page images.
5. **Real-Time Progress & Cleanup (`src/job_manager.py`, `src/app.py`):** Updates `JobManager` per page stage, streams SSE events to the UI, and deletes the temporary job folder immediately after download.

## Directory Map
```text
01_2026-12-09_PDF-to-DOCX-Converter/
├── .github/workflows/ci.yml   # Automated ruff + pytest CI pipeline
├── config/
│   ├── .env.example           # Environment variable template (PORT, OCR_DPI, etc.)
│   └── settings.json          # Default host, port, upload limit, DPI, temp TTL
├── docs/
│   ├── API_SPEC.md            # REST & SSE API contracts
│   ├── ARCHITECTURE.md        # System diagram, data flow, and folder guide
│   ├── CONTRIBUTING.md        # Dev setup, linting, and testing guidelines
│   ├── index.html             # GitHub Pages Cloudflare Tunnel bridge
│   └── tunnel.json            # Live tunnel endpoint metadata
├── src/
│   ├── public/                # Offline static frontend (HTML, CSS, Vanilla JS + SSE)
│   ├── app.py                 # FastAPI routes, SSE progress, and cleanup hooks
│   ├── converter.py           # PDF validation and page-level pipeline orchestrator
│   ├── docx_builder.py        # Script-aware python-docx layout & font builder
│   ├── job_manager.py         # Thread-safe async conversion job state tracker
│   ├── ocr_engine.py          # Hardware detection, scan detection, EasyOCR runner
│   ├── preprocessor.py        # 300 DPI rendering, OpenCV deskew/denoise/table grid
│   └── server.py              # Uvicorn server launcher
├── tests/
│   └── test_converter.py      # End-to-end API, OCR, font, and preprocessing tests
├── install.bat                # Windows CMD setup (CUDA GPU auto-detect + venv)
├── start.bat                  # Windows CMD server + browser launcher
├── pyproject.toml             # Ruff Python 3.9+ lint settings
├── requirements.txt           # Runtime & test dependencies
└── README.md                  # Quick-start and overview
```
