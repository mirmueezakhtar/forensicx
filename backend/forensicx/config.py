"""Paths and tool discovery."""
from __future__ import annotations

import os
import shutil
import site
import sys
import sysconfig
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_DIR / "backend"
DATA_DIR = Path(os.environ.get("FX_DATA_DIR", PROJECT_DIR / "data")).resolve()
EVIDENCE_DIR = DATA_DIR / "evidence"     # uploaded evidence (read-only copies)
RUNS_DIR = DATA_DIR / "runs"             # engine job and output files
REPORTS_DIR = DATA_DIR / "reports"
DB_PATH = DATA_DIR / "forensicx.db"
OMP_EXE = Path(os.environ.get("FX_OMP_EXE", PROJECT_DIR / "native" / "bin" / "forensic_omp.exe"))
CARVE_EXE = Path(os.environ.get("FX_CARVE_EXE", PROJECT_DIR / "native" / "bin" / "forensic_carve.exe"))
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"

for d in (DATA_DIR, EVIDENCE_DIR, RUNS_DIR, REPORTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

CPU_COUNT = os.cpu_count() or 1

DEFAULT_SETTINGS = {
    "default_keywords": ["password", "bitcoin", "confidential", "wire transfer", "offshore"],
    "mpi_processes": min(5, CPU_COUNT + 1),
    "omp_threads": CPU_COUNT,
    "hybrid_threads": max(1, CPU_COUNT // 2),
    "chunk_size": 0,           # 0 = automatic
    "benchmark_repeats": 3,
    "mpiexec_path": "",        # empty = auto-detect
    "organization": "Digital Forensics Lab",
}


def find_mpiexec(override: str | None = None) -> str | None:
    if override and Path(override).is_file():
        return override
    env = os.environ.get("FX_MPIEXEC")
    if env and Path(env).is_file():
        return env
    found = shutil.which("mpiexec")
    if found:
        return found
    candidates = []
    # impi-rt (pip) installs into <prefix>\Library\bin
    for base in {sys.prefix, sysconfig.get_config_var("userbase") or "", site.getuserbase()}:
        if base:
            candidates.append(Path(base) / "Library" / "bin" / "mpiexec.exe")
    candidates += [
        Path(os.environ.get("MSMPI_BIN", r"C:\Program Files\Microsoft MPI\Bin")) / "mpiexec.exe",
        Path(r"C:\Program Files (x86)\Intel\oneAPI\mpi\latest\bin\mpiexec.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None
