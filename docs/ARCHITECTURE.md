# Architecture Overview

## System Architecture
The application runs as a single-process FastAPI server serving both static UI assets and offline conversion endpoints, keeping installation footprint and memory usage minimal on Windows.

```mermaid
flowchart LR
    Browser["Browser UI (HTML5 / Vanilla JS)"] -->|"GET / & /static/*"| FastAPI["FastAPI Server (src/app.py)"]
    Browser -->|"POST /convert (multipart PDF)"| FastAPI
    FastAPI -->|"Threadpool"| Validate["PyMuPDF Validator (src/converter.py)"]
    Validate -->|"Valid / Unlocked PDF"| Engine["pdf2docx Layout & Table Engine"]
    Engine -->|"Writes .docx"| TempDir["Isolated Temp Job Dir (pdf2docx_*)"]
    TempDir -->|"FileResponse Stream"| Browser
    FastAPI -->|"BackgroundTask"| Cleanup["Temp Directory Cleanup"]
```

## Conversion & Cleanup Data Flow
1. **Upload Streaming:** `POST /convert` validates the `.pdf` extension and streams chunks into an isolated temporary folder (`%TEMP%/pdf2docx_jobs/pdf2docx_<id>`), enforcing `MAX_UPLOAD_MB`.
2. **PDF Validation (`PyMuPDF / fitz`):** Verifies the `%PDF-` file header, checks document readability, detects encryption (`needs_pass`), authenticates if an optional password was supplied, and ensures page count > 0.
3. **Layout Analysis & DOCX Generation (`pdf2docx`):** Runs off the async event loop via `run_in_threadpool`, reconstructing paragraphs, headings, and tables into an editable `.docx` file.
4. **Streaming & Deterministic Cleanup:** FastAPI returns `FileResponse` with `X-Page-Count` and `X-Output-Size` headers, then invokes `cleanup_directory(job_dir)` via `BackgroundTasks` as soon as the response finishes streaming. A TTL sweep (`TEMP_TTL_SECONDS`, default `900s`) also removes any orphaned directories.

## Directory Map
```text
01_2026-12-09_PDF-to-DOCX-Converter/
├── .github/workflows/ci.yml   # Automated ruff + pytest CI pipeline
├── config/
│   ├── .env.example           # Environment variable template
│   └── settings.json          # Default host, port, upload limit, and temp TTL
├── docs/
│   ├── API_SPEC.md            # REST endpoint contracts
│   ├── ARCHITECTURE.md        # System diagram, data flow, and folder guide
│   ├── CONTRIBUTING.md        # Dev setup, linting, and testing guidelines
│   ├── index.html             # GitHub Pages Cloudflare Tunnel bridge
│   └── tunnel.json            # Live tunnel endpoint metadata
├── src/
│   ├── public/                # Offline static frontend (HTML, CSS, Vanilla JS)
│   ├── app.py                 # FastAPI routes, upload streaming, cleanup hooks
│   ├── converter.py           # PyMuPDF validation + pdf2docx engine
│   └── server.py              # Uvicorn server launcher
├── tests/
│   └── test_converter.py      # End-to-end API & dummy PDF conversion tests
├── install.bat                # Windows CMD one-click venv + pip setup
├── start.bat                  # Windows CMD server + browser launcher
├── requirements.txt           # Pinned minimal Python runtime & test deps
├── .gitignore                 # Excludes venv, caches, secrets, and heavy media
└── README.md                  # Quick-start and overview
```
