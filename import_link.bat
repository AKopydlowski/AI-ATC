@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" (
  call ".venv\Scripts\activate.bat"
) else (
  echo Uwaga: brak srodowiska .venv - uruchom najpierw setup.bat.
)
if not exist "nagrania" mkdir "nagrania"
echo.
echo == HOLD SHORT - import z LINKU (YouTube / LiveATC / ...) ==
echo Wklej link do nagrania, program pobierze audio i doda do bazy.
echo (nagrania po angielsku: uruchom  import_link.bat --en)
echo.
python import_audio.py %*
echo.
pause
