# ForensicX – Distributed Digital Forensics Investigation Platform

ForensicX analyses folders of digital evidence. For every file it:

- extracts metadata
- computes SHA-256 hashes
- identifies the real file type from its signature (magic bytes)
- finds duplicate files
- searches for keywords
- builds a timeline

It then checks that every evidence file is byte-for-byte unchanged and writes a PDF or CSV investigation report.

The heavy work runs in four interchangeable engines, so the platform can **measure** what parallelism gains:

| Engine | Technology | Model |
|---|---|---|
| Sequential | Python `hashlib`, one process | baseline |
| OpenMP | C++, `#pragma omp parallel for`, Windows CNG SHA-256 | shared memory, threads |
| MPI | Python `mpi4py`, master-worker | distributed memory, processes |
| Hybrid | MPI workers that each run the OpenMP engine | processes × threads |

All four produce the same records. Each benchmark computes a fingerprint of every engine's results and reports whether they match.

---

## 1. Quick start (Windows)

Requirements:
- Python 3.10+
- Node.js 18+
- Visual Studio Build Tools with **Desktop development with C++**, for the OpenMP engine

```bat
setup.bat      :: pip install, build the C++ engine, build the dashboard, generate sample evidence
start.bat      :: starts the server and opens http://localhost:8000
```

On the first start the server window shows the username **investigator** and a random password. Sign in with it, then change the password under Settings.

To choose the first password yourself, set it before the first start (at least 8 characters):

```bat
set FX_ADMIN_PASSWORD=your-own-password
start.bat
```

It is only used while there are no users. If you missed the random password, close the server, delete `data\forensicx.db` and start again. This also deletes all cases, so do it only right after the first start.

Suggested demo flow:
1. **Evidence**: create a case. Then either register the folder `…\PDC Project\sample_evidence`, or upload files or a folder.
2. **Analysis**: choose MPI with 5 processes and run it. While it runs, open **MPI workers** to watch the ranks live.
3. Review the findings in **Duplicates**, **Keyword search** and **Timeline**, and use the *Mismatches* filter in Analysis.
4. **Performance**: start a benchmark. It runs every configuration on the same evidence and charts speedup and efficiency.
5. **Reports**: download the PDF report and the CSV exports.

### MPI runtime

`setup.bat` installs `mpi4py` and **`impi-rt`** (the Intel MPI runtime from pip), which provides `mpiexec.exe`. Microsoft MPI (MS-MPI) works as well. ForensicX finds `mpiexec` automatically, or you can set its path under Settings.

To run an engine by hand:

```bat
cd backend
mpiexec -n 5 python -m forensicx.engine.mpi_run job.json
```

### Manual commands

```bat
pip install -r backend\requirements.txt
native\build.bat                                   :: -> native\bin\forensic_omp.exe
cd frontend && npm install && npm run build
python scripts\generate_evidence.py --out sample_evidence --files 600 --size-mb 500
cd backend && python -m uvicorn forensicx.main:app --port 8000
```

`start_dev.bat` runs the API with auto-reload and the Vite dev server on http://localhost:5173.

---

## 2. Architecture

```
                 React dashboard (Vite, Tailwind, Recharts, Lucide)
                                   │  REST / JSON
                         FastAPI backend (forensicx/main.py)
              SQLite: cases, evidence, hashes, hits, runs, benchmarks, audit
                                   │  job queue (one job at a time, so timings stay clean)
        ┌──────────────┬───────────┴────────────┬──────────────────────────┐
   seq_run.py      omp_run.py             mpiexec -n P mpi_run.py          (same job.json in,
   (1 process)     │                      │                                 same result.json out)
                   ▼                      ▼
          forensic_omp.exe         Rank 0 = MASTER: discovers files, splits them into batches,
          OpenMP thread team         sends a batch to whichever worker is free, collects results
          ┌──┬──┬──┐                  ┌──────────┬──────────┬──────────┐
          T0 T1 T2 T3               Worker 1   Worker 2   Worker 3 …   (Python hashlib)
                                    (hybrid: every worker runs forensic_omp.exe with T threads)
```

**MPI master-worker (`backend/forensicx/engine/mpi_run.py`).**
- Every rank waits at `Barrier()`, then the master starts the clock (`MPI.Wtime`).
- Workers send `READY`. The master replies with a `TASK` holding a batch of file indices.
- A worker analyses its batch on its own and returns a `RESULT`. That reply also asks for more work, which gives *dynamic scheduling*: fast workers take more batches, so the load balances itself.
- When no work is left, the master sends `STOP` and writes the combined report.
- About 4 batches are made per worker.

