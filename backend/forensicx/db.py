"""SQLite storage. It holds analysis output only; evidence files are never written."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT,
    password_hash TEXT NOT NULL, salt TEXT NOT NULL, created_at REAL);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at REAL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT, investigator TEXT,
    source_type TEXT, evidence_path TEXT, created_at REAL, status TEXT DEFAULT 'new');
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, rel_path TEXT NOT NULL, abs_path TEXT NOT NULL,
    name TEXT, ext TEXT, size INTEGER, created REAL, modified REAL, accessed REAL,
    ingest_sha256 TEXT, ingest_at REAL,
    sha256 TEXT, signature TEXT, type_desc TEXT, mismatch INTEGER DEFAULT 0, mismatch_reason TEXT,
    text_status TEXT, text_error TEXT, worker INTEGER, analysis_ms REAL, last_run_id INTEGER,
    verify_sha256 TEXT, integrity_status TEXT DEFAULT 'pending', verified_at REAL, error TEXT,
    UNIQUE(case_id, rel_path));
CREATE INDEX IF NOT EXISTS ix_evidence_case ON evidence(case_id);
CREATE INDEX IF NOT EXISTS ix_evidence_hash ON evidence(case_id, sha256);
CREATE TABLE IF NOT EXISTS keyword_hits (
    id INTEGER PRIMARY KEY, case_id INTEGER, run_id INTEGER, evidence_id INTEGER,
    keyword TEXT, count INTEGER, snippets TEXT);
CREATE INDEX IF NOT EXISTS ix_hits_case ON keyword_hits(case_id);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, case_id INTEGER, benchmark_id INTEGER, mode TEXT, processes INTEGER,
    threads INTEGER, units INTEGER, keywords TEXT, status TEXT, started_at REAL, finished_at REAL,
    processing_s REAL, wall_s REAL, file_count INTEGER, total_bytes INTEGER,
    workers TEXT, detail TEXT, error TEXT, user TEXT);
CREATE TABLE IF NOT EXISTS benchmarks (
    id INTEGER PRIMARY KEY, case_id INTEGER, created_at REAL, finished_at REAL, status TEXT,
    config TEXT, results TEXT, file_count INTEGER, total_bytes INTEGER, cpu_count INTEGER,
    consistent INTEGER, error TEXT, user TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY, ts REAL, user TEXT, case_id INTEGER, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, label TEXT NOT NULL, device_type TEXT, make TEXT, model TEXT,
    serial TEXT, seal_number TEXT, seized_from TEXT, seized_at TEXT, seized_by TEXT, seizure_location TEXT,
    condition TEXT, notes TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS custody (
    id INTEGER PRIMARY KEY, case_id INTEGER, device_id INTEGER, ts REAL, action TEXT, from_person TEXT,
    to_person TEXT, purpose TEXT, location TEXT, user TEXT);
CREATE TABLE IF NOT EXISTS disk_images (
    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, device_id INTEGER, path TEXT NOT NULL, size INTEGER,
    sha256 TEXT, registered_at REAL, verify_sha256 TEXT, integrity_status TEXT DEFAULT 'pending', verified_at REAL,
    carved_count INTEGER DEFAULT 0, last_carve_at REAL);
CREATE TABLE IF NOT EXISTS carve_runs (
    id INTEGER PRIMARY KEY, case_id INTEGER, image_id INTEGER, mode TEXT, processes INTEGER, threads INTEGER,
    units INTEGER, scan_s REAL, extract_s REAL, wall_s REAL, files INTEGER, started_at REAL, workers TEXT,
    detail TEXT, benchmark INTEGER DEFAULT 0, user TEXT);
CREATE TABLE IF NOT EXISTS hashsets (
    id INTEGER PRIMARY KEY, name TEXT, kind TEXT, description TEXT, count INTEGER, created_at REAL, user TEXT);
CREATE TABLE IF NOT EXISTS hashset_entries (hashset_id INTEGER, sha256 TEXT, description TEXT);
CREATE INDEX IF NOT EXISTS ix_hse_sha ON hashset_entries(sha256);
CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY, case_id INTEGER, evidence_id INTEGER, kind TEXT, ts REAL, title TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_art_case ON artifacts(case_id, kind);
CREATE TABLE IF NOT EXISTS exif (
    evidence_id INTEGER PRIMARY KEY, case_id INTEGER, make TEXT, model TEXT, taken REAL, lat REAL, lon REAL,
    software TEXT);
CREATE TABLE IF NOT EXISTS reports_log (
    id INTEGER PRIMARY KEY, case_id INTEGER, ts REAL, user TEXT, sha256 TEXT, path TEXT, size INTEGER);
"""

# columns added after the first release (kept for databases created earlier)
MIGRATIONS = [
    ("users", "role", "TEXT DEFAULT 'admin'"), ("users", "active", "INTEGER DEFAULT 1"),
    ("cases", "fir_number", "TEXT"), ("cases", "case_type", "TEXT"), ("cases", "court", "TEXT"),
    ("cases", "complainant", "TEXT"), ("cases", "suspect", "TEXT"), ("cases", "offence", "TEXT"),
    ("cases", "incident_date", "TEXT"),
    ("evidence", "device_id", "INTEGER"), ("evidence", "source", "TEXT DEFAULT 'upload'"),
    ("evidence", "carved_offset", "INTEGER"), ("evidence", "image_id", "INTEGER"),
]

_local = threading.local()


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn = c
    return c


@contextmanager
def tx():
    c = conn()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise


def init() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        for table, col, decl in MIGRATIONS:
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def rows(sql: str, params=()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, params).fetchall()]


def row(sql: str, params=()) -> dict | None:
    r = conn().execute(sql, params).fetchone()
    return dict(r) if r else None


def scalar(sql: str, params=()):
    r = conn().execute(sql, params).fetchone()
    return r[0] if r else None


def audit(user: str | None, action: str, detail: str = "", case_id: int | None = None) -> None:
    with tx() as c:
        c.execute("INSERT INTO audit_log(ts,user,case_id,action,detail) VALUES(?,?,?,?,?)",
                  (time.time(), user or "system", case_id, action, detail))


def get_settings() -> dict:
    from .config import DEFAULT_SETTINGS
    s = dict(DEFAULT_SETTINGS)
    for r in rows("SELECT key, value FROM settings"):
        try:
            s[r["key"]] = json.loads(r["value"])
        except json.JSONDecodeError:
            pass
    return s


def save_settings(values: dict) -> dict:
    from .config import DEFAULT_SETTINGS
    with tx() as c:
        for k, v in values.items():
            if k in DEFAULT_SETTINGS:
                c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (k, json.dumps(v)))
    return get_settings()
