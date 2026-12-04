@echo off
setlocal
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
pytest -q
if errorlevel 1 exit /b 1
cd frontend
npm run build
