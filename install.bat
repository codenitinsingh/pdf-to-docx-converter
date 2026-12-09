@echo off
setlocal EnableExtensions

echo ==================================================
echo   Bilingual PDF to DOCX Converter - Windows Setup
echo ==================================================

set "PYTHON_CMD="
where python >nul 2>nul
if %ERRORLEVEL%==0 (
    set "PYTHON_CMD=python"
) else (
    where py >nul 2>nul
    if %ERRORLEVEL%==0 (
        set "PYTHON_CMD=py -3"
    )
)

if not defined PYTHON_CMD (
    echo [ERROR] Python 3.9+ was not found in PATH.
    echo Please install Python from https://www.python.org/downloads/ and check "Add Python to PATH".
    exit /b 1
)

for /f "tokens=*" %%v in ('%PYTHON_CMD% --version') do echo Found: %%v

if not exist "venv\Scripts\python.exe" (
    echo Creating virtual environment in .\venv ...
    %PYTHON_CMD% -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
) else (
    echo Virtual environment .\venv already exists.
)

call "venv\Scripts\activate.bat"
python -m pip install --upgrade pip

where nvidia-smi >nul 2>nul
if %ERRORLEVEL%==0 (
    echo NVIDIA GPU detected! Installing CUDA-enabled PyTorch ^(cu124^)...
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
) else (
    echo No NVIDIA GPU detected; installing multi-threaded CPU PyTorch...
)

echo Installing application and OCR dependencies from requirements.txt ...
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    exit /b 1
)

echo.
echo [SUCCESS] Installation complete!
echo Run start.bat to launch the Offline Bilingual PDF to DOCX Converter.
endlocal
