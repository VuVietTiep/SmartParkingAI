@echo off
cd /d "%~dp0"
py -3.12 -V >nul 2>&1 || (echo Chua co Python 3.12. Cai tai https://www.python.org/downloads/release/python-31210/ & pause & exit /b 1)
if exist .venv\bin rmdir /s /q .venv
if not exist .venv\Scripts\python.exe py -3.12 -m venv .venv
set "V=.venv\Scripts\python.exe"
%V% -m pip install -r requirements.txt || (pause & exit /b 1)
%V% manage.py migrate || (pause & exit /b 1)
%V% manage.py shell -c "import sys; from django.contrib.auth.models import User; sys.exit(0 if User.objects.filter(is_superuser=True).exists() else 1)"
if not errorlevel 1 goto run
echo Tao tai khoan quan tri:
%V% manage.py createsuperuser || (pause & exit /b 1)
set /p MAU="Nap du lieu mau? (y/n): "
if /i "%MAU%"=="y" %V% manage.py seed --demo
if /i not "%MAU%"=="y" %V% manage.py seed
:run
echo Mo trinh duyet: http://127.0.0.1:8000
%V% manage.py runserver
pause
