@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3 is required.& exit /b 1)
where npm >nul 2>nul || (echo Node.js and npm are required.& exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if not exist frontend\node_modules (cd frontend && npm install && cd ..)
start "Certificate API" cmd /k "cd /d %CD% && call .venv\Scripts\activate.bat && python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
cd frontend
npm run dev
