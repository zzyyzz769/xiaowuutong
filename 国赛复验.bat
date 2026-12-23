@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
%PY% -X utf8 competition_replay.py || goto :failed
%PY% -X utf8 campus_study.py || goto :failed
%PY% -X utf8 workshop.py --check || goto :failed
if not exist ".venv\Scripts\python.exe" goto :done
%PY% -X utf8 -m unittest discover -s tests || goto :failed
%PY% -X utf8 journey_check.py || goto :failed
%PY% -X utf8 journey_check.py --all-pages || goto :failed
:done
echo Completed. Full interaction tests require the project virtual environment.
pause
exit /b 0
:failed
echo Check errors above. Python 3.10 or later required.
pause
exit /b 1
