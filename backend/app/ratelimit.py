"""Fixed-window rate limits shared by every API process (Redis), with an in-process fallback for tests and dev."""
import time
from collections import defaultdict
from fastapi import HTTPException
from .config import get_settings

_mem: dict[str, list[float]] = defaultdict(list)
_redis = None


def _client():
    global _redis
    if _redis is None:
        s = get_settings()
        if s.inline_jobs or not s.redis_url:
            _redis = False
        else:
            try:
                from redis import Redis
                _redis = Redis.from_url(s.redis_url, socket_timeout=1)
                _redis.ping()
            except Exception:
                _redis = False
    return _redis


def throttle(key: str, limit: int = 10, window: int = 900) -> None:
    r = _client()
    if r:
        k = f"rl:{key}:{int(time.time()) // window}"
        n = r.incr(k)
        if n == 1:
            r.expire(k, window)
        if n > limit:
            raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
        return
    t = time.time()
    _mem[key] = [x for x in _mem[key] if t - x < window]
    if len(_mem[key]) >= limit:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    _mem[key].append(t)
