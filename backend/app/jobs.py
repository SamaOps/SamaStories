"""Job queue. Redis + RQ for a shared server; a background thread in personal mode; inline in tests."""
import threading
from concurrent.futures import ThreadPoolExecutor
from .config import get_settings
from .models import Job

_q = None
_pool: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def queue():
    global _q
    if _q is None:
        from redis import Redis
        from rq import Queue
        _q = Queue("media", connection=Redis.from_url(get_settings().redis_url))
    return _q


def _thread_pool() -> ThreadPoolExecutor:
    """One worker: the GPU makes one thing at a time anyway, and SQLite prefers a single writer."""
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="media")
    return _pool


def enqueue(job: Job) -> None:
    from .tasks import run_job
    s = get_settings()
    if s.inline_jobs:
        run_job(job.id)
        return
    if s.job_runner == "thread":
        _thread_pool().submit(run_job, job.id)
        return
    queue().enqueue("app.tasks.run_job", job.id, job_id=f"job-{job.id}",
                    job_timeout=3600 if job.kind in ("film", "impact") else 900, result_ttl=3600, failure_ttl=86400)
