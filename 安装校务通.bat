@echo off
setlocal EnableExtensions
cd /d "%~dp0" || exit /b 1
title Campus RuleLens - Setup
echo [1/5] Checking Python 3.10 or later...
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=py -3"
    goto :python_ready
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=python"
    goto :python_ready
)
echo Python 3.10 or later was not found. Install Python and enable Add Python to PATH.
if /i not "%~1"=="--check-python" pause
exit /b 1

:python_ready
%PY_CMD% --version
if /i "%~1"=="--check-python" exit /b 0

echo [2/5] Preparing the project virtual environment...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv
    if errorlevel 1 goto :failed
)
set "VENV_PY=%CD%\.venv\Scripts\python.exe"

echo [3/5] Installing Python dependencies...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :failed
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo Offline demo dependencies installed. Models are optional.
choice /C YN /T 10 /D N /M "Set up optional Ollama models now (large download)"
if errorlevel 2 goto :complete
echo [4/5] Checking the local Ollama service...
where ollama >nul 2>nul
if errorlevel 1 (
    echo Ollama was not found. Install it from https://ollama.com/download and rerun setup.
    goto :failed
)
ollama list >nul 2>nul
if errorlevel 1 (
    start "Ollama" /min cmd /c "ollama serve"
    timeout /t 5 /nobreak >nul
)
ollama list >nul 2>nul
if errorlevel 1 (
    echo Open Ollama and rerun setup.
    goto :failed
)

echo [5/5] Checking local models...
ollama list | findstr /i /c:"bge-m3" >nul
if errorlevel 1 (
    ollama pull bge-m3
    if errorlevel 1 goto :failed
)
ollama list | findstr /i /c:"qwen2.5:7b" /c:"qwen2.5:3b" >nul
if errorlevel 1 (
    ollama pull qwen2.5:7b
    if errorlevel 1 goto :failed
)
:complete
echo Setup complete. Run the launch batch file in this folder.
pause
exit /b 0

:failed
echo Setup did not finish. Check the error above before retrying.
pause
exit /b 1
