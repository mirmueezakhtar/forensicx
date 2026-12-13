"""MPI distributed file carving.

    mpiexec -n P python -m forensicx.engine.mpi_carve job.json

Rank 0 (master) splits the disk image into P-1 equal byte ranges and sends one
to each worker. Every worker runs the C++ carving engine on its own range (with
T OpenMP threads in hybrid mode). The master gathers the hits and removes any
that lie inside a larger carved file, so the result matches a single-process
scan exactly.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from mpi4py import MPI

from .common import load_job, write_json_atomic


def merge(hits: list[dict]) -> list[dict]:
    hits = sorted(hits, key=lambda h: (h["offset"], -h["length"]))
    keep, reach = [], 0
    for h in hits:
        if keep and h["offset"] + h["length"] <= reach:
            continue
        keep.append(h)
        reach = max(reach, h["offset"] + h["length"])
    return keep


def carve_range(job: dict, start: int, length: int, threads: int, workdir: str) -> dict:
    os.makedirs(workdir, exist_ok=True)
    out = os.path.join(workdir, f"carve_{start}.json")
    cmd = [job["carve_exe"], "--image", job["image"], "--out", out, "--threads", str(threads),
           "--start", str(start), "--length", str(length)]
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0:
        raise RuntimeError(f"forensic_carve failed: {p.stderr.strip()}")
    with open(out, encoding="utf-8") as f:
        return json.load(f)


def main(job_path: str) -> None:
    comm = MPI.COMM_WORLD
    rank, size = comm.Get_rank(), comm.Get_size()
    job = load_job(job_path)
    threads = int(job.get("threads") or 1)
    workdir = os.path.join(os.path.dirname(job["out"]), f"rank{rank}")
    if size < 2:
        raise SystemExit("MPI carving needs at least 2 processes")

    if rank == 0:
        n = os.path.getsize(job["image"])
        workers = size - 1
        span = (n + workers - 1) // workers
        ranges = [(w * span, max(0, min(n, (w + 1) * span) - w * span)) for w in range(workers)]
        comm.Barrier()
        t0 = MPI.Wtime()
        for w, (s, ln) in enumerate(ranges, 1):
            comm.send({"start": s, "length": ln}, dest=w, tag=1)
        results = [comm.recv(source=w, tag=2) for w in range(1, size)]
        hits = merge([h for r in results for h in r["files"]])
        elapsed = MPI.Wtime() - t0
        write_json_atomic(job["out"], {
            "mode": "hybrid" if threads > 1 else "mpi", "scan_s": elapsed, "files": hits,
            "units": workers * threads,
            "workers": [{"id": w, "kind": "process", "state": "done", "start": ranges[w - 1][0], "bytes": ranges[w - 1][1],
                         "hits": len(results[w - 1]["files"]), "busy_s": results[w - 1]["busy_s"], "pid": results[w - 1]["pid"]}
                        for w in range(1, size)],
            "detail": {"mpi_processes": size, "mpi_workers": workers, "threads_per_worker": threads,
                       "range_bytes": span, "mpi_library": MPI.Get_library_version().splitlines()[0].strip()},
        })
    else:
        comm.Barrier()
        task = comm.recv(source=0, tag=1)
        t0 = time.perf_counter()
        res = carve_range(job, task["start"], task["length"], threads, workdir) if task["length"] else {"files": []}
        comm.send({"files": res["files"], "busy_s": time.perf_counter() - t0, "pid": os.getpid()}, dest=0, tag=2)


if __name__ == "__main__":
    main(sys.argv[1])
