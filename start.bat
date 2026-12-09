@echo off
setlocal EnableExtensions

if not exist "venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found. Please run install.bat first.
    exit /b 1
)

call "venv\Scripts\activate.bat"
set "HOST=127.0.0.1"
if "%PORT%"=="" set "PORT=8000"

echo Starting Offline PDF to DOCX Converter at http://%HOST%:%PORT% ...
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://%HOST%:%PORT%"
python -m uvicorn src.app:app --host %HOST% --port %PORT%
endlocal
