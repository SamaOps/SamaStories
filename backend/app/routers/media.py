from typing import Literal
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import storage
from ..checks import content_sig, photo_ok_for
from ..config import get_settings
from ..db import get_db
from ..jobs import enqueue
from ..models import Job, Asset, Photo, Project, User, audit
from ..security import current_user, project_for
from ..serialize import project_json

router = APIRouter(prefix="/api", tags=["media"])
ACTIVE = ("queued", "running", "checking")


def job_json(j: Job) -> dict:
    return {"id": j.id, "kind": j.kind, "slideId": j.slide_id, "status": j.status, "progress": j.progress, "message": j.message,
            "error": j.error, "resultAssetId": j.result_asset_id, "createdAt": j.created_at.isoformat()}


@router.post("/projects/{pid}/slides/{sid}/picture")
def make_picture(pid: str, sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    s = next((x for x in p.slides if x.id == sid), None)
    if not s:
        raise HTTPException(404, "Postcard not found. Save the story and try again.")
    if not s.visual.strip():
        raise HTTPException(400, "Describe the picture for this postcard first.")
    if s.mode == "painted":
        ok, why = photo_ok_for("painted", db.get(Photo, s.photo_id) if s.photo_id else None)
        if not ok:
            raise HTTPException(400, why)
    if s.mode == "original":
        raise HTTPException(400, "Original photographs are used as they are.")
    existing = db.scalar(select(Job).where(Job.slide_id == sid, Job.status.in_(ACTIVE)))
    if existing:
        return job_json(existing)
    if db.query(Job).filter(Job.project_id == pid, Job.status.in_(ACTIVE)).count() >= 8:
        raise HTTPException(429, "Several pictures are already being made for this story. Wait for them to finish.")
    j = Job(project_id=p.id, slide_id=sid, kind="picture", created_by=user.id)
    db.add(j)
    db.commit()
    enqueue(j)
    db.refresh(j)
    return job_json(j)


@router.post("/projects/{pid}/film")
def make_film(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if p.status != "approved" or p.approved_sig != content_sig(p):
        raise HTTPException(400, "Approve this version before making the film.")
    existing = db.scalar(select(Job).where(Job.project_id == pid, Job.kind == "film", Job.status.in_(ACTIVE)))
    if existing:
        return job_json(existing)
    j = Job(project_id=p.id, kind="film", created_by=user.id, params={"sig": p.approved_sig})
    db.add(j)
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="film.requested")
    db.commit()
    enqueue(j)
    db.refresh(j)
    return job_json(j)


AUDIO = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "wav": "audio/wav", "ogg": "audio/ogg", "flac": "audio/flac"}


@router.post("/projects/{pid}/music")
async def upload_music(pid: str, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Your own music for the film. Use a track you have the right to use (your own, or one licensed for it)."""
    from ..tasks import save_asset
    p = project_for(db, user, pid)
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in AUDIO:
        raise HTTPException(400, "Use an MP3, M4A, AAC, WAV, OGG or FLAC file.")
    data = await file.read(get_settings().max_music_bytes + 1)
    if len(data) > get_settings().max_music_bytes:
        raise HTTPException(413, "That file is too large (25 MB at most).")
    old = (p.film or {}).get("musicAssetId")
    a = save_asset(db, p, "music", data, AUDIO[ext], ext, name=(file.filename or "")[:200])
    _drop_music(db, old)
    p.film = {**(p.film or {}), "musicAssetId": a.id, "musicName": (file.filename or "")[:200]}
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="music.upload", asset=a.id)
    db.commit()
    return project_json(p)


@router.delete("/projects/{pid}/music")
def delete_music(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    _drop_music(db, (p.film or {}).get("musicAssetId"))
    p.film = {**(p.film or {}), "musicAssetId": None, "musicName": ""}
    p.version += 1
    db.commit()
    return project_json(p)


def _drop_music(db: Session, aid: str | None) -> None:
    a = db.get(Asset, aid) if aid else None
    if a and a.kind == "music":
        storage.delete(a.key)
        db.delete(a)


class ImpactIn(BaseModel):
    projectIds: list[str] = Field(min_length=1, max_length=20)
    title: str = Field("", max_length=200)
    subtitle: str = Field("", max_length=200)
    seconds: int = Field(60, ge=20, le=90)
    perStory: int = Field(3, ge=1, le=8)
    layout: Literal["overlay", "window"] = "overlay"
    look: Literal["postcards", "oil"] = "postcards"
    showText: bool = True
    music: bool = True


@router.post("/impact")
def make_impact(body: ImpactIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One film from several approved letters: the illustrated film of your impact."""
    for pid in body.projectIds:
        p = project_for(db, user, pid)
        if p.status != "approved" or p.approved_sig != content_sig(p):
            raise HTTPException(400, f"“{p.title or 'Untitled story'}” isn't approved in its current version.")
    existing = db.scalar(select(Job).where(Job.project_id == user.org_id, Job.kind == "impact", Job.status.in_(ACTIVE)))
    if existing:
        return job_json(existing)
    j = Job(project_id=user.org_id, kind="impact", created_by=user.id, params=body.model_dump())
    db.add(j)
    audit(db, org_id=user.org_id, user_id=user.id, project_id=None, action="impact.requested", stories=body.projectIds)
    db.commit()
    enqueue(j)
    db.refresh(j)
    return job_json(j)


@router.get("/impact/jobs")
def impact_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    js = db.scalars(select(Job).where(Job.project_id == user.org_id, Job.kind == "impact").order_by(Job.created_at.desc()).limit(10)).all()
    return [job_json(j) for j in js]


@router.get("/projects/{pid}/jobs")
def list_jobs(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project_for(db, user, pid)
    js = db.scalars(select(Job).where(Job.project_id == pid).order_by(Job.created_at.desc()).limit(50)).all()
    return [job_json(j) for j in js]


@router.post("/jobs/{jid}/cancel")
def cancel(jid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found.")
    if j.kind == "impact":
        if j.project_id != user.org_id:
            raise HTTPException(404, "Job not found.")
    else:
        project_for(db, user, j.project_id)
    if j.status in ACTIVE:
        j.status, j.message = "cancelled", "Stopping…"
        db.commit()
    return job_json(j)


@router.get("/assets/{aid}")
def get_asset(aid: str, download: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(Asset, aid)
    if not a or (a.kind == "impact" and a.org_id != user.org_id):
        raise HTTPException(404, "File not found.")
    p = project_for(db, user, a.project_id) if a.kind != "impact" else Project(title=(a.meta or {}).get("title") or "impact-film", org_id=a.org_id, id=a.org_id)
    data = storage.get(a.key)
    headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    if download:
        ext = a.key.rsplit(".", 1)[-1]
        name = "".join(ch for ch in (p.title or "story").lower().replace(" ", "-") if ch.isalnum() or ch == "-")[:40] or "story"
        headers["Content-Disposition"] = f'attachment; filename="{name}-{a.kind}.{ext}"'
        audit(db, org_id=p.org_id, user_id=user.id, project_id=a.project_id if a.kind != "impact" else None,
              action="asset.download", asset=a.id, kind=a.kind)
        db.commit()
    return Response(content=data, media_type=a.content_type, headers=headers)
