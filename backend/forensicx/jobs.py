"""Background job queue.

Jobs that run analysis, benchmarks or integrity checks go to ONE worker thread,
one at a time, so they never compete for CPU cores and timings stay honest.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fx-job")
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def submit(kind: str, fn, *, case_id: int | None, user: str, title: str, **kwargs) -> dict:
    job = {"id": uuid.uuid4().hex[:12], "kind": kind, "case_id": case_id, "user": user, "title": title,
           "status": "queued", "stage": "Queued", "done": 0, "total": 0, "live": None, "mode": kwargs.get("mode"),
           "result": None, "error": None, "created": time.time(), "started": None, "finished": None}
    with _lock:
        _jobs[job["id"]] = job

    def run():
        job["status"], job["started"] = "running", time.time()
        try:
            job["result"] = fn(job, case_id=case_id, user=user, **kwargs)
            job["status"] = "done"
            job["stage"] = "Completed"
        except Exception as e:  # report every failure to the UI
            job["status"] = "failed"
            job["error"] = str(e) or type(e).__name__
            job["stage"] = "Failed"
            job["trace"] = traceback.format_exc()[-4000:]
        finally:
            job["finished"] = time.time()

    _executor.submit(run)
    return public(job)


def public(job: dict) -> dict:
    return {k: v for k, v in job.items() if k != "trace"}


def get(job_id: str) -> dict | None:
    j = _jobs.get(job_id)
    return public(j) if j else None


def active() -> dict | None:
    running = [j for j in _jobs.values() if j["status"] == "running"]
    return public(running[0]) if running else None


def recent(limit: int = 20) -> list[dict]:
    js = sorted(_jobs.values(), key=lambda j: j["created"], reverse=True)[:limit]
    return [public(j) for j in js]


def busy() -> bool:
    return any(j["status"] in ("queued", "running") for j in _jobs.values())
