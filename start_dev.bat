@echo off
REM Development mode: API with auto-reload on :8000 and Vite dev server on :5173
cd /d "%~dp0"
start "ForensicX API" cmd /k "cd backend && python -m uvicorn forensicx.main:app --reload --port 8000"
start "ForensicX UI" cmd /k "cd frontend && npm run dev"
start "" http://localhost:5173
