"""ForensicX REST API (FastAPI).

Run:  uvicorn forensicx.main:app --port 8000      (from the backend/ folder)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import artifacts, auth, db, forensics, jobs, reports, services
from .config import CARVE_EXE, CPU_COUNT, DATA_DIR, EVIDENCE_DIR, FRONTEND_DIST, OMP_EXE, REPORTS_DIR

app = FastAPI(title="ForensicX API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

db.init()
auth.ensure_default_user()

User = Depends(auth.current_user)
Writer = Depends(auth.writer)
Admin = Depends(auth.admin)


def _case(case_id: int) -> dict:
    c = db.row("SELECT * FROM cases WHERE id=?", (case_id,))
    if not c:
        raise HTTPException(404, "Case not found")
    return c


def _require_idle():
    if jobs.busy():
        raise HTTPException(409, "Another analysis job is running. Wait for it to finish; jobs run one at a time "
                                 "so their timings stay accurate.")


# ---------------------------------------------------------------------- auth
@app.post("/api/auth/login")
def login(body: dict = Body(...)):
    token, user = auth.login(body.get("username", ""), body.get("password", ""))
    return {"token": token, "user": user}


@app.get("/api/auth/me")
def me(user=User):
    return user


@app.post("/api/auth/logout")
def logout(body: dict = Body(default={}), user=User):
    if body.get("token"):
        auth.logout(body["token"])
    return {"ok": True}


@app.post("/api/auth/change-password")
def change_password(body: dict = Body(...), user=User):
    auth.change_password(user, body.get("current", ""), body.get("new", ""))
    return {"ok": True}


# -------------------------------------------------------------------- system
_mpi_version_cache: dict = {}


def _mpi_version() -> str | None:
    if "v" not in _mpi_version_cache:
        try:
            out = subprocess.run([sys.executable, "-c", "from mpi4py import MPI;print(MPI.Get_library_version().splitlines()[0])"],
                                 capture_output=True, text=True, timeout=30,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _mpi_version_cache["v"] = out.stdout.strip() or None
        except Exception:
            _mpi_version_cache["v"] = None
    return _mpi_version_cache["v"]


@app.get("/api/system")
def system(user=User):
    omp_info = None
    if services.omp_available():
        try:
            omp_info = json.loads(subprocess.run([str(OMP_EXE), "--info"], capture_output=True, text=True, timeout=10,
                                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout)
        except Exception:
            omp_info = None
    return {"cpu_count": CPU_COUNT, "platform": platform.platform(), "python": sys.version.split()[0],
            "processor": platform.processor(), "omp_engine": str(OMP_EXE) if services.omp_available() else None,
            "omp_info": omp_info, "mpiexec": services.mpiexec_path(), "mpi_library": _mpi_version(),
            "carve_engine": str(CARVE_EXE) if forensics.carve_available() else None,
            "data_dir": str(DATA_DIR)}


@app.get("/api/settings")
def get_settings(user=User):
    return db.get_settings()


@app.put("/api/settings")
def put_settings(body: dict = Body(...), user=Admin):
    s = db.save_settings(body)
    db.audit(user["username"], "settings_updated", ", ".join(body.keys()))
    return s


# --------------------------------------------------------------------- cases
def _case_summary(c: dict) -> dict:
    s = db.row("""SELECT COUNT(*) files, COALESCE(SUM(size),0) bytes,
                  SUM(CASE WHEN sha256 IS NOT NULL THEN 1 ELSE 0 END) analysed,
                  SUM(CASE WHEN integrity_status='verified' THEN 1 ELSE 0 END) verified,
                  SUM(CASE WHEN integrity_status IN ('modified','missing') THEN 1 ELSE 0 END) compromised,
                  SUM(mismatch) mismatches FROM evidence WHERE case_id=?""", (c["id"],))
    return {**c, **{k: (v or 0) for k, v in s.items()}}


@app.get("/api/cases")
def list_cases(user=User):
    return [_case_summary(c) for c in db.rows("SELECT * FROM cases ORDER BY id DESC")]


@app.post("/api/cases")
def create_case(body: dict = Body(...), user=Writer):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Case name is required")
    with db.tx() as c:
        cur = c.execute("""INSERT INTO cases(name, description, investigator, source_type, created_at, fir_number, case_type,
                           court, complainant, suspect, offence, incident_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (name, body.get("description", ""), body.get("investigator") or user["full_name"], "upload",
                         time.time(), *[body.get(k) or None for k in CASE_FIELDS]))
        cid = cur.lastrowid
    (EVIDENCE_DIR / str(cid)).mkdir(parents=True, exist_ok=True)
    with db.tx() as c:
        c.execute("UPDATE cases SET evidence_path=? WHERE id=?", (str(EVIDENCE_DIR / str(cid)), cid))
    db.audit(user["username"], "case_created", name, cid)
    return _case_summary(_case(cid))