**OpenMP (`native/forensic_omp.cpp`).**
- One `#pragma omp parallel` region. Each thread has its own private 1 MiB read buffer.
- `#pragma omp for schedule(dynamic,1)` covers metadata (`GetFileAttributesExW`), SHA-256 (BCrypt), signature detection and the keyword scan. Dynamic scheduling suits files that vary in size.
- Duplicate files are then grouped by hash.
- `--threads 1` gives the sequential C++ baseline.

**Evidence integrity.**
- Hash on acquisition: uploads are hashed while they stream in, and registered folders before any analysis.
- Evidence is opened read-only, and uploaded copies are made read-only.
- Every analysis re-hashes all files and marks each one *Verified*, *Modified* or *Missing*.
- Outputs (database, job files, reports) live in `data/`, separate from the evidence.
- Each action is recorded in a chain-of-custody audit log.

---

## 3. Measured performance

These figures come from **this development machine**: an Intel Core i5 (Kaby Lake), 4 logical CPUs, Windows 11. The input was 642 files, 477.9 MB, with a warm file cache. Each time is the median of 3 runs. All 8 configurations produced identical results.

| Configuration | Units p | Median time | Speedup | Efficiency |
|---|---|---|---|---|
| Sequential (Python) | 1 | 4.615 s | 1.00× | 100% |
| OpenMP 1 thread | 1 | 5.516 s | 0.84× | 84% |
| OpenMP 2 threads | 2 | 3.523 s | 1.31× | 65% |
| OpenMP 4 threads | 4 | 2.587 s | 1.78× | 45% |
| MPI 1 worker | 1 | 3.961 s | 1.17× | 117% |
| MPI 2 workers | 2 | 3.330 s | 1.39× | 69% |
| MPI 4 workers | 4 | 2.660 s | 1.74× | 43% |
| Hybrid 2 workers × 2 threads | 4 | 2.981 s | 1.55× | 39% |

Speedup = T_sequential / T_parallel. Efficiency = Speedup / p × 100.

Against its own 1-thread run, OpenMP reaches **1.57× with 2 threads and 2.13× with 4 threads**.

Your numbers will differ. Run the benchmark on the Performance page to measure your own machine.

What the numbers show, for the report and viva:

- **4 logical CPUs means 2 physical cores with Hyper-Threading.** Expect a ceiling of roughly 2× for CPU-bound SHA-256, which matches the measurements.
- **OpenMP 1T is slower than Python.** Python's `hashlib` uses OpenSSL's tuned SHA-256 (about 145 MB/s here). The C++ engine uses Windows CNG (about 105 MB/s on this CPU, which has no SHA instructions). The last column of the Performance page therefore gives OpenMP speedup against both baselines.
- **Amdahl's law.** In OpenMP mode, DOCX and PDF text extraction (about 0.8 s) runs afterwards as a sequential Python pass. That serial fraction caps the speedup. In MPI mode the extraction is spread across the workers.
- **MPI overhead.** Process launch is not counted in processing time and is reported separately as *wall time*. Pickling results back to the master is counted. The master only coordinates, so p counts workers.
- **Efficiency above 100% at p = 1** comes from timing noise. On this laptop the same sequential run measured 3.5 s once and 7.2 s another time (CPU boost and thermal limits). Use more runs per configuration, and a plugged-in, idle machine, for stable figures.

---

## 4. Features and where they are implemented

| Requirement | Implementation |
|---|---|
| Evidence upload (files or folder) | `POST /api/cases/{id}/upload`: browser folder upload keeps relative paths and the original modification times. Alternatively, register a folder in place. |
| Metadata | name, extension, detected type, size, created / modified / accessed times, location |
| Integrity | acquisition hash, analysis hash and verification hash; `integrity_status` |
| Duplicates | grouped by SHA-256 in SQL and in C++; the hash strip shows each hash as a colour fingerprint |
| Keyword search | case-insensitive search of text, DOCX (stdlib `zipfile`) and PDF (`pypdf`), with snippets; files that can't be searched are listed with the reason |
| File type identification | 22 magic-byte signatures (`engine/signatures.py`, mirrored in C++), with extension-mismatch flags |
| Timeline | created, modified and accessed events, a monthly histogram, and a date-range filter |
| Reports | ReportLab PDF (summary, integrity, duplicates, mismatches, keywords, performance with chart, inventory) and 4 CSV exports |
| Dashboard | 15 pages: Login, Overview, Cases and evidence, Devices and custody, Deleted files, Analysis, Hash set alerts, Device artifacts, Duplicates, Keyword search, Timeline, MPI workers (live), Performance, Reports, Settings |

