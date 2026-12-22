@echo off
REM One-time setup for Hand Gesture Controlled Mouse Pro (Windows, Python 3.11).
REM Runs exactly the commands from the README. Double-click it, or run it from CMD.
cd /d "%~dp0"
py -3.11 -m venv .venv
if errorlevel 1 (
  echo.
  echo Could not create the virtual environment. Is Python 3.11 installed? See README, "Troubleshooting".
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installing the requirements failed. See README, "Troubleshooting" - PyAudio is the usual cause.
  pause
  exit /b 1
)
echo.
echo Setup finished. Next: run.bat   (or run.bat --test-mode to try it without touching your mouse)
pause
