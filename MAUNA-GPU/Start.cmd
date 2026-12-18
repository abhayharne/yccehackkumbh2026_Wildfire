@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto packages
py -3.12 -m venv .venv
if not errorlevel 1 goto packages
python -c "import sys; assert sys.version_info[:2] == (3,12) and sys.maxsize > 2**32" >nul 2>&1
if errorlevel 1 goto needpython
python -m venv .venv
if errorlevel 1 goto needpython
:packages
if exist ".venv\ready-v2" goto run
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failed
echo ready>.venv\ready-v2
:run
".venv\Scripts\python.exe" -u server.py %*
if errorlevel 1 goto failed
exit /b 0
:needpython
echo Install Python 3.12 64-bit with the Python launcher, then run Start.cmd again.
echo https://www.python.org/downloads/release/python-31210/
:failed
echo See README.txt for troubleshooting.
pause
exit /b 1
