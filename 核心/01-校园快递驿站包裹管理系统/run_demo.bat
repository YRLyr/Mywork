@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" manage.py init_db --settings courier_web.demo_settings
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py migrate --settings courier_web.demo_settings
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py create_staff LRY --local-demo --settings courier_web.demo_settings
if errorlevel 1 exit /b 1
"%PYTHON%" manage.py runserver 127.0.0.1:8016 --insecure --noreload --settings courier_web.demo_settings
