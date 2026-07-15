@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   HOLD SHORT - budowanie aplikacji (.exe)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Brak srodowiska .venv - uruchom najpierw setup.bat.
  pause
  exit /b 1
)
call ".venv\Scripts\activate.bat"

python -m pip show pyinstaller >nul 2>&1
if errorlevel 1 pip install pyinstaller

echo Buduje (onedir - pewniejsze dla Whisper/ctranslate2) ...
python -m PyInstaller --noconfirm --clean --windowed --name "HOLD-SHORT" ^
  --add-data "frazeologia.md;." ^
  --collect-all customtkinter ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-all av ^
  --collect-all tokenizers ^
  --collect-all onnxruntime ^
  --collect-all huggingface_hub ^
  --collect-all truststore ^
  --collect-all sounddevice ^
  --hidden-import win32com --hidden-import win32com.client ^
  --hidden-import pythoncom --hidden-import pywintypes ^
  --hidden-import _cffi_backend ^
  atc_desktop.py
if errorlevel 1 (
  echo BLAD budowania.
  pause
  exit /b 1
)

if exist "models\whisper" (
  echo Kopiuje model mowy do aplikacji ...
  if not exist "dist\HOLD-SHORT\models" mkdir "dist\HOLD-SHORT\models"
  xcopy /E /I /Q /Y "models\whisper" "dist\HOLD-SHORT\models\whisper" >nul
)

echo.
echo ============================================
echo   Gotowe:  dist\HOLD-SHORT\HOLD-SHORT.exe
echo   (jesli model nie zostal skopiowany, pobierze
echo    sie przy 1. uruchomieniu do models obok exe)
echo ============================================
pause
