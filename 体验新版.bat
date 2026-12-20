@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Run the setup batch file first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 campus_demo.py --preview
pause