@app.get("/api/cases/{case_id}")
def get_case(case_id: int, user=User):
    return _case_summary(_case(case_id))


CASE_FIELDS = ("fir_number", "case_type", "court", "complainant", "suspect", "offence", "incident_date")


@app.put("/api/cases/{case_id}")
def update_case(case_id: int, body: dict = Body(...), user=Writer):
    _case(case_id)
    allowed = ("name", "description", "investigator") + CASE_FIELDS
    vals = {k: body[k] for k in allowed if k in body}
    if vals:
        with db.tx() as c:
            c.execute(f"UPDATE cases SET {', '.join(f'{k}=?' for k in vals)} WHERE id=?", (*vals.values(), case_id))
        db.audit(user["username"], "case_updated", ", ".join(vals), case_id)
    return _case_summary(_case(case_id))


@app.delete("/api/cases/{case_id}")
def delete_case(case_id: int, user=Writer):
    c = _case(case_id)
    _require_idle()
    with db.tx() as cx:
        for t in ("keyword_hits", "evidence", "runs", "benchmarks", "devices", "custody", "disk_images", "carve_runs",
                  "artifacts", "exif", "reports_log"):
            cx.execute(f"DELETE FROM {t} WHERE case_id=?", (case_id,))
        cx.execute("DELETE FROM cases WHERE id=?", (case_id,))
    # remove ONLY our own uploaded copies; a registered external folder is never touched
    def onerr(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    for own in (EVIDENCE_DIR / str(case_id), forensics.CARVED_DIR / str(case_id)):
        if own.exists():
            shutil.rmtree(own, onerror=onerr)
    db.audit(user["username"], "case_deleted", c["name"], case_id)
    return {"ok": True}


# ------------------------------------------------------------------ evidence
def _safe_rel(rel: str) -> str:
    p = PurePosixPath(rel.replace("\\", "/"))
    parts = [x for x in p.parts if x not in ("", ".", "..", "/") and ":" not in x]
    if not parts:
        raise HTTPException(400, f"Invalid file path: {rel!r}")
    return "/".join(parts)


@app.post("/api/cases/{case_id}/upload")
async def upload(case_id: int, files: list[UploadFile] = File(...), paths: list[str] = Form(default=[]),
                 mtimes: list[str] = Form(default=[]), device_id: int | None = Form(default=None), user=Writer):
    """Store uploaded evidence as read-only copies, hashing each file AS IT IS RECEIVED."""
    _case(case_id)
    root = EVIDENCE_DIR / str(case_id)
    prefix = forensics.safe_label(forensics.device_label(device_id)) + "/" if forensics.device_label(device_id) else ""
    added = []
    for i, uf in enumerate(files):
        rel = prefix + _safe_rel(paths[i] if i < len(paths) and paths[i] else uf.filename or f"file_{i}")
        dest = root / rel
        if db.row("SELECT id FROM evidence WHERE case_id=? AND rel_path=?", (case_id, rel)) or dest.exists():
            stem, suf, k = dest.stem, dest.suffix, 1
            while dest.exists():
                dest = dest.with_name(f"{stem} ({k}){suf}")
                k += 1
            rel = dest.relative_to(root).as_posix()
        dest.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256()
        with open(dest, "wb") as out:
            while chunk := await uf.read(1 << 20):
                h.update(chunk)
                out.write(chunk)
        if i < len(mtimes) and mtimes[i]:
            try:  # keep the original last-modified time the browser reported
                mt = float(mtimes[i]) / 1000.0
                os.utime(dest, (mt, mt))
            except (ValueError, OSError):
                pass
        os.chmod(dest, stat.S_IREAD)  # the evidence copy is read-only
        with db.tx() as cx:
            services.add_evidence_row(cx, case_id, rel, str(dest), h.hexdigest(), device_id, "upload")
        added.append(rel)
    db.audit(user["username"], "evidence_uploaded", f"{len(added)} files", case_id)
    return {"added": len(added), "files": added}


@app.post("/api/cases/{case_id}/register-folder")
def register_folder(case_id: int, body: dict = Body(...), user=Writer):
    c = _case(case_id)
    path = (body.get("path") or "").strip().strip('"')
    if not path or not os.path.isdir(path):
        raise HTTPException(400, "Folder not found on the server machine")
    _require_idle()
    return jobs.submit("ingest", services.register_folder, case_id=case_id, user=user["username"],
                       title=f"Register folder for {c['name']}", root=path, device_id=body.get("device_id") or None)


@app.get("/api/cases/{case_id}/evidence")
def evidence(case_id: int, user=User):
    _case(case_id)
    files = db.rows("SELECT * FROM evidence WHERE case_id=? ORDER BY rel_path", (case_id,))
    hit_counts = {r["evidence_id"]: r["n"] for r in db.rows(
        "SELECT evidence_id, SUM(count) n FROM keyword_hits WHERE case_id=? GROUP BY evidence_id", (case_id,))}
    dup = {r["sha256"]: r["n"] for r in db.rows(
        "SELECT sha256, COUNT(*) n FROM evidence WHERE case_id=? AND sha256 IS NOT NULL GROUP BY sha256 HAVING n>1", (case_id,))}
    devices = {d["id"]: d["label"] for d in db.rows("SELECT id, label FROM devices WHERE case_id=?", (case_id,))}
    flags: dict[int, dict] = {}
    for m in forensics.hash_matches(case_id):
        flags.setdefault(m["evidence_id"], {"kind": m["kind"], "hashset": m["hashset"], "description": m["description"]})
        if m["kind"] == "known_bad":
            flags[m["evidence_id"]] = {"kind": "known_bad", "hashset": m["hashset"], "description": m["description"]}
    for f in files:
        f["keyword_hits"] = hit_counts.get(f["id"], 0)
        f["duplicate_count"] = dup.get(f["sha256"], 0)
        f["device"] = devices.get(f["device_id"])
        f["hash_flag"] = flags.get(f["id"])
    return files


# ------------------------------------------------------------------ analysis
@app.post("/api/cases/{case_id}/analyze")
def analyze(case_id: int, body: dict = Body(...), user=Writer):
    c = _case(case_id)
    _require_idle()
    s = db.get_settings()
    mode = body.get("mode", "mpi")
    if mode not in services.MODES:
        raise HTTPException(400, "mode must be sequential, openmp, mpi or hybrid")
    processes = int(body.get("processes") or s["mpi_processes"])
    threads = int(body.get("threads") or (s["hybrid_threads"] if mode == "hybrid" else s["omp_threads"]))
    keywords = [k for k in (body.get("keywords") or s["default_keywords"]) if k.strip()]
    return jobs.submit("analysis", services.run_analysis, case_id=case_id, user=user["username"],
                       title=f"{services.MODE_LABEL[mode]} analysis - {c['name']}", mode=mode,
                       processes=processes if mode in ("mpi", "hybrid") else 1,
                       threads=threads if mode in ("openmp", "hybrid") else 1, keywords=keywords)


@app.post("/api/cases/{case_id}/verify")
def verify(case_id: int, user=Writer):
    c = _case(case_id)
    _require_idle()
    return jobs.submit("verify", services.verify_integrity, case_id=case_id, user=user["username"],
                       title=f"Integrity verification - {c['name']}")


@app.post("/api/cases/{case_id}/benchmark")
def benchmark(case_id: int, body: dict = Body(default={}), user=Writer):
    c = _case(case_id)
    _require_idle()
    s = db.get_settings()
    repeats = max(1, min(10, int(body.get("repeats") or s["benchmark_repeats"])))
    keywords = [k for k in (body.get("keywords") or s["default_keywords"]) if k.strip()]
    return jobs.submit("benchmark", services.run_benchmark, case_id=case_id, user=user["username"],
                       title=f"Performance benchmark - {c['name']}", keywords=keywords, repeats=repeats,
                       configs=body.get("configs"))


@app.get("/api/benchmark/defaults")
def benchmark_defaults(user=User):
    return [{**c, "label": services.config_label(c)} for c in services.default_benchmark_configs()]


@app.get("/api/jobs")
def list_jobs(user=User):
    return {"active": jobs.active(), "recent": jobs.recent()}


@app.get("/api/jobs/{job_id}")
def job(job_id: str, user=User):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404, "Job not found")
    return j


