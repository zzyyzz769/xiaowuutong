@echo off
setlocal EnableExtensions
cd /d "%~dp0" || exit /b 1
title Campus RuleLens - Launch
if not exist ".venv\Scripts\python.exe" (
    echo Run the setup batch file in this folder first.
    pause
    exit /b 1
)
set "VENV_PY=%CD%\.venv\Scripts\python.exe"
"%VENV_PY%" -c "import streamlit, langchain_chroma, langchain_ollama, docx, jieba, rank_bm25, pypdf, pdfplumber" >nul 2>nul
if errorlevel 1 (
    echo Python dependencies are missing. Rerun setup.
    pause
    exit /b 1
)
where ollama >nul 2>nul
if errorlevel 1 goto :ollama_failed
ollama list >nul 2>nul
if errorlevel 1 (
    start "Ollama" /min cmd /c "ollama serve"
    timeout /t 5 /nobreak >nul
)
ollama list >nul 2>nul
if errorlevel 1 goto :ollama_failed
ollama list | findstr /i /c:"bge-m3" >nul
if errorlevel 1 goto :models_failed
ollama list | findstr /i /c:"qwen2.5:7b" >nul
if errorlevel 1 (
    ollama list | findstr /i /c:"qwen2.5:3b" >nul
    if errorlevel 1 goto :models_failed
    set "CAMPUS_LLM_MODEL=qwen2.5:3b"
    echo Using installed model qwen2.5:3b.
)
echo Opening http://127.0.0.1:8501
"%VENV_PY%" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless false
set "APP_EXIT=%ERRORLEVEL%"
pause
exit /b %APP_EXIT%

:ollama_failed
echo Install or open Ollama, then try again.
pause
exit /b 1

:models_failed
echo Local models are missing. Rerun setup.
pause
exit /b 1
