@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   PixelForge - Image Compressor
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found.
    echo Please install Python 3.9+ and add it to PATH.
    echo Download: https://www.python.org/downloads/
    pause
    exit /b 1
)

python -c "import PIL" >nul 2>nul
if errorlevel 1 (
    echo Pillow not found. Installing dependencies...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

echo Starting PixelForge...
echo.
python -m pixelforge

if errorlevel 1 (
    echo.
    echo [ERROR] PixelForge exited with an error.
    pause
)