# ------------------------------------------------------------- results views
@app.get("/api/cases/{case_id}/duplicates")
def duplicates(case_id: int, user=User):
    _case(case_id)
    groups = db.rows("""SELECT sha256, COUNT(*) n, SUM(size) bytes, MAX(size) size FROM evidence
                        WHERE case_id=? AND sha256 IS NOT NULL GROUP BY sha256 HAVING n>1 ORDER BY n DESC, size DESC""",
                     (case_id,))
    for g in groups:
        g["files"] = db.rows("""SELECT id, rel_path, name, ext, size, modified, created, type_desc, integrity_status
                                FROM evidence WHERE case_id=? AND sha256=? ORDER BY modified""", (case_id, g["sha256"]))
        g["wasted_bytes"] = g["size"] * (g["n"] - 1)
    return groups


@app.get("/api/cases/{case_id}/keywords")
def keyword_results(case_id: int, user=User):
    _case(case_id)
    last = db.row("""SELECT id, keywords, mode, finished_at FROM runs WHERE case_id=? AND benchmark_id IS NULL
                     AND status='done' ORDER BY id DESC LIMIT 1""", (case_id,))
    hits = db.rows("""SELECT k.keyword, k.count, k.snippets, e.id evidence_id, e.rel_path, e.name, e.type_desc, e.text_status
                      FROM keyword_hits k JOIN evidence e ON e.id=k.evidence_id WHERE k.case_id=?
                      ORDER BY k.count DESC""", (case_id,))
    for h in hits:
        h["snippets"] = json.loads(h["snippets"])
    status = db.rows("""SELECT text_status, COUNT(*) n FROM evidence WHERE case_id=? GROUP BY text_status""", (case_id,))
    unsearchable = db.rows("""SELECT id, rel_path, name, ext, type_desc, text_status, text_error FROM evidence
                              WHERE case_id=? AND text_status IN ('not_text','too_large','extract_failed')
                              ORDER BY text_status, rel_path""", (case_id,))
    return {"run": {**last, "keywords": json.loads(last["keywords"])} if last else None, "hits": hits,
            "status": status, "unsearchable": unsearchable}


