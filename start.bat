@echo off
REM Starts the ForensicX server; it also serves the built dashboard at http://localhost:8000
cd /d "%~dp0backend"
start "" http://localhost:8000
python -m uvicorn forensicx.main:app --host 127.0.0.1 --port 8000
