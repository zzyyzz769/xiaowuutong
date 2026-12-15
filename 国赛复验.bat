@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python competition_replay.py
) else (
    py -3 competition_replay.py
)
if errorlevel 1 echo Replay failed. Python 3.10 or later is required.
pause