@app.get("/api/cases/{case_id}/timeline")
def timeline(case_id: int, start: str | None = None, end: str | None = None, user=User):
    _case(case_id)
    t0 = dt.datetime.fromisoformat(start).timestamp() if start else None
    t1 = (dt.datetime.fromisoformat(end) + dt.timedelta(days=1)).timestamp() if end else None
    events = []
    for f in db.rows("SELECT id, rel_path, name, type_desc, ext, size, created, modified, accessed, mismatch FROM evidence WHERE case_id=?",
                     (case_id,)):
        for kind in ("created", "modified", "accessed"):
            ts = f[kind]
            if not ts or (t0 and ts < t0) or (t1 and ts >= t1):
                continue
            events.append({"ts": ts, "event": kind, "evidence_id": f["id"], "rel_path": f["rel_path"], "name": f["name"],
                           "type": f["type_desc"] or f["ext"], "size": f["size"], "mismatch": f["mismatch"]})
    kinds = {"browser_visit": "web visit", "browser_download": "download", "usb_device": "USB connected",
             "recent_file": "file opened", "sms": "message", "call": "call", "shell_command": "command"}
    for a in db.rows("""SELECT a.kind, a.ts, a.title, a.evidence_id, e.rel_path FROM artifacts a
                        JOIN evidence e ON e.id=a.evidence_id WHERE a.case_id=? AND a.ts IS NOT NULL""", (case_id,)):
        if (t0 and a["ts"] < t0) or (t1 and a["ts"] >= t1) or a["kind"] not in kinds:
            continue
        events.append({"ts": a["ts"], "event": kinds[a["kind"]], "artifact": True, "evidence_id": a["evidence_id"],
                       "rel_path": a["rel_path"], "name": a["title"], "type": a["kind"], "size": None, "mismatch": 0})
    for x in db.rows("""SELECT x.taken, x.lat, x.lon, x.model, e.id, e.rel_path, e.name FROM exif x
                        JOIN evidence e ON e.id=x.evidence_id WHERE x.case_id=? AND x.taken IS NOT NULL""", (case_id,)):
        if (t0 and x["taken"] < t0) or (t1 and x["taken"] >= t1):
            continue
        where = f" at {x['lat']:.4f}, {x['lon']:.4f}" if x["lat"] is not None else ""
        events.append({"ts": x["taken"], "event": "photo taken", "artifact": True, "evidence_id": x["id"],
                       "rel_path": x["rel_path"], "name": f"{x['name']} ({x['model'] or 'camera'}){where}",
                       "type": "exif", "size": None, "mismatch": 0})
    events.sort(key=lambda e: e["ts"])
    return events


