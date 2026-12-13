"""Device forensics: disk images, parallel file carving and hash sets."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import statistics
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import db
from .config import BACKEND_DIR, CARVE_EXE, CPU_COUNT, DATA_DIR, RUNS_DIR
from .engine.analyzer import hash_file

CARVED_DIR = DATA_DIR / "carved"
EXT = {"jpeg": "jpg", "png": "png", "gif": "gif", "pdf": "pdf", "zip": "zip", "sqlite": "sqlite", "bmp": "bmp"}
CARVE_LABEL = {"sequential": "Sequential (1 thread)", "openmp": "OpenMP", "mpi": "MPI", "hybrid": "Hybrid MPI + OpenMP"}


def carve_available() -> bool:
    return CARVE_EXE.is_file()


def device_label(device_id: int | None) -> str | None:
    if not device_id:
        return None
    d = db.row("SELECT label FROM devices WHERE id=?", (device_id,))
    return d["label"] if d else None


def safe_label(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_ ." else "_" for ch in s).strip() or "device"


# --------------------------------------------------------------- disk images
def register_image(job: dict, case_id: int, path: str, device_id: int | None, user: str) -> dict:
    p = os.path.abspath(path)
    size = os.path.getsize(p)
    job["stage"] = f"Hashing disk image ({size / 1048576:.0f} MB)"
    sha = hash_file(p)  # acquisition hash, BEFORE any carving
    with db.tx() as c:
        cur = c.execute("""INSERT INTO disk_images(case_id, device_id, path, size, sha256, registered_at)
                           VALUES(?,?,?,?,?,?)""", (case_id, device_id, p, size, sha, time.time()))
        img_id = cur.lastrowid
    db.audit(user, "disk_image_registered", f"{p} · {size} bytes · SHA-256 {sha}", case_id)
    return {"image_id": img_id, "sha256": sha, "size": size}


def _carve_engine(mode: str, image: str, processes: int, threads: int, run_dir: Path, job: dict | None) -> tuple[dict, float]:
    """Run one carving engine; returns (output, wall seconds including process launch)."""
    from .services import mpiexec_path
    run_dir.mkdir(parents=True, exist_ok=True)
    out = run_dir / "carve.json"
    t0 = time.perf_counter()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if mode in ("sequential", "openmp"):
        t = 1 if mode == "sequential" else threads
        p = subprocess.run([str(CARVE_EXE), "--image", image, "--out", str(out), "--threads", str(t)],
                           capture_output=True, text=True, creationflags=flags)
        if p.returncode != 0:
            raise RuntimeError(f"carving failed: {p.stderr.strip()}")
        res = json.loads(out.read_text(encoding="utf-8"))
        res["units"] = t
        res["workers"] = [{"id": s["thread"], "kind": "thread", "state": "done", "hits": s["hits"], "busy_s": s["busy_s"]}
                          for s in res["thread_stats"]]
    else:
        mpiexec = mpiexec_path()
        if not mpiexec:
            raise RuntimeError("mpiexec not found")
        jobf = run_dir / "job.json"
        jobf.write_text(json.dumps({"image": image, "out": str(out), "carve_exe": str(CARVE_EXE),
                                    "threads": threads if mode == "hybrid" else 1}), encoding="utf-8")
        if job is not None:
            job["live"] = {"mode": f"carve-{mode}", "processes": processes, "threads": threads, "done": 0, "total": 1,
                           "workers": [{"id": w, "kind": "process", "state": "busy", "files": 0, "bytes": 0, "busy_s": 0}
                                       for w in range(1, processes)]}
        p = subprocess.run([mpiexec, "-n", str(processes), sys.executable, "-m", "forensicx.engine.mpi_carve", str(jobf)],
                           cwd=str(BACKEND_DIR), capture_output=True, text=True, creationflags=flags)
        if p.returncode != 0 or not out.exists():
            raise RuntimeError(f"MPI carving failed: {(p.stdout + p.stderr)[-1200:]}")
        res = json.loads(out.read_text(encoding="utf-8"))
    return res, time.perf_counter() - t0


def _classify_zip(path: str) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
        if any(n.startswith("ppt/") for n in names):
            return "pptx"
    except zipfile.BadZipFile:
        pass
    return "zip"


def run_carve(job: dict, case_id: int, image_id: int, mode: str, processes: int, threads: int, user: str) -> dict:
    if not carve_available():
        raise RuntimeError("Carving engine not built. Run native\\build.bat.")
    img = db.row("SELECT * FROM disk_images WHERE id=? AND case_id=?", (image_id, case_id))
    if not img:
        raise RuntimeError("Disk image not found")
    job["stage"] = f"Carving deleted files - {CARVE_LABEL[mode]}"
    run_dir = RUNS_DIR / f"carve_{image_id}_{int(time.time())}"
    res, wall = _carve_engine(mode, img["path"], processes, threads, run_dir, job)
    shutil.rmtree(run_dir, ignore_errors=True)

    # extraction: copy every carved byte range out of the image into the case store
    job["stage"] = f"Extracting {len(res['files'])} recovered files"
    t0 = time.perf_counter()
    out_dir = CARVED_DIR / str(case_id) / str(image_id)
    old = db.rows("SELECT id FROM evidence WHERE image_id=?", (image_id,))
    with db.tx() as c:
        for o in old:
            c.execute("DELETE FROM keyword_hits WHERE evidence_id=?", (o["id"],))
            c.execute("DELETE FROM artifacts WHERE evidence_id=?", (o["id"],))
            c.execute("DELETE FROM exif WHERE evidence_id=?", (o["id"],))
        c.execute("DELETE FROM evidence WHERE image_id=?", (image_id,))
    if out_dir.exists():
        shutil.rmtree(out_dir, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
    out_dir.mkdir(parents=True, exist_ok=True)
    label = safe_label(device_label(img["device_id"]) or f"image{image_id}")
    rows = []
    with open(img["path"], "rb") as src:
        for h in res["files"]:
            src.seek(h["offset"])
            data = src.read(h["length"])
            ext = EXT.get(h["type"], "bin")
            name = f"carved_{h['offset']:012d}.{ext}"
            dest = out_dir / name
            dest.write_bytes(data)
            if ext == "zip":
                real = _classify_zip(str(dest))
                if real != "zip":
                    new = dest.with_suffix("." + real)
                    dest.rename(new)
                    dest, name, ext = new, new.name, real
            os.chmod(dest, stat.S_IREAD)
            rows.append((f"{label}/carved/{name}", str(dest), name, ext, len(data), hashlib.sha256(data).hexdigest(), h["offset"]))
    now = time.time()
    with db.tx() as c:
        for rel, absp, name, ext, size, sha, off in rows:
            c.execute("""INSERT INTO evidence(case_id, rel_path, abs_path, name, ext, size, created, modified, accessed,
                         ingest_sha256, ingest_at, integrity_status, device_id, source, carved_offset, image_id)
                         VALUES(?,?,?,?,?,?,NULL,NULL,NULL,?,?,'pending',?,'carved',?,?)
                         ON CONFLICT(case_id, rel_path) DO NOTHING""",
                      (case_id, rel, absp, name, ext, size, sha, now, img["device_id"], off, image_id))
        extract_s = time.perf_counter() - t0
        c.execute("""INSERT INTO carve_runs(case_id, image_id, mode, processes, threads, units, scan_s, extract_s, wall_s,
                     files, started_at, workers, detail, benchmark, user) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                  (case_id, image_id, mode, processes, threads, res.get("units"), res["scan_s"], extract_s, wall,
                   len(rows), now, json.dumps(res.get("workers", [])), json.dumps(res.get("detail", {})), user))
        c.execute("UPDATE disk_images SET carved_count=?, last_carve_at=? WHERE id=?", (len(rows), now, image_id))
    db.audit(user, "file_carving", f"{CARVE_LABEL[mode]}: {len(rows)} files recovered from image #{image_id} "
                                   f"in {res['scan_s']:.3f}s scan", case_id)
    return {"files": len(rows), "scan_s": res["scan_s"], "extract_s": extract_s, "wall_s": wall}


