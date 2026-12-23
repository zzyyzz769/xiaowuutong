@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
%PY% -B -X utf8 national_check.py
if errorlevel 1 goto :failed
pause
exit /b 0
:failed
echo Check the error above. Python 3.10 or newer is required.
pause
exit /b 1
