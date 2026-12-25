@echo off
rem Startet clipfarm mit der Python-Umgebung dieses Ordners. Einmalig vorher: farm setup
setlocal
cd /d "%~dp0"
if /i "%~1"=="setup" goto setup
if exist ".venv\Scripts\python.exe" goto local
python -m clipfarm %*
exit /b %errorlevel%
:local
".venv\Scripts\python.exe" -m clipfarm %*
exit /b %errorlevel%
:setup
if not exist inbox mkdir inbox
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m clipfarm doctor
exit /b %errorlevel%
