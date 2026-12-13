@echo off
REM One-time setup for ForensicX: Python packages, the OpenMP engine, and the frontend.
setlocal
cd /d "%~dp0"
echo === 1/4  Python packages (FastAPI, mpi4py, Intel MPI runtime, ReportLab, pypdf)
python -m pip install -r backend\requirements.txt || goto :fail
echo === 2/4  OpenMP engine (C++ / MSVC)
call native\build.bat || echo [warn] OpenMP engine not built: OpenMP and Hybrid modes stay disabled.
echo === 3/4  Frontend (React + Tailwind + Recharts)
pushd frontend
call npm install || goto :fail
call npm run build || goto :fail
popd
echo === 4/4  Sample evidence (about 480 MB of synthetic files)
if not exist sample_evidence python scripts\generate_evidence.py --out sample_evidence --files 600 --size-mb 500
echo.
echo Setup complete. Run start.bat and open http://localhost:8000
exit /b 0
:fail
echo Setup failed.
exit /b 1
