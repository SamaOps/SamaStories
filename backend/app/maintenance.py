"""Periodic housekeeping: delete expired photos, fail stuck jobs. `python -m app.maintenance` runs it forever."""
import logging
import time
from datetime import timedelta
from sqlalchemy import select
from . import storage
from .db import SessionLocal
from .models import Photo, Asset, Job, Project, now, audit

log = logging.getLogger("sama.maintenance")


def purge_expired_photos(db) -> int:
    n = 0
    for ph in db.scalars(select(Photo).where(Photo.expires_at.is_not(None), Photo.expires_at < now(), Photo.asset_id.is_not(None))):
        for aid in (ph.asset_id, ph.video_asset_id):
            a = db.get(Asset, aid) if aid else None
            if a:
                storage.delete(a.key)
                db.delete(a)
        ph.asset_id, ph.video_asset_id = None, None
        p = db.get(Project, ph.project_id)
        audit(db, org_id=p.org_id, user_id=None, project_id=p.id, action="photo.expired", photo=ph.id)
        n += 1
    db.commit()
    return n


def fail_stuck_jobs(db) -> int:
    cutoff = now() - timedelta(hours=2)
    n = 0
    for j in db.scalars(select(Job).where(Job.status.in_(("queued", "running", "checking")), Job.created_at < cutoff)):
        j.status, j.error, j.finished_at = "failed", "This took too long and was stopped. Try again.", now()
        n += 1
    db.commit()
    return n


def run_once() -> None:
    db = SessionLocal()
    try:
        log.info("purged %d photos, failed %d stuck jobs", purge_expired_photos(db), fail_stuck_jobs(db))
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            run_once()
        except Exception as e:
            log.exception("maintenance failed: %s", e)
        time.sleep(900)
