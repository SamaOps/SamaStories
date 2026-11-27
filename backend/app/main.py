import logging
import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from . import storage
from .ai.client import AIError
from .config import get_settings
from .gpu import GPUError
from .routers import auth, projects, photos, ai, media, reviews

from contextlib import asynccontextmanager


def migrate() -> None:
    """Bring the database to the latest schema (Alembic or SQLite metadata). Safe to run on every start."""
    s = get_settings()
    if s.database_url.startswith("sqlite"):
        from .db import engine, Base
        from . import models  # noqa: F401
        Base.metadata.create_all(engine)
        return
    from alembic import command
    from alembic.config import Config
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    cfg.set_main_option("sqlalchemy.url", s.database_url)
    command.upgrade(cfg, "head")

logging.basicConfig(level=logging.INFO)


def _fail_orphaned_jobs() -> None:
    """Background-thread jobs don't survive a restart; mark the ones that were in flight so the user can retry."""
    from .db import SessionLocal
    from .models import Job, now
    db = SessionLocal()
    try:
        for j in db.query(Job).filter(Job.status.in_(("queued", "running", "checking"))):
            j.status, j.finished_at, j.error = "failed", now(), "The app was restarted while this was being made. Try again."
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().auto_migrate:
        try:
            migrate()
        except Exception as e:
            logging.warning("Database migration deferred or failed: %s", e)
    if get_settings().job_runner == "thread":
        try:
            _fail_orphaned_jobs()
        except Exception as e:
            logging.warning("Could not fail orphaned jobs: %s", e)
    try:
        storage.ensure_bucket()
    except Exception as e:  # storage may start after the API in docker-compose; requests retry later
        logging.warning("storage not ready: %s", e)
    yield


app = FastAPI(title="Sama Letters to Stories", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)

for r in (auth.router, projects.router, photos.router, ai.router, media.router, reviews.router):
    app.include_router(r)

AI_STATUS = {"rate_limited": 429, "unavailable": 503, "provider_trains": 403, "refused": 422, "invalid_json": 502, "truncated": 502, "timeout": 504}


@app.exception_handler(AIError)
async def ai_error(_: Request, e: AIError):
    return JSONResponse({"detail": e.message, "code": e.code}, status_code=AI_STATUS.get(e.code, 502))


@app.exception_handler(GPUError)
async def gpu_error(_: Request, e: GPUError):
    return JSONResponse({"detail": "The picture service isn't available right now.", "code": "gpu"}, status_code=503)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; connect-src 'self'; frame-ancestors 'none'")
    return resp


@app.get("/api/health")
def health():
    from .ai import llm, client
    return {"ok": True, "gpu": get_settings().gpu_backend, "llm": llm.describe(), "personal": get_settings().personal_mode,
            "aiStandIn": client.__dict__.get("_claude") is not None}


web = get_settings().web_dir
if os.path.isdir(web):
    app.mount("/static", StaticFiles(directory=web), name="static")

    @app.get("/")
    def index():
        return FileResponse(os.path.join(web, "index.html"))

    @app.get("/review/{token}")
    def review_page(token: str):
        return FileResponse(os.path.join(web, "review.html"), headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
else:
    @app.get("/")
    def index_fallback():
        return {"status": "ok", "app": "Sama Letters to Stories"}