@app.get("/api/cases/{case_id}/runs")
def runs(case_id: int, user=User):
    _case(case_id)
    rs = db.rows("SELECT * FROM runs WHERE case_id=? AND benchmark_id IS NULL ORDER BY id DESC LIMIT 50", (case_id,))
    for r in rs:
        r["workers"] = json.loads(r["workers"] or "[]")
        r["detail"] = json.loads(r["detail"] or "{}")
        r["keywords"] = json.loads(r["keywords"] or "[]")
    return rs


@app.get("/api/benchmarks")
def benchmarks(case_id: int | None = None, user=User):
    q = "SELECT b.*, c.name case_name FROM benchmarks b LEFT JOIN cases c ON c.id=b.case_id"
    rs = db.rows(q + (" WHERE b.case_id=?" if case_id else "") + " ORDER BY b.id DESC LIMIT 30",
                 (case_id,) if case_id else ())
    for r in rs:
        r["results"] = json.loads(r["results"] or "[]")
        r["config"] = json.loads(r["config"] or "{}")
    return rs


@app.get("/api/monitor")
def monitor(user=User):
    """Live MPI and OpenMP worker status. When nothing runs, shows the latest parallel run."""
    active = jobs.active()
    last = db.row("""SELECT r.*, c.name case_name FROM runs r LEFT JOIN cases c ON c.id=r.case_id
                     WHERE r.mode IN ('mpi','hybrid') AND r.status='done' ORDER BY r.id DESC LIMIT 1""")
    if last:
        last["workers"] = json.loads(last["workers"] or "[]")
        last["detail"] = json.loads(last["detail"] or "{}")
    return {"active": active, "last_mpi_run": last, "mpiexec": services.mpiexec_path(), "cpu_count": CPU_COUNT}


@app.get("/api/dashboard")
def dashboard(case_id: int | None = None, user=User):
    where, p = ("WHERE case_id=?", (case_id,)) if case_id else ("", ())
    s = db.row(f"""SELECT COUNT(*) files, COALESCE(SUM(size),0) bytes,
                   SUM(CASE WHEN sha256 IS NOT NULL AND error IS NULL THEN 1 ELSE 0 END) analysed,
                   SUM(CASE WHEN integrity_status='verified' THEN 1 ELSE 0 END) verified,
                   SUM(CASE WHEN integrity_status='modified' THEN 1 ELSE 0 END) modified,
                   SUM(CASE WHEN integrity_status='missing' THEN 1 ELSE 0 END) missing,
                   SUM(CASE WHEN integrity_status='pending' THEN 1 ELSE 0 END) pending,
                   SUM(mismatch) mismatches FROM evidence {where}""", p)
    s = {k: (v or 0) for k, v in s.items()}
    dup = db.row(f"""SELECT COUNT(*) groups, COALESCE(SUM(n-1),0) extra FROM
                     (SELECT COUNT(*) n FROM evidence {where} {'AND' if where else 'WHERE'} sha256 IS NOT NULL
                      GROUP BY case_id, sha256 HAVING n>1)""", p)
    hits = db.row(f"SELECT COUNT(DISTINCT evidence_id) files, COALESCE(SUM(count),0) total FROM keyword_hits {where}", p)
    types = db.rows(f"""SELECT COALESCE(type_desc, 'Not analysed') type, COUNT(*) n, SUM(size) bytes FROM evidence {where}
                        GROUP BY type ORDER BY n DESC""", p)
    recent = db.rows(f"""SELECT r.id, r.case_id, r.mode, r.processes, r.threads, r.processing_s, r.wall_s, r.file_count,
                         r.finished_at, r.status, c.name case_name FROM runs r LEFT JOIN cases c ON c.id=r.case_id
                         WHERE r.benchmark_id IS NULL {'AND r.case_id=?' if case_id else ''} ORDER BY r.id DESC LIMIT 8""", p)
    bench = db.row(f"""SELECT * FROM benchmarks WHERE status='done' {'AND case_id=?' if case_id else ''}
                       ORDER BY id DESC LIMIT 1""", p)
    if bench:
        bench["results"] = json.loads(bench["results"] or "[]")
    audit = db.rows(f"""SELECT * FROM audit_log {where} ORDER BY id DESC LIMIT 12""", p)
    forensic = {
        "devices": db.scalar(f"SELECT COUNT(*) FROM devices {where}", p),
        "images": db.scalar(f"SELECT COUNT(*) FROM disk_images {where}", p),
        "carved": db.scalar(f"SELECT COUNT(*) FROM evidence {where} {'AND' if where else 'WHERE'} source='carved'", p),
        "artifacts": db.scalar(f"SELECT COUNT(*) FROM artifacts {where}", p),
        "gps_photos": db.scalar(f"SELECT COUNT(*) FROM exif {where} {'AND' if where else 'WHERE'} lat IS NOT NULL", p),
        "known_bad": len([m for m in forensics.hash_matches(case_id) if m["kind"] == "known_bad"]) if case_id else 0,
    }
    return {"stats": s, "duplicates": dup, "keyword_hits": hits, "types": types, "recent_runs": recent,
            "benchmark": bench, "active_job": jobs.active(), "audit": audit,
            "cases": db.scalar("SELECT COUNT(*) FROM cases"), "forensic": forensic}


