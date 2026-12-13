"""Sequential baseline: one Python process analyses every file in turn.

    python -m forensicx.engine.seq_run job.json
"""
from __future__ import annotations

import os
import sys
import time

from .analyzer import analyze_file, prepare_keywords
from .common import Progress, load_job, write_json_atomic


def main(job_path: str) -> None:
    job = load_job(job_path)
    paths: list[str] = job["files"]
    kw = prepare_keywords(job.get("keywords", []))
    progress = Progress(job.get("progress"), len(paths))

    worker = {"id": 0, "kind": "process", "pid": os.getpid(), "state": "busy",
              "files": 0, "bytes": 0, "busy_s": 0.0, "current": ""}
    results = []
    t0 = time.perf_counter()
    for p in paths:
        worker["current"] = os.path.basename(p)
        rec = analyze_file(p, kw)
        rec["worker"] = 0
        results.append(rec)
        worker["files"] += 1
        worker["bytes"] += rec["size"]
        worker["busy_s"] = time.perf_counter() - t0
        progress.update(len(results), [worker])
    elapsed = time.perf_counter() - t0
    worker["state"] = "done"
    worker["current"] = ""
    progress.update(len(results), [worker], force=True, phase="done")

    write_json_atomic(job["out"], {
        "mode": "sequential", "processing_s": elapsed, "files": results,
        "workers": [worker], "units": 1,
        "detail": {"engine": "Python hashlib, single process"},
    })


if __name__ == "__main__":
    main(sys.argv[1])
