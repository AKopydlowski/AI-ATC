@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" (
  call ".venv\Scripts\activate.bat"
) else (
  echo Uwaga: brak srodowiska .venv - uruchom najpierw setup.bat.
)
if not exist "nagrania" mkdir "nagrania"
echo.
echo == HOLD SHORT - import nagran audio do bazy frazeologii ==
echo Wrzuc pliki mp3/wav/m4a do folderu "nagrania" i uruchom ten plik.
echo.
python import_audio.py %*
echo.
pause