@app.get("/api/audit")
def audit_log(case_id: int | None = None, user=User):
    if case_id:
        return db.rows("SELECT * FROM audit_log WHERE case_id=? ORDER BY id DESC LIMIT 200", (case_id,))
    return db.rows("SELECT * FROM audit_log ORDER BY id DESC LIMIT 200")


# ------------------------------------------------------------------- reports
@app.get("/api/cases/{case_id}/report.pdf")
def report_pdf(case_id: int, user=User):
    c = _case(case_id)
    pdf = reports.build_pdf(case_id, user["full_name"] or user["username"], db.get_settings()["organization"])
    fname = f"ForensicX_case{case_id}_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
    digest = hashlib.sha256(pdf).hexdigest()
    (REPORTS_DIR / fname).write_bytes(pdf)  # an exact copy is kept, so the report can be checked later
    with db.tx() as cx:
        cx.execute("INSERT INTO reports_log(case_id, ts, user, sha256, path, size) VALUES(?,?,?,?,?,?)",
                   (case_id, time.time(), user["username"], digest, str(REPORTS_DIR / fname), len(pdf)))
    db.audit(user["username"], "report_pdf", f"{fname} · SHA-256 {digest}", case_id)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                                                 "X-Report-SHA256": digest})


@app.get("/api/cases/{case_id}/export.csv")
def export_csv(case_id: int, kind: str = Query("files"), user=User):
    _case(case_id)
    try:
        data = reports.build_csv(case_id, kind)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(user["username"], "report_csv", kind, case_id)
    fname = f"ForensicX_case{case_id}_{kind}.csv"
    return Response("﻿" + data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})




# ============================================================ device forensics
# ---- users (admin)
@app.get("/api/users")
def users(user=Admin):
    return auth.list_users()


@app.post("/api/users")
def add_user(body: dict = Body(...), user=Admin):
    u = auth.create_user(body.get("username", ""), body.get("full_name", ""), body.get("role", "investigator"),
                         body.get("password", ""))
    db.audit(user["username"], "user_created", f"{u['username']} ({u['role']})")
    return u


@app.put("/api/users/{user_id}")
def edit_user(user_id: int, body: dict = Body(...), user=Admin):
    auth.update_user(user_id, user, body.get("role"), body.get("active"))
    db.audit(user["username"], "user_updated", f"user #{user_id}: {body}")
    return {"ok": True}


# ---- seized devices and chain of custody
DEVICE_FIELDS = ("label", "device_type", "make", "model", "serial", "seal_number", "seized_from", "seized_at",
                 "seized_by", "seizure_location", "condition", "notes")


@app.get("/api/cases/{case_id}/devices")
def devices(case_id: int, user=User):
    _case(case_id)
    ds = db.rows("SELECT * FROM devices WHERE case_id=? ORDER BY id", (case_id,))
    for d in ds:
        d["files"] = db.scalar("SELECT COUNT(*) FROM evidence WHERE device_id=?", (d["id"],))
        d["images"] = db.scalar("SELECT COUNT(*) FROM disk_images WHERE device_id=?", (d["id"],))
    return ds


