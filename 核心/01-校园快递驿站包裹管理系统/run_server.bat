@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
echo Standard server: http://127.0.0.1:8000/
"%PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py migrate --noinput
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py create_staff LRY --local-demo --settings courier_web.local_settings
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py runserver 127.0.0.1:8000 --insecure
