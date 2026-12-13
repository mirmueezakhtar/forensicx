"""Investigation workflows: ingest, analysis, integrity verification and benchmarking."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from . import db
from .config import BACKEND_DIR, CPU_COUNT, OMP_EXE, RUNS_DIR, find_mpiexec
from .engine.analyzer import hash_file
from .engine.common import run_omp_engine
from .engine.signatures import check_mismatch, describe

MODES = ("sequential", "openmp", "mpi", "hybrid")
MODE_LABEL = {"sequential": "Sequential (Python)", "openmp": "OpenMP (C++)", "mpi": "MPI (mpi4py)",
              "hybrid": "Hybrid MPI + OpenMP"}


# ------------------------------------------------------------------ helpers
def omp_available() -> bool:
    return OMP_EXE.is_file()


def mpiexec_path() -> str | None:
    return find_mpiexec(db.get_settings().get("mpiexec_path") or None)


def case_files(case_id: int) -> list[dict]:
    return db.rows("SELECT * FROM evidence WHERE case_id=? ORDER BY rel_path", (case_id,))


def type_description(signature: str, ext: str) -> str:
    ext = ext.lower()
    if signature == "zip" and ext == "docx":
        return "Word document (DOCX)"
    if signature == "zip" and ext == "xlsx":
        return "Excel workbook (XLSX)"
    if signature == "zip" and ext == "pptx":
        return "PowerPoint (PPTX)"
    if signature == "text" and ext:
        return f"Text ({ext.upper()})"
    return describe(signature)


def _ext(name: str) -> str:
    return os.path.splitext(name)[1].lower().lstrip(".")


# ------------------------------------------------------------------- ingest
def add_evidence_row(c, case_id: int, rel: str, abs_path: str, sha: str | None, device_id: int | None = None,
                     source: str = "upload") -> None:
    st = os.stat(abs_path)
    name = os.path.basename(rel)
    c.execute(
        """INSERT INTO evidence(case_id, rel_path, abs_path, name, ext, size, created, modified, accessed,
                                ingest_sha256, ingest_at, integrity_status, device_id, source)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending',?,?)
           ON CONFLICT(case_id, rel_path) DO NOTHING""",
        (case_id, rel, abs_path, name, _ext(name), st.st_size, float(getattr(st, "st_birthtime", st.st_ctime)),
         st.st_mtime, st.st_atime, sha, time.time() if sha else None, device_id, source))


def register_folder(job: dict, case_id: int, root: str, user: str, device_id: int | None = None) -> dict:
    """Register evidence in place: nothing is copied or modified, only read.

    The paths get a prefix (the device label, or the folder name), so one
    case can hold several devices."""
    from .forensics import device_label, safe_label
    job["stage"] = "Discovering evidence files"
    root = os.path.abspath(root)
    prefix = safe_label(device_label(device_id) or os.path.basename(root.rstrip("\\/")) or "folder")
    found = []
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            if os.path.isfile(p):
                found.append(p)
    job["total"] = len(found)
    with db.tx() as c:
        for p in found:
            add_evidence_row(c, case_id, prefix + "/" + os.path.relpath(p, root).replace("\\", "/"), p, None,
                             device_id, "folder")
    db.audit(user, "evidence_registered", f"{len(found)} files from {root} as '{prefix}'", case_id)
    baseline_hashes(job, case_id, user)
    return {"files": len(found)}


def baseline_hashes(job: dict, case_id: int, user: str) -> dict:
    """SHA-256 of every unhashed file, taken BEFORE any analysis (the acquisition hash)."""
    todo = db.rows("SELECT id, abs_path FROM evidence WHERE case_id=? AND ingest_sha256 IS NULL", (case_id,))
    job["stage"] = f"Computing acquisition hashes ({len(todo)} files)"
    job["total"], job["done"] = len(todo), 0
    if not todo:
        return {"hashed": 0}
    hashes = _hash_many([t["abs_path"] for t in todo], job)
    now = time.time()
    with db.tx() as c:
        for t in todo:
            c.execute("UPDATE evidence SET ingest_sha256=?, ingest_at=? WHERE id=?", (hashes.get(t["abs_path"]), now, t["id"]))
    db.audit(user, "acquisition_hashes", f"{len(todo)} files hashed (SHA-256)", case_id)
    return {"hashed": len(todo)}


def _hash_many(paths: list[str], job: dict | None = None) -> dict[str, str | None]:
    """Hash many files fast: the OpenMP engine on every core, or Python as a fallback."""
    if omp_available() and paths:
        work = RUNS_DIR / f"hash_{int(time.time() * 1000)}"
        try:
            res = run_omp_engine(str(OMP_EXE), paths, [], CPU_COUNT, str(work))
            out = {r["path"]: (r["sha256"] if not r.get("error") else None) for r in res["files"]}
            if job:
                job["done"] = len(paths)
            return out
        finally:
            shutil.rmtree(work, ignore_errors=True)
    out = {}
    for i, p in enumerate(paths):
        out[p] = hash_file(p)
        if job:
            job["done"] = i + 1
    return out


# ------------------------------------------------------------------ engines
def execute_engine(mode: str, paths: list[str], keywords: list[str], processes: int, threads: int,
                   run_dir: Path, job: dict | None, chunk_size: int = 0) -> tuple[dict, float]:
    """Run one engine as a separate process. Returns (output, wall seconds including launch)."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode}")
    if mode in ("openmp", "hybrid") and not omp_available():
        raise RuntimeError("OpenMP engine not built. Run native\\build.bat first.")
    run_dir.mkdir(parents=True, exist_ok=True)
    out_path, prog_path = run_dir / "result.json", run_dir / "progress.json"
    spec = {"files": paths, "keywords": keywords, "out": str(out_path), "progress": str(prog_path),
            "omp_exe": str(OMP_EXE), "chunk_size": chunk_size,
            "threads": threads if mode in ("openmp", "hybrid") else 0}
    job_path = run_dir / "job.json"
    job_path.write_text(json.dumps(spec), encoding="utf-8")

    py = sys.executable
    if mode == "sequential":
        cmd = [py, "-m", "forensicx.engine.seq_run", str(job_path)]
    elif mode == "openmp":
        cmd = [py, "-m", "forensicx.engine.omp_run", str(job_path)]
    else:
        mpiexec = mpiexec_path()
        if not mpiexec:
            raise RuntimeError("mpiexec not found. Install MS-MPI or `pip install impi-rt`, or set the path in Settings.")
        if processes < 2:
            raise ValueError("MPI needs at least 2 processes (1 master + 1 worker)")
        cmd = [mpiexec, "-n", str(processes), py, "-m", "forensicx.engine.mpi_run", str(job_path)]

    log_path = run_dir / "engine.log"
    t0 = time.perf_counter()
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(cmd, cwd=str(BACKEND_DIR), stdout=log, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        while proc.poll() is None:
            time.sleep(0.2)
            if job is not None and prog_path.exists():
                try:
                    live = json.loads(prog_path.read_text(encoding="utf-8"))
                    live["mode"], live["processes"], live["threads"] = mode, processes, threads
                    job["live"] = live
                    job["done"], job["total"] = live["done"], live["total"]
                except (OSError, ValueError):
                    pass
    wall = time.perf_counter() - t0
    if proc.returncode != 0 or not out_path.exists():
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
        raise RuntimeError(f"{MODE_LABEL[mode]} engine failed (exit {proc.returncode}): {tail}")
    out = json.loads(out_path.read_text(encoding="utf-8", errors="replace"))
    if job is not None and prog_path.exists():
        try:
            live = json.loads(prog_path.read_text(encoding="utf-8"))
            live["mode"], live["processes"], live["threads"] = mode, processes, threads
            job["live"] = live
        except (OSError, ValueError):
            pass
    return out, wall


def fingerprint(files: list[dict]) -> str:
    """A digest of the analysis results, used to prove that every engine agrees."""
    h = hashlib.sha256()
    for r in sorted(files, key=lambda r: r["path"]):
        hits = sorted((x["keyword"], x["count"]) for x in r.get("hits", []))
        h.update(f"{r['path']}|{r['sha256']}|{r['signature']}|{hits}\n".encode())
    return h.hexdigest()[:16]


# ----------------------------------------------------------------- analysis
def run_analysis(job: dict, case_id: int, mode: str, processes: int, threads: int, keywords: list[str],
                 user: str) -> dict:
    files = case_files(case_id)
    if not files:
        raise RuntimeError("This case has no evidence files.")
    if any(f["ingest_sha256"] is None for f in files):
        baseline_hashes(job, case_id, user)

    paths = [f["abs_path"] for f in files]
    by_path = {f["abs_path"]: f for f in files}
    started = time.time()
    with db.tx() as c:
        cur = c.execute("""INSERT INTO runs(case_id, mode, processes, threads, keywords, status, started_at,
                           file_count, user) VALUES(?,?,?,?,?,'running',?,?,?)""",
                        (case_id, mode, processes, threads, json.dumps(keywords), started, len(files), user))
        run_id = cur.lastrowid
        c.execute("UPDATE cases SET status='analysing' WHERE id=?", (case_id,))
    job["run_id"] = run_id
    job["stage"] = f"Analysing {len(files)} files - {MODE_LABEL[mode]}"
    settings = db.get_settings()
    try:
        out, wall = execute_engine(mode, paths, keywords, processes, threads, RUNS_DIR / f"run_{run_id}", job,
                                   int(settings.get("chunk_size") or 0))
    except Exception as e:
        with db.tx() as c:
            c.execute("UPDATE runs SET status='failed', error=?, finished_at=? WHERE id=?", (str(e)[:2000], time.time(), run_id))
            c.execute("UPDATE cases SET status='error' WHERE id=?", (case_id,))
        raise

    job["stage"] = "Storing results"
    total_bytes = 0
    with db.tx() as c:
        c.execute("DELETE FROM keyword_hits WHERE case_id=?", (case_id,))
        for r in out["files"]:
            ev = by_path.get(r["path"])
            if ev is None:
                continue
            total_bytes += r.get("size", 0)
            mismatch, reason = check_mismatch(r.get("signature") or "", ev["ext"] or "")
            c.execute(
                """UPDATE evidence SET sha256=?, signature=?, type_desc=?, mismatch=?, mismatch_reason=?,
                   text_status=?, text_error=?, worker=?, analysis_ms=?, size=?, created=?, modified=?,
                   accessed=?, last_run_id=?, error=? WHERE id=?""",
                (r.get("sha256") or None, r.get("signature"), type_description(r.get("signature") or "", ev["ext"] or ""),
                 int(mismatch), reason, r.get("text_status"), r.get("text_error"), r.get("worker"), r.get("ms"),
                 r.get("size"), r.get("created"), r.get("modified"), r.get("accessed"), run_id, r.get("error"),
                 ev["id"]))
            for hit in r.get("hits", []):
                c.execute("INSERT INTO keyword_hits(case_id, run_id, evidence_id, keyword, count, snippets) VALUES(?,?,?,?,?,?)",
                          (case_id, run_id, ev["id"], hit["keyword"], hit["count"], json.dumps(hit["snippets"])))
        c.execute("""UPDATE runs SET status='done', finished_at=?, processing_s=?, wall_s=?, units=?, total_bytes=?,
                     workers=?, detail=? WHERE id=?""",
                  (time.time(), out["processing_s"], wall, out.get("units"), total_bytes,
                   json.dumps(out.get("workers", [])), json.dumps({**out.get("detail", {}), "fingerprint": fingerprint(out["files"])}),
                   run_id))
        c.execute("UPDATE cases SET status='analysed' WHERE id=?", (case_id,))
    db.audit(user, "analysis", f"{MODE_LABEL[mode]} on {len(files)} files in {out['processing_s']:.3f}s (run #{run_id})", case_id)

    # device artifacts (browser, Windows, mobile, EXIF) from the analysed evidence
    from .artifacts import extract_case
    art = extract_case(case_id, job)
    with db.tx() as c:
        det = json.loads(db.scalar("SELECT detail FROM runs WHERE id=?", (run_id,)) or "{}")
        det["artifact_extraction_s"] = art["seconds"]
        det["artifacts"] = art["counts"]
        det["artifact_errors"] = art["errors"]
        c.execute("UPDATE runs SET detail=? WHERE id=?", (json.dumps(det), run_id))

    # integrity check after the analysis
    verify = verify_integrity(job, case_id, user)
    return {"run_id": run_id, "processing_s": out["processing_s"], "wall_s": wall, "files": len(files),
            "integrity": verify, "artifacts": art["counts"]}


def verify_integrity(job: dict, case_id: int, user: str) -> dict:
    """Re-hash every evidence file and compare it with its acquisition hash."""
    files = case_files(case_id)
    job["stage"] = f"Verifying evidence integrity ({len(files)} files)"
    existing = [f["abs_path"] for f in files if os.path.exists(f["abs_path"])]
    hashes = _hash_many(existing, job)
    counts = {"verified": 0, "modified": 0, "missing": 0}
    now = time.time()
    with db.tx() as c:
        for f in files:
            h = hashes.get(f["abs_path"])
            if h is None:
                status = "missing"
            elif f["ingest_sha256"] and h == f["ingest_sha256"] and (f["sha256"] is None or f["sha256"] == h):
                status = "verified"
            else:
                status = "modified"
            counts[status] += 1
            c.execute("UPDATE evidence SET verify_sha256=?, integrity_status=?, verified_at=? WHERE id=?",
                      (h, status, now, f["id"]))
    # disk images are evidence too: re-hash and compare with their acquisition hash
    for img in db.rows("SELECT * FROM disk_images WHERE case_id=?", (case_id,)):
        job["stage"] = f"Verifying disk image #{img['id']}"
        h = hash_file(img["path"]) if os.path.exists(img["path"]) else None
        st = "missing" if h is None else "verified" if h == img["sha256"] else "modified"
        counts[st] += 1
        with db.tx() as c:
            c.execute("UPDATE disk_images SET verify_sha256=?, integrity_status=?, verified_at=? WHERE id=?",
                      (h, st, time.time(), img["id"]))
    db.audit(user, "integrity_verification",
             f"{counts['verified']} verified, {counts['modified']} modified, {counts['missing']} missing", case_id)
    return counts


# ---------------------------------------------------------------- benchmark
def default_benchmark_configs() -> list[dict]:
    t = sorted({1, 2, CPU_COUNT} | ({4} if CPU_COUNT >= 4 else set()))
    w = sorted({1, 2, CPU_COUNT} if CPU_COUNT > 2 else {1, 2})
    cfg = [{"mode": "sequential"}]
    cfg += [{"mode": "openmp", "threads": x} for x in t]
    cfg += [{"mode": "mpi", "processes": x + 1} for x in w]
    cfg += [{"mode": "hybrid", "processes": 3, "threads": max(1, CPU_COUNT // 2)}]
    return cfg


def config_label(c: dict) -> str:
    m = c["mode"]
    if m == "sequential":
        return "Sequential"
    if m == "openmp":
        return f"OpenMP {c['threads']}T"
    if m == "mpi":
        return f"MPI {c['processes'] - 1}W"
    return f"Hybrid {c['processes'] - 1}W×{c['threads']}T"


def run_benchmark(job: dict, case_id: int, keywords: list[str], repeats: int, configs: list[dict] | None,
                  user: str) -> dict:
    files = case_files(case_id)
    if not files:
        raise RuntimeError("This case has no evidence files.")
    configs = configs or default_benchmark_configs()
    if configs[0]["mode"] != "sequential":
        configs = [{"mode": "sequential"}] + [c for c in configs if c["mode"] != "sequential"]
    if not omp_available():
        configs = [c for c in configs if c["mode"] not in ("openmp", "hybrid")]
    if not mpiexec_path():
        configs = [c for c in configs if c["mode"] not in ("mpi", "hybrid")]
    paths = [f["abs_path"] for f in files]
    total_bytes = sum(f["size"] or 0 for f in files)

    with db.tx() as c:
        cur = c.execute("""INSERT INTO benchmarks(case_id, created_at, status, config, file_count, total_bytes,
                           cpu_count, user) VALUES(?,?,?,?,?,?,?,?)""",
                        (case_id, time.time(), "running", json.dumps({"configs": configs, "repeats": repeats,
                                                                       "keywords": keywords}),
                         len(files), total_bytes, CPU_COUNT, user))
        bench_id = cur.lastrowid
    job["benchmark_id"] = bench_id

    # warm-up: read every file once so all configurations meet the same (warm) OS file cache
    job["stage"] = "Warm-up: loading evidence into the OS file cache"
    for p in paths:
        try:
            with open(p, "rb", buffering=0) as f:
                while f.read(1 << 20):
                    pass
        except OSError:
            pass

    results = []
    try:
        for ci, cfg in enumerate(configs):
            mode = cfg["mode"]
            procs = int(cfg.get("processes", 1))
            threads = int(cfg.get("threads", 1))
            label = config_label(cfg)
            times, walls, fps, last = [], [], set(), None
            for r in range(repeats):
                job["stage"] = f"[{ci + 1}/{len(configs)}] {label} - run {r + 1}/{repeats}"
                run_dir = RUNS_DIR / f"bench_{bench_id}" / f"{ci}_{r}"
                out, wall = execute_engine(mode, paths, keywords, procs, threads, run_dir, job)
                times.append(out["processing_s"])
                walls.append(wall)
                fps.add(fingerprint(out["files"]))
                last = out
                with db.tx() as c:
                    c.execute("""INSERT INTO runs(case_id, benchmark_id, mode, processes, threads, units, keywords,
                                 status, started_at, finished_at, processing_s, wall_s, file_count, total_bytes,
                                 workers, detail, user) VALUES(?,?,?,?,?,?,?,'done',?,?,?,?,?,?,?,?,?)""",
                              (case_id, bench_id, mode, procs, threads, out.get("units"), json.dumps(keywords),
                               time.time() - wall, time.time(), out["processing_s"], wall, len(files), total_bytes,
                               json.dumps(out.get("workers", [])), json.dumps(out.get("detail", {})), user))
                shutil.rmtree(run_dir, ignore_errors=True)
            results.append({
                "label": label, "mode": mode, "processes": procs if mode in ("mpi", "hybrid") else 1,
                "threads": threads if mode in ("openmp", "hybrid") else 1, "units": last.get("units", 1),
                "times": times, "processing_s": statistics.median(times), "wall_s": statistics.median(walls),
                "min_s": min(times), "max_s": max(times), "fingerprint": sorted(fps),
                "workers": last.get("workers", []), "detail": last.get("detail", {}),
            })
    except Exception as e:
        with db.tx() as c:
            c.execute("UPDATE benchmarks SET status='failed', error=?, results=?, finished_at=? WHERE id=?",
                      (str(e)[:2000], json.dumps(results), time.time(), bench_id))
        raise

    seq = results[0]["processing_s"]
    cpp1 = next((r["processing_s"] for r in results if r["mode"] == "openmp" and r["threads"] == 1), None)
    for r in results:
        r["speedup"] = seq / r["processing_s"] if r["processing_s"] else None
        r["efficiency"] = (r["speedup"] / r["units"] * 100.0) if r["speedup"] and r["units"] else None
        if r["mode"] == "openmp" and cpp1:
            r["speedup_vs_cpp1"] = cpp1 / r["processing_s"]
            r["efficiency_vs_cpp1"] = r["speedup_vs_cpp1"] / r["units"] * 100.0
    all_fps = {fp for r in results for fp in r["fingerprint"]}
    consistent = len(all_fps) == 1
    with db.tx() as c:
        c.execute("UPDATE benchmarks SET status='done', results=?, consistent=?, finished_at=? WHERE id=?",
                  (json.dumps(results), int(consistent), time.time(), bench_id))
    shutil.rmtree(RUNS_DIR / f"bench_{bench_id}", ignore_errors=True)
    db.audit(user, "benchmark", f"{len(results)} configurations × {repeats} runs; results consistent={consistent}", case_id)
    return {"benchmark_id": bench_id, "consistent": consistent}
