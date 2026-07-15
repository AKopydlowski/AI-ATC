@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   HOLD SHORT - instalacja (jednorazowo)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Tworze srodowisko wirtualne .venv ...
  python -m venv .venv
  if errorlevel 1 (
    echo.
    echo BLAD: nie znaleziono Pythona. Zainstaluj Python 3.10+ z https://www.python.org/downloads/
    echo Zaznacz opcje "Add Python to PATH".
    pause
    exit /b 1
  )
)
call ".venv\Scripts\activate.bat"

echo [2/3] Instaluje zaleznosci ...
python -m pip install --upgrade pip >nul
pip install faster-whisper customtkinter truststore sounddevice pywin32 yt-dlp
if errorlevel 1 (
  echo BLAD instalacji pakietow. Sprawdz polaczenie z internetem.
  pause
  exit /b 1
)

echo [3/3] Pobieram model mowy Whisper (medium, ~1.5 GB, offline po pobraniu) ...
python -c "import truststore; truststore.inject_into_ssl(); from faster_whisper import WhisperModel; WhisperModel('medium', device='cpu', compute_type='int8', download_root=r'models/whisper'); print('Model Whisper gotowy.')"

echo.
echo ============================================
echo   Gotowe! Uruchom aplikacje:  run.bat
echo   Agent AI (opcjonalnie):     setup_ai.bat
echo ============================================
pause