@app.post("/api/cases/{case_id}/devices")
def add_device(case_id: int, body: dict = Body(...), user=Writer):
    _case(case_id)
    if not (body.get("label") or "").strip():
        raise HTTPException(400, "A device label is required (e.g. 'Laptop - Dell Latitude')")
    with db.tx() as c:
        cur = c.execute(f"INSERT INTO devices(case_id, {', '.join(DEVICE_FIELDS)}, created_at) VALUES(?,{','.join('?' * len(DEVICE_FIELDS))},?)",
                        (case_id, *[body.get(k) or None for k in DEVICE_FIELDS], time.time()))
        did = cur.lastrowid
        c.execute("""INSERT INTO custody(case_id, device_id, ts, action, from_person, to_person, purpose, location, user)
                     VALUES(?,?,?,?,?,?,?,?,?)""",
                  (case_id, did, time.time(), "seized", body.get("seized_from") or "-", body.get("seized_by") or user["full_name"],
                   "Seizure", body.get("seizure_location") or "-", user["username"]))
    db.audit(user["username"], "device_added", f"{body.get('label')} · seal {body.get('seal_number') or '-'}", case_id)
    return db.row("SELECT * FROM devices WHERE id=?", (did,))


@app.put("/api/devices/{device_id}")
def edit_device(device_id: int, body: dict = Body(...), user=Writer):
    d = db.row("SELECT * FROM devices WHERE id=?", (device_id,))
    if not d:
        raise HTTPException(404, "Device not found")
    vals = {k: body[k] for k in DEVICE_FIELDS if k in body}
    if vals:
        with db.tx() as c:
            c.execute(f"UPDATE devices SET {', '.join(f'{k}=?' for k in vals)} WHERE id=?", (*vals.values(), device_id))
        db.audit(user["username"], "device_updated", f"{d['label']}: {', '.join(vals)}", d["case_id"])
    return db.row("SELECT * FROM devices WHERE id=?", (device_id,))


@app.get("/api/cases/{case_id}/custody")
def custody(case_id: int, user=User):
    _case(case_id)
    return db.rows("""SELECT c.*, d.label device, d.seal_number FROM custody c LEFT JOIN devices d ON d.id=c.device_id
                      WHERE c.case_id=? ORDER BY c.ts, c.id""", (case_id,))


@app.post("/api/cases/{case_id}/custody")
def add_custody(case_id: int, body: dict = Body(...), user=Writer):
    _case(case_id)
    if not body.get("device_id") or not body.get("to_person"):
        raise HTTPException(400, "Choose a device and who receives it")
    with db.tx() as c:
        c.execute("""INSERT INTO custody(case_id, device_id, ts, action, from_person, to_person, purpose, location, user)
                     VALUES(?,?,?,?,?,?,?,?,?)""",
                  (case_id, body["device_id"], time.time(), body.get("action") or "transfer", body.get("from_person") or "-",
                   body["to_person"], body.get("purpose") or "-", body.get("location") or "-", user["username"]))
    db.audit(user["username"], "custody_transfer", f"device #{body['device_id']} → {body['to_person']} ({body.get('purpose') or '-'})", case_id)
    return {"ok": True}


# ---- disk images and file carving
@app.get("/api/cases/{case_id}/images")
def images(case_id: int, user=User):
    _case(case_id)
    return db.rows("""SELECT i.*, d.label device FROM disk_images i LEFT JOIN devices d ON d.id=i.device_id
                      WHERE i.case_id=? ORDER BY i.id""", (case_id,))


@app.post("/api/cases/{case_id}/images")
def add_image(case_id: int, body: dict = Body(...), user=Writer):
    c = _case(case_id)
    path = (body.get("path") or "").strip().strip('"')
    if not path or not os.path.isfile(path):
        raise HTTPException(400, "Image file not found on the server machine")
    _require_idle()
    return jobs.submit("image", forensics.register_image, case_id=case_id, user=user["username"],
                       title=f"Register disk image - {c['name']}", path=path, device_id=body.get("device_id") or None)


@app.post("/api/images/{image_id}/carve")
def carve(image_id: int, body: dict = Body(default={}), user=Writer):
    img = db.row("SELECT * FROM disk_images WHERE id=?", (image_id,))
    if not img:
        raise HTTPException(404, "Disk image not found")
    _require_idle()
    mode = body.get("mode", "openmp")
    if mode not in forensics.CARVE_LABEL:
        raise HTTPException(400, "mode must be sequential, openmp, mpi or hybrid")
    s = db.get_settings()
    return jobs.submit("carve", forensics.run_carve, case_id=img["case_id"], user=user["username"],
                       title=f"File carving ({forensics.CARVE_LABEL[mode]}) - image #{image_id}", mode=mode, image_id=image_id,
                       processes=int(body.get("processes") or s["mpi_processes"]),
                       threads=int(body.get("threads") or (s["hybrid_threads"] if mode == "hybrid" else s["omp_threads"])))


