@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   HOLD SHORT - Agent AI (Ollama + model)
echo ============================================
echo.

where ollama >nul 2>&1
if errorlevel 1 (
  echo Ollama nie jest zainstalowana. Pobieram instalator ...
  powershell -NoProfile -Command "try { Invoke-WebRequest 'https://ollama.com/download/OllamaSetup.exe' -OutFile 'OllamaSetup.exe' } catch { exit 1 }"
  if errorlevel 1 (
    echo BLAD pobierania. Zainstaluj recznie ze strony https://ollama.com
    pause
    exit /b 1
  )
  echo Uruchamiam instalator Ollama - przejdz przez instalacje.
  start /wait OllamaSetup.exe
  echo.
  echo Po instalacji zamknij i uruchom ten skrypt PONOWNIE, aby pobrac model.
  del OllamaSetup.exe >nul 2>&1
  pause
  exit /b 0
)

echo Ollama wykryta. Pobieram model qwen2.5:7b-instruct (~4.7 GB, jednorazowo) ...
ollama pull qwen2.5:7b-instruct
if errorlevel 1 (
  echo BLAD pobierania modelu. Sprawdz internet i sprobuj ponownie.
  pause
  exit /b 1
)

echo.
echo ============================================
echo   Gotowe! W aplikacji wlacz przelacznik
echo   "Kontroler AI" w panelu po prawej.
echo   (Ollama musi dzialac w tle.)
echo ============================================
pause