def carve_configs() -> list[dict]:
    t = sorted({2, CPU_COUNT})
    w = sorted({2, CPU_COUNT})
    return ([{"mode": "sequential", "processes": 1, "threads": 1}]
            + [{"mode": "openmp", "processes": 1, "threads": x} for x in t]
            + [{"mode": "mpi", "processes": x + 1, "threads": 1} for x in w]
            + [{"mode": "hybrid", "processes": 3, "threads": max(1, CPU_COUNT // 2)}])


def carve_label(c: dict) -> str:
    return {"sequential": "Sequential", "openmp": f"OpenMP {c['threads']}T", "mpi": f"MPI {c['processes'] - 1}W",
            "hybrid": f"Hybrid {c['processes'] - 1}W×{c['threads']}T"}[c["mode"]]


def carve_benchmark(job: dict, case_id: int, image_id: int, repeats: int, user: str) -> dict:
    from .services import mpiexec_path
    img = db.row("SELECT * FROM disk_images WHERE id=? AND case_id=?", (image_id, case_id))
    if not img:
        raise RuntimeError("Disk image not found")
    configs = carve_configs()
    if not mpiexec_path():
        configs = [c for c in configs if c["mode"] in ("sequential", "openmp")]
    job["stage"] = "Warm-up: loading the image into the OS file cache"
    with open(img["path"], "rb", buffering=0) as f:
        while f.read(1 << 22):
            pass
    results, prints = [], set()
    for i, cfg in enumerate(configs):
        times, walls, last = [], [], None
        for r in range(repeats):
            job["stage"] = f"Carving benchmark [{i + 1}/{len(configs)}] {carve_label(cfg)} - run {r + 1}/{repeats}"
            job["done"], job["total"] = i * repeats + r, len(configs) * repeats
            res, wall = _carve_engine(cfg["mode"], img["path"], cfg["processes"], cfg["threads"],
                                      RUNS_DIR / f"carvebench_{image_id}_{i}_{r}", job)
            shutil.rmtree(RUNS_DIR / f"carvebench_{image_id}_{i}_{r}", ignore_errors=True)
            times.append(res["scan_s"])
            walls.append(wall)
            prints.add(json.dumps([(h["offset"], h["length"]) for h in res["files"]]))
            last = res
        results.append({"label": carve_label(cfg), **cfg, "units": last.get("units", 1), "times": times,
                        "scan_s": statistics.median(times), "wall_s": statistics.median(walls), "files": len(last["files"]),
                        "workers": last.get("workers", [])})
        with db.tx() as c:
            c.execute("""INSERT INTO carve_runs(case_id, image_id, mode, processes, threads, units, scan_s, wall_s, files,
                         started_at, workers, detail, benchmark, user) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
                      (case_id, image_id, cfg["mode"], cfg["processes"], cfg["threads"], last.get("units", 1),
                       statistics.median(times), statistics.median(walls), len(last["files"]), time.time(),
                       json.dumps(last.get("workers", [])), json.dumps({"times": times}), user))
    base = results[0]["scan_s"]
    for r in results:
        r["speedup"] = base / r["scan_s"] if r["scan_s"] else None
        r["efficiency"] = r["speedup"] / r["units"] * 100 if r["speedup"] else None
    consistent = len(prints) == 1
    db.audit(user, "carving_benchmark", f"image #{image_id}: {len(results)} configurations, identical results={consistent}", case_id)
    return {"results": results, "consistent": consistent, "image_size": img["size"]}


# ------------------------------------------------------------------ hash sets
def import_hashset(name: str, kind: str, description: str, text: str, user: str) -> dict:
    if kind not in ("known_bad", "known_good"):
        raise ValueError("kind must be known_bad or known_good")
    entries = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = [p.strip() for p in ln.replace("\t", ",").split(",", 1)]
        h = parts[0].lower()
        if len(h) == 64 and all(ch in "0123456789abcdef" for ch in h):
            entries.append((h, parts[1] if len(parts) > 1 else ""))
    if not entries:
        raise ValueError("No SHA-256 hashes found. Use one hash per line, optionally followed by ,description")
    with db.tx() as c:
        cur = c.execute("INSERT INTO hashsets(name, kind, description, count, created_at, user) VALUES(?,?,?,?,?,?)",
                        (name, kind, description, len(entries), time.time(), user))
        hid = cur.lastrowid
        c.executemany("INSERT INTO hashset_entries(hashset_id, sha256, description) VALUES(?,?,?)",
                      [(hid, h, d) for h, d in entries])
    db.audit(user, "hashset_imported", f"{name} ({kind}, {len(entries)} hashes)")
    return {"id": hid, "count": len(entries)}


def hash_matches(case_id: int) -> list[dict]:
    return db.rows("""SELECT e.id evidence_id, e.rel_path, e.name, e.size, e.type_desc, e.source,
                             COALESCE(e.sha256, e.ingest_sha256) sha256, h.id hashset_id, h.name hashset, h.kind,
                             he.description
                      FROM evidence e
                      JOIN hashset_entries he ON he.sha256 = COALESCE(e.sha256, e.ingest_sha256)
                      JOIN hashsets h ON h.id = he.hashset_id
                      WHERE e.case_id=? ORDER BY h.kind DESC, e.rel_path""", (case_id,))
