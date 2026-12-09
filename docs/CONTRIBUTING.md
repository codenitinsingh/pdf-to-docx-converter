# Contributing Guide

Thank you for contributing to the Offline PDF to DOCX Converter.

## Local Development Setup
1. Clone the repository and open a Windows CMD or PowerShell terminal at the project root.
2. Run `install.bat` (or manually create a virtual environment):
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Start the app with hot reload during development:
   ```powershell
   uvicorn src.app:app --reload --host 127.0.0.1 --port 8000
   ```

## Code Standards
- **Python Compatibility:** Target Python 3.9+ (avoid 3.10+ union syntax `X | Y`; use `typing.Optional`).
- **Offline First:** Do not introduce external CDN fonts, analytics, or cloud conversion calls.
- **Lightweight Dependencies:** Keep `requirements.txt` minimal and cross-platform.
- **Temp File Hygiene:** Always route file processing through isolated per-job temporary folders and guarantee cleanup in `finally` / `BackgroundTasks`.

## Linting & Testing
Run both checks before committing:
```powershell
ruff check src tests
pytest -v
```

## Pull Request Workflow
1. Create a feature branch off `main`.
2. Add or update unit tests in `tests/` for any bug fix or new feature.
3. Ensure `.github/workflows/ci.yml` (`ruff` + `pytest`) passes cleanly.
4. Use conventional commit prefixes (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).
