# Offline PDF to DOCX Converter

A lightweight, 100% offline web application that converts PDF files into editable Microsoft Word (`.docx`) documents locally on Windows—no external cloud APIs, no Node.js build step, and automatic cleanup of temporary files.

## Features
- **100% Offline Conversion:** Uses `PyMuPDF` (`fitz`) and `pdf2docx` locally on your CPU for layout, paragraph, and table preservation.
- **Minimalist Web UI:** Drag-and-drop PDF upload, live upload/conversion progress indicator, optional password prompt for protected PDFs, and automatic `.docx` download.
- **Automatic Cleanup:** Per-request temporary folders are deleted immediately after download streaming completes, plus stale-job TTL sweeping on startup and requests.
- **Resilient Error Handling:** Clear HTTP error responses for corrupted files, non-PDF uploads, oversized payloads, and password-protected PDFs.

## Tech Stack
- **Backend:** Python 3.9+, FastAPI, Uvicorn, PyMuPDF (`fitz`), `pdf2docx`, `python-docx`
- **Frontend:** Vanilla HTML5, CSS3, and JavaScript (zero external CDN or Node.js overhead)
- **CI/CD & Quality:** GitHub Actions, `ruff`, `pytest`

## 3-Step Windows CMD Quick Start
1. **Open CMD in the project root:**
   ```bat
   cd C:\Antigravity_Projects\01_2026-12-09_PDF-to-DOCX-Converter
   ```
2. **Create the virtual environment and install dependencies:**
   ```bat
   install.bat
   ```
3. **Launch the server and open the web UI automatically:**
   ```bat
   start.bat
   ```
   The app opens at `http://127.0.0.1:8000`.

## Running Tests & Linter Locally
```bat
call venv\Scripts\activate.bat
ruff check src tests
pytest -v
```

## Documentation
- [Architecture & Data Flow](docs/ARCHITECTURE.md)
- [REST API Specification](docs/API_SPEC.md)
- [Contributing Guide](docs/CONTRIBUTING.md)
