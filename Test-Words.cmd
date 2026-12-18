@echo off
setlocal
cd /d "%~dp0"
set "OPENBLAS_NUM_THREADS=1"
".venv\Scripts\python.exe" -u run.py --phrases --port 5183 --open-tabs
if errorlevel 1 pause
