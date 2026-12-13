"""MPI master-worker engine (mpi4py).

    mpiexec -n P python -m forensicx.engine.mpi_run job.json

Rank 0 is the MASTER. It loads the list of evidence files, splits it into
chunks and hands them out on demand: dynamic scheduling, so a worker that
finishes early asks for more. It gathers every result and writes the combined
output.

Ranks 1..P-1 are WORKERS. Each one asks for a chunk, analyses it on its own
and sends the results back.

  * plain MPI : a worker analyses its chunk in Python (hashlib)
  * hybrid    : a worker passes its chunk to the C++ OpenMP engine with T
                threads, giving MPI between processes and OpenMP within each
"""
from __future__ import annotations

import math
import os
import sys
import time

from mpi4py import MPI

from .analyzer import analyze_file, prepare_keywords
from .common import Progress, load_job, run_omp_engine, write_json_atomic

TAG_READY, TAG_TASK, TAG_RESULT, TAG_STOP = 1, 2, 3, 4


def master(comm: MPI.Comm, job: dict) -> None:
    size = comm.Get_size()
    n_workers = size - 1
    paths: list[str] = job["files"]
    n = len(paths)
    hybrid_threads = int(job.get("threads", 0))

    chunk = int(job.get("chunk_size") or 0)
    if chunk <= 0:  # auto: about 4 chunks per worker (2 in hybrid mode, so fewer engine launches)
        per = 2 if hybrid_threads else 4
        chunk = max(1, math.ceil(n / max(1, n_workers * per)))
    chunks = [list(range(i, min(n, i + chunk))) for i in range(0, n, chunk)]
    next_chunk = 0

    workers = {r: {"id": r, "kind": "process", "state": "starting", "files": 0, "bytes": 0,
                   "busy_s": 0.0, "chunks": 0, "current": "", "pid": None,
                   "host": None, "threads": hybrid_threads or 1} for r in range(1, size)}
    progress = Progress(job.get("progress"), n)
    results: list[dict | None] = [None] * n
    done = 0

    comm.Barrier()  # every process is up: start the clock
    t0 = MPI.Wtime()
    active = n_workers
    status = MPI.Status()
    while active > 0:
        msg = comm.recv(source=MPI.ANY_SOURCE, tag=MPI.ANY_TAG, status=status)
        src, tag = status.Get_source(), status.Get_tag()
        w = workers[src]
        if tag == TAG_READY:
            w["pid"], w["host"] = msg["pid"], msg["host"]
        elif tag == TAG_RESULT:
            for idx, rec in zip(msg["indices"], msg["records"]):
                rec["worker"] = src
                results[idx] = rec
                w["bytes"] += rec.get("size", 0)
            w["files"] += len(msg["indices"])
            w["busy_s"] += msg["busy_s"]
            w["chunks"] += 1
            if msg.get("thread_stats"):
                w["thread_stats"] = msg["thread_stats"]
            done += len(msg["indices"])

        if next_chunk < len(chunks):
            idxs = chunks[next_chunk]
            next_chunk += 1
            comm.send({"indices": idxs, "paths": [paths[i] for i in idxs]}, dest=src, tag=TAG_TASK)
            w["state"] = "busy"
            w["current"] = os.path.basename(paths[idxs[0]]) + (f" (+{len(idxs) - 1})" if len(idxs) > 1 else "")
        else:
            comm.send(None, dest=src, tag=TAG_STOP)
            w["state"], w["current"] = "done", ""
            active -= 1
        progress.update(done, list(workers.values()))
    elapsed = MPI.Wtime() - t0
    progress.update(done, list(workers.values()), force=True, phase="done")

    units = n_workers * (hybrid_threads or 1)
    write_json_atomic(job["out"], {
        "mode": "hybrid" if hybrid_threads else "mpi",
        "processing_s": elapsed,
        "files": results,
        "workers": list(workers.values()),
        "units": units,
        "detail": {
            "engine": ("MPI master-worker + C++/OpenMP per worker" if hybrid_threads
                       else "MPI master-worker, Python hashlib per worker"),
            "mpi_processes": size, "mpi_workers": n_workers,
            "threads_per_worker": hybrid_threads or 1,
            "chunk_size": chunk, "chunks": len(chunks),
            "mpi_library": MPI.Get_library_version().splitlines()[0].strip(),
        },
    })


def worker(comm: MPI.Comm, job: dict) -> None:
    rank = comm.Get_rank()
    kw_raw = job.get("keywords", [])
    kw = prepare_keywords(kw_raw)
    hybrid_threads = int(job.get("threads", 0))
    workdir = os.path.join(os.path.dirname(job["out"]), f"rank{rank}")

    comm.Barrier()
    comm.send({"pid": os.getpid(), "host": MPI.Get_processor_name()}, dest=0, tag=TAG_READY)
    status = MPI.Status()
    while True:
        task = comm.recv(source=0, tag=MPI.ANY_TAG, status=status)
        if status.Get_tag() == TAG_STOP:
            break
        t0 = time.perf_counter()
        thread_stats = None
        if hybrid_threads:
            res = run_omp_engine(job["omp_exe"], task["paths"], kw_raw, hybrid_threads, workdir)
            records = res["files"]
            thread_stats = res["thread_stats"]
        else:
            records = [analyze_file(p, kw) for p in task["paths"]]
        busy = time.perf_counter() - t0
        comm.send({"indices": task["indices"], "records": records, "busy_s": busy,
                   "thread_stats": thread_stats}, dest=0, tag=TAG_RESULT)


def main(job_path: str) -> None:
    comm = MPI.COMM_WORLD
    job = load_job(job_path)
    if comm.Get_size() < 2:
        raise SystemExit("MPI mode needs at least 2 processes (1 master + 1 worker)")
    if comm.Get_rank() == 0:
        master(comm, job)
    else:
        worker(comm, job)


if __name__ == "__main__":
    main(sys.argv[1])
