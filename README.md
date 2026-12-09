# PDF-to-DOCX-Converter

Lightweight 100% offline PDF to DOCX converter web app built with FastAPI, PyMuPDF, and pdf2docx.

- **Workspace Folder:** `C:\Antigravity_Projects\01_2026-12-09_PDF-to-DOCX-Converter`
- **Created:** 2026-12-09 (Project #01)

## Structure
- `src/` — Application source code (`src/server.py`, `src/public/`)
- `config/` — Lightweight settings & `.env.example`
- `docs/` — Lightweight GitHub Pages Cloudflare Tunnel bridge

## Run Locally & Publish Live Tunnel
```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\nick\.gemini\antigravity\scratch\devops-kit\scripts\start-tunnel.ps1" -ProjectPath "C:\Antigravity_Projects\01_2026-12-09_PDF-to-DOCX-Converter" -Port 8080
```

## Link Heavy Media (Google Drive)
```powershell
python "C:\Users\nick\.gemini\antigravity\scratch\devops-kit\scripts\gdrive-media.py" add "<google-drive-share-url>" --name intro-video --type video --project "C:\Antigravity_Projects\01_2026-12-09_PDF-to-DOCX-Converter"
```