@app.post("/api/images/{image_id}/carve-benchmark")
def carve_bench(image_id: int, body: dict = Body(default={}), user=Writer):
    img = db.row("SELECT * FROM disk_images WHERE id=?", (image_id,))
    if not img:
        raise HTTPException(404, "Disk image not found")
    _require_idle()
    return jobs.submit("carve_benchmark", forensics.carve_benchmark, case_id=img["case_id"], user=user["username"],
                       title=f"Carving benchmark - image #{image_id}", image_id=image_id,
                       repeats=max(1, min(10, int(body.get("repeats") or 3))))


@app.get("/api/cases/{case_id}/carve-runs")
def carve_runs(case_id: int, user=User):
    _case(case_id)
    rs = db.rows("SELECT * FROM carve_runs WHERE case_id=? ORDER BY id DESC LIMIT 100", (case_id,))
    for r in rs:
        r["workers"] = json.loads(r["workers"] or "[]")
        r["detail"] = json.loads(r["detail"] or "{}")
    return rs


# ---- hash sets
@app.get("/api/hashsets")
def hashsets(user=User):
    return db.rows("SELECT * FROM hashsets ORDER BY id DESC")


@app.post("/api/hashsets")
async def add_hashset(file: UploadFile = File(...), name: str = Form(...), kind: str = Form(...),
                      description: str = Form(default=""), user=Writer):
    text = (await file.read()).decode("utf-8", "replace")
    try:
        return forensics.import_hashset(name.strip() or file.filename, kind, description, text, user["username"])
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/hashsets/{hashset_id}")
def del_hashset(hashset_id: int, user=Writer):
    with db.tx() as c:
        c.execute("DELETE FROM hashset_entries WHERE hashset_id=?", (hashset_id,))
        c.execute("DELETE FROM hashsets WHERE id=?", (hashset_id,))
    db.audit(user["username"], "hashset_deleted", f"#{hashset_id}")
    return {"ok": True}


@app.get("/api/cases/{case_id}/hash-matches")
def hash_matches(case_id: int, user=User):
    _case(case_id)
    return forensics.hash_matches(case_id)


# ---- artifacts
@app.get("/api/cases/{case_id}/artifacts")
def case_artifacts(case_id: int, kind: str | None = None, user=User):
    _case(case_id)
    q = """SELECT a.*, e.rel_path, e.name file_name, d.label device FROM artifacts a JOIN evidence e ON e.id=a.evidence_id
           LEFT JOIN devices d ON d.id=e.device_id WHERE a.case_id=?"""
    rs = db.rows(q + (" AND a.kind=?" if kind else "") + " ORDER BY a.ts IS NULL, a.ts", (case_id, kind) if kind else (case_id,))
    for r in rs:
        r["detail"] = json.loads(r["detail"] or "{}")
    counts = db.rows("SELECT kind, COUNT(*) n FROM artifacts WHERE case_id=? GROUP BY kind", (case_id,))
    return {"items": rs, "counts": {c["kind"]: c["n"] for c in counts}}


@app.get("/api/cases/{case_id}/photos")
def photos(case_id: int, user=User):
    _case(case_id)
    return db.rows("""SELECT x.*, e.rel_path, e.name, e.sha256, e.source, d.label device FROM exif x
                      JOIN evidence e ON e.id=x.evidence_id LEFT JOIN devices d ON d.id=e.device_id
                      WHERE x.case_id=? ORDER BY x.taken""", (case_id,))


@app.get("/api/evidence/{evidence_id}/content")
def evidence_content(evidence_id: int, user=User):
    """Read-only view of an evidence image (for photo thumbnails)."""
    e = db.row("SELECT abs_path, signature FROM evidence WHERE id=?", (evidence_id,))
    if not e or e["signature"] not in ("jpeg", "png", "gif", "bmp") or not os.path.isfile(e["abs_path"]):
        raise HTTPException(404, "No viewable image")
    return FileResponse(e["abs_path"], media_type=f"image/{e['signature']}")


@app.post("/api/cases/{case_id}/artifacts/extract")
def reextract(case_id: int, user=Writer):
    c = _case(case_id)
    _require_idle()
    return jobs.submit("artifacts", lambda job, case_id, user: artifacts.extract_case(case_id, job), case_id=case_id,
                       user=user["username"], title=f"Artifact extraction - {c['name']}")


@app.get("/api/cases/{case_id}/reports-log")
def reports_log(case_id: int, user=User):
    _case(case_id)
    return db.rows("SELECT id, ts, user, sha256, size FROM reports_log WHERE case_id=? ORDER BY id DESC", (case_id,))


# --------------------------------------------------------- built frontend (optional)
if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
