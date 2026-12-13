"""Shared helpers for the engine entry points: job files, progress files, OpenMP calls."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time

from .analyzer import prepare_keywords, search_document


def load_job(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json_atomic(path: str, data) -> None:
    """Write to a temp file and swap it in, so a reader never sees half a file."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    for _ in range(20):  # Windows: the reader may briefly hold the target open
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    try:
        os.remove(tmp)
    except OSError:
        pass


class Progress:
    """Throttled progress writer that the backend reads for live monitoring."""

    def __init__(self, path: str | None, total: int, interval: float = 0.2):
        self.path = path
        self.total = total
        self.interval = interval
        self._last = 0.0

    def update(self, done: int, workers: list[dict], force: bool = False, phase: str = "running") -> None:
        if not self.path:
            return
        now = time.time()
        if not force and now - self._last < self.interval:
            return
        self._last = now
        write_json_atomic(self.path, {"total": self.total, "done": done, "phase": phase,
                                      "workers": workers, "updated": now})


def run_omp_engine(exe: str, paths: list[str], keywords: list[str], threads: int, workdir: str) -> dict:
    """Run the C++ OpenMP engine on a list of files and return its parsed JSON.

    DOCX and PDF evidence must have its text extracted before searching. The
    C++ engine does not do this, so Python does it afterwards and the time is
    reported separately as doc_ms.
    """
    os.makedirs(workdir, exist_ok=True)
    list_path = os.path.join(workdir, "files.txt")
    kw_path = os.path.join(workdir, "keywords.txt")
    out_path = os.path.join(workdir, "omp_result.json")
    with open(list_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(paths))
    cmd = [exe, "--list", list_path, "--out", out_path, "--threads", str(threads)]
    kws = [k.strip() for k in keywords if k.strip()]
    if kws:
        with open(kw_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(kws))
        cmd += ["--keywords", kw_path]
    else:
        cmd += ["--no-keywords"]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0:
        raise RuntimeError(f"forensic_omp failed ({proc.returncode}): {proc.stderr.strip()}")
    with open(out_path, "r", encoding="utf-8", errors="replace") as f:
        result = json.load(f)

    # second pass: text extraction for DOCX and PDF documents
    t0 = time.perf_counter()
    kw_lower = prepare_keywords(kws)
    for rec in result["files"]:
        if rec.get("error") is None and rec.get("text_status") == "not_text":
            search_document(rec, os.path.splitext(rec["path"])[1], kw_lower)
    result["doc_ms"] = (time.perf_counter() - t0) * 1000.0
    return result
