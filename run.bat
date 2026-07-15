@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" (
  call ".venv\Scripts\activate.bat"
) else (
  echo Uwaga: brak srodowiska .venv - uruchom najpierw setup.bat.
  echo Probuje uruchomic globalnym Pythonem (moze dzialac tylko tekstowo)...
)
python atc_desktop.py
if errorlevel 1 pause