### Device forensics (cyber crime unit workflow)

| Capability | Implementation |
|---|---|
| Case intake | FIR number, case type, offence sections, court, complainant, suspect, incident date |
| Seized devices | type, make, model, serial/IMEI, seal number, seized from/by/at/where; evidence and images filed per device, several devices per case |
| Chain of custody | seizure entry created automatically, every handover logged; printed in the court report |
| Roles | admin / investigator / viewer (read-only, enforced on the server) with user management in Settings |
| Deleted file recovery | `native/forensic_carve.cpp`: memory-mapped raw image (.dd/.img), OpenMP split of the byte range, structure validation for JPEG, PNG, GIF, PDF, ZIP/DOCX/XLSX, SQLite, BMP. MPI version (`engine/mpi_carve.py`) gives each worker one byte range; the master merges. Recovered files become read-only evidence. |
| Carving benchmark | sequential, OpenMP 2/4T, MPI 2/4W, hybrid; identical-results check; speedup chart |
| Hash sets | import known-bad / known-good SHA-256 lists; alerts, "hide known-good" filter |
| Artifacts | Chrome/Edge and Firefox history and downloads, USB devices (setupapi.dev.log), recent files (.lnk, removable-drive flag), PowerShell history, Android SMS / calls / contacts, iPhone sms.db; all SQLite opened `mode=ro&immutable=1` |
| Photos | EXIF camera, time taken, GPS; Leaflet/OpenStreetMap map |
| Timeline | file events plus artifact events (visits, USB, messages, calls, photos taken) |
| Court report | intake, devices, custody, hash alerts, recovered files, artifacts, GPS photos, integrity, declaration and signature block; every report's SHA-256 is logged and a copy kept in `data/reports/` |

Demo dataset: `python scripts/make_device_case.py` creates `device_case/` (laptop, Android, iPhone, 256 MB USB image with 8 deleted files, hash sets) and `device_case_EXPECTED.txt`.

Measured carving on the 256 MB image (4 logical CPUs): sequential 1.18 s, OpenMP 4T 0.54 s (2.20×), MPI 4W 0.77 s (1.53×), hybrid 2W×2T 0.62 s (1.90×); all configurations found the same 8 files.

### Libraries

| Library | Purpose |
|---|---|
| FastAPI + Uvicorn | REST API and ASGI server |
| mpi4py + Intel MPI / MS-MPI | MPI bindings and runtime (`mpiexec`) |
| OpenMP (MSVC `/openmp`) | shared-memory threading in the C++ engine |
| Windows CNG (`bcrypt.lib`) | SHA-256 in C++ |
| hashlib | SHA-256 in Python |
| SQLite (`sqlite3`) | case database |
| ReportLab | PDF reports |
| pypdf | PDF text extraction for keyword search |
| Pillow | EXIF / GPS extraction from photos |
| Leaflet + OpenStreetMap | photo location map |
| React, React Router | dashboard UI |
| Tailwind CSS | styling |
| Recharts | charts |
| Lucide React | icons |

---

## 5. Project structure

```
backend/forensicx/
  main.py            REST API
  services.py        ingest, analysis, verification, benchmark
  forensics.py       disk images, carving (all 4 modes), hash sets
  artifacts.py       browser, USB, LNK, PowerShell, Android, iOS, EXIF parsers
  reports.py         PDF and CSV
  db.py, auth.py, jobs.py, config.py
  engine/
    analyzer.py      per-file analysis (Python)
    signatures.py    magic numbers and mismatch rules
    seq_run.py       sequential engine
    omp_run.py       OpenMP engine wrapper
    mpi_run.py       MPI master-worker engine
    mpi_carve.py     MPI distributed carving
    common.py        job/progress files, C++ engine call
native/
  forensic_omp.cpp   OpenMP C++ engine
  forensic_carve.cpp OpenMP file-carving engine
  build.bat          MSVC build
frontend/src/
  pages/             11 pages
  components/        layout and UI kit (HashStrip, tables, …)
  store.jsx          auth, case selection, job polling
scripts/
  generate_evidence.py   synthetic evidence generator
data/                (created at run time) database, job outputs, uploaded evidence copies
```

Only analyse evidence that you are authorised to examine. The generator produces synthetic files only.
