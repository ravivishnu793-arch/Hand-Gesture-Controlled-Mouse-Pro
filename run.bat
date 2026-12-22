@echo off
REM Starts Hand Gesture Controlled Mouse Pro. Extra options are passed through,
REM for example:  run.bat --test-mode      run.bat --check --camera
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
  echo The virtual environment is missing. Run setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python main.py %*
if errorlevel 1 pause
