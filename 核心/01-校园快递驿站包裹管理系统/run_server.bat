@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python manage.py runserver 127.0.0.1:8000 --insecure
