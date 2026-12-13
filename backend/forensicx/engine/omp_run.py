"""OpenMP mode: the C++ engine analyses every file using N shared-memory threads.

    python -m forensicx.engine.omp_run job.json

threads=1 gives the sequential C++ baseline.
"""
from __future__ import annotations

import os
import sys
import time

from .common import Progress, load_job, run_omp_engine, write_json_atomic


def main(job_path: str) -> None:
    job = load_job(job_path)
    paths: list[str] = job["files"]
    threads = int(job.get("threads", 1))
    progress = Progress(job.get("progress"), len(paths))
    progress.update(0, [{"id": t, "kind": "thread", "state": "busy", "files": 0, "bytes": 0, "busy_s": 0}
                        for t in range(threads)], force=True)

    workdir = os.path.join(os.path.dirname(job["out"]), "omp_work")
    t0 = time.perf_counter()
    res = run_omp_engine(job["omp_exe"], paths, job.get("keywords", []), threads, workdir)
    wall = time.perf_counter() - t0

    files = res["files"]
    for rec in files:
        rec["worker"] = rec.get("thread", 0)
    workers = [{"id": t["thread"], "kind": "thread", "state": "done", "files": t["files"],
                "bytes": t["bytes"], "busy_s": t["busy_ms"] / 1000.0} for t in res["thread_stats"]]
    progress.update(len(files), workers, force=True, phase="done")

    # processing time = C++ parallel region + duplicate grouping + DOCX/PDF pass
    processing = (res["total_ms"] + res["doc_ms"]) / 1000.0
    write_json_atomic(job["out"], {
        "mode": "openmp", "processing_s": processing, "files": files, "workers": workers,
        "units": threads,
        "detail": {
            "engine": "C++ / OpenMP / Windows CNG SHA-256",
            "threads": threads,
            "parallel_region_s": res["parallel_ms"] / 1000.0,
            "duplicate_grouping_s": (res["total_ms"] - res["parallel_ms"]) / 1000.0,
            "document_text_pass_s": res["doc_ms"] / 1000.0,
            "launch_overhead_s": max(0.0, wall - processing),
            "cpp_duplicate_groups": len(res["duplicates"]),
        },
    })


if __name__ == "__main__":
    main(sys.argv[1])
