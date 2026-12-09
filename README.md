# Offline Bilingual PDF to DOCX Converter (Hindi + English)

A lightweight, 100% offline web application that turns scanned and digital PDFs (mixed Hindi/Devanagari and English) into **100% natively editable Microsoft Word (`.docx`) documents** locally on Windows—using your NVIDIA CUDA GPU (with multi-threaded CPU fallback).

## Features
- **300 DPI Scan Preprocessing (`PyMuPDF` + `OpenCV`):** Renders scanned PDF pages at 300 DPI, automatically deskews tilted scans, denoises scanner grain, and applies CLAHE contrast enhancement + sharpening.
- **High-Accuracy Bilingual OCR (`EasyOCR` + `PyTorch`):** Recognizes Devanagari (`hi`) and English (`en`) together using local CUDA GPU acceleration (`torch.cuda.is_available()`) or multi-threaded CPU fallback.
- **Layout & Table Reconstruction:** Detects bordered tables via OpenCV morphological grid extraction and clusters OCR bounding boxes into headings, aligned paragraphs, and Word tables (`python-docx`)—never embedding full-page images.
- **Smart Unicode Typography:** Automatically styles Devanagari (`\u0900-\u097F`) runs with **Noto Sans Devanagari** (setting `w:cs` complex-script fonts cleanly) and English/Latin runs with **Poppins**.
- **Real-Time Progress & Auto Cleanup:** Streams live stage updates via Server-Sent Events (`/api/jobs/{jobId}/progress`) and deletes temporary upload/output folders immediately after download.

## Tech Stack
- **Backend & OCR:** Python 3.9+, FastAPI, Uvicorn, PyMuPDF (`fitz`), OpenCV, PyTorch (CUDA / CPU), EasyOCR (`hi` + `en`), `python-docx`
- **Frontend:** Vanilla HTML5, CSS3, and JavaScript (SSE progress + zero external CDNs)
- **CI/CD & Quality:** GitHub Actions, `ruff`, `pytest`

## 3-Step Windows CMD Quick Start
1. **Open CMD in the project root:**
   ```bat
   cd C:\Antigravity_Projects\01_2026-12-09_PDF-to-DOCX-Converter
   ```
2. **Create the virtual environment and install dependencies (auto-detects NVIDIA GPU):**
   ```bat
   install.bat
   ```
3. **Launch the server and open the web UI automatically:**
   ```bat
   start.bat
   ```
   The app opens at `http://127.0.0.1:8000`. *(First OCR run downloads EasyOCR Hindi/English model weights once to `%USERPROFILE%\.EasyOCR\model\`.)*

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
