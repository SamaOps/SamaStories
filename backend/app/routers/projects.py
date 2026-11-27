from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import storage
from ..checks import content_sig, approval_blockers
from ..config import get_settings
from ..db import get_db
from ..models import Project, Slide, Job, User, now, audit
from ..security import current_user, project_for
from ..serialize import project_json

router = APIRouter(prefix="/api/projects", tags=["projects"])

Mode = Literal["original", "painted", "illustration", "animated"]
Tone = Literal["", "nostalgic", "joyful", "reflective", "adventurous", "intimate", "philosophical", "tender", "hopeful", "playful", "bittersweet"]


class SlideIn(BaseModel):
    id: str = Field(min_length=3, max_length=40)
    text: str = Field("", max_length=600)
    source: str = Field("", max_length=1200)
    visual: str = Field("", max_length=1200)
    why: str = Field("", max_length=600)
    colour: bool = False
    photoId: str | None = None
    mode: Mode = "illustration"
    svg: str = Field("", max_length=60000)
    checks: dict | None = None


class FilmIn(BaseModel):
    seconds: int = Field(30, ge=15, le=60)
    sound: bool = False
    soundKind: Literal["room", "wind", "rain"] = "room"
    showText: bool = True
    titleCard: bool = True
    look: Literal["postcards", "oil"] = "postcards"     # oil: every scene repainted as a moving oil painting for the film
    musicAssetId: str | None = None                     # your own music track (uploaded separately)
    musicName: str = Field("", max_length=200)
    musicVolume: float = Field(0.8, ge=0.05, le=1.0)


class ProjectIn(BaseModel):
    version: int | None = None
    title: str = Field("", max_length=300)
    date: str = Field("", max_length=100)
    location: str = Field("", max_length=200)
    context: str = Field("", max_length=4000)
    audience: Literal["donors", "beneficiaries", "partners", "public"] = "donors"
    sensitivity: str = Field("", max_length=4000)
    letter: str = Field("", max_length=60000)
    isExample: bool = False
    interp: dict | None = None
    interpConfirmed: bool = False
    interpretations: list | None = None
    pencil: bool = False
    answers: str = Field("", max_length=4000)
    style: str = "pencil"
    tone: Tone = ""
    people: str = Field("", max_length=2000)
    layout: Literal["overlay", "window"] = "overlay"
    showQuote: bool = False
    continuity: bool = True
    allowPhotoToClaude: bool = False
    film: FilmIn = FilmIn()
    stamp: bool = True
    requireWriterReview: bool = True
    writerReviewWaiver: str = Field("", max_length=1000)
    slides: list[SlideIn] = Field(default_factory=list, max_length=8)


def apply(p: Project, body: ProjectIn, db: Session) -> None:
    for attr, key in [("title", "title"), ("date", "date"), ("location", "location"), ("context", "context"), ("audience", "audience"),
                      ("sensitivity", "sensitivity"), ("letter", "letter"), ("is_example", "isExample"), ("interp", "interp"),
                      ("interp_confirmed", "interpConfirmed"), ("interpretations", "interpretations"), ("pencil", "pencil"), ("answers", "answers"), ("style", "style"), ("continuity", "continuity"),
                      ("allow_photo_to_claude", "allowPhotoToClaude"), ("stamp", "stamp"), ("tone", "tone"), ("people", "people"), ("layout", "layout"), ("show_quote", "showQuote"),
                      ("require_writer_review", "requireWriterReview"), ("writer_review_waiver", "writerReviewWaiver")]:
        setattr(p, attr, getattr(body, key))
    film = body.film.model_dump()
    if film["musicAssetId"]:                                   # only a music file that belongs to this story
        from ..models import Asset
        a = db.get(Asset, film["musicAssetId"])
        if not a or a.project_id != p.id or a.kind != "music":
            film["musicAssetId"] = None
    p.film = film
    photo_ids = {ph.id for ph in p.photos}
    existing = {s.id: s for s in p.slides}
    keep = []
    for pos, si in enumerate(body.slides):
        s = existing.get(si.id) or Slide(id=si.id, project_id=p.id)
        s.position, s.text, s.source, s.visual, s.why, s.colour, s.mode, s.svg, s.checks = \
            pos, si.text, si.source, si.visual, si.why, si.colour, si.mode, si.svg, si.checks
        if s.photo_id != si.photoId:
            s.photo_id = si.photoId if si.photoId in photo_ids else None
            s.image_asset_id, s.image_check = (None, None) if s.mode == "painted" else (s.image_asset_id, s.image_check)
        keep.append(s)
    p.slides = keep            # server-owned fields (image_asset_id, image_check) survive because rows are reused


@router.get("")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ps = db.scalars(select(Project).where(Project.org_id == user.org_id).order_by(Project.updated_at.desc())).all()
    return [project_json(p, full=False) for p in ps]


@router.post("")
def create_project(body: ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = Project(org_id=user.org_id, owner_id=user.id)
    db.add(p)
    db.flush()
    apply(p, body, db)
    audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.create")
    db.commit()
    return project_json(p)


@router.get("/{pid}")
def get_project(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.open")
    db.commit()
    return project_json(p)


@router.put("/{pid}")
def save_project(pid: str, body: ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if body.version is not None and body.version != p.version:
        raise HTTPException(409, "This story was changed somewhere else. Reload to see the latest version.")
    was_required = p.require_writer_review
    apply(p, body, db)
    if was_required != p.require_writer_review:
        audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id,
              action="writer_review.waived" if not p.require_writer_review else "writer_review.required", reason=p.writer_review_waiver)
    p.version += 1
    if p.status == "approved" and p.approved_sig != content_sig(p):
        p.status = "draft"
        audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.unapproved_by_edit")
    db.commit()
    return project_json(p)


@router.delete("/{pid}")
def delete_project(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    storage.delete_prefix(f"{p.org_id}/{p.id}/")
    for j in db.scalars(select(Job).where(Job.project_id == p.id)):
        if j.status in ("queued", "running", "checking"):
            j.status = "cancelled"
    audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.delete", title=p.title)
    db.delete(p)
    db.commit()
    return {"ok": True}


class ApproveIn(BaseModel):
    read: bool
    consent: bool
    private: bool
    claims: bool


@router.post("/{pid}/approve")
def approve(pid: str, body: ApproveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if not all([body.read, body.consent, body.private, body.claims]):
        raise HTTPException(400, "Confirm every item on the checklist to approve.")
    blockers = approval_blockers(p, db)
    if blockers:
        raise HTTPException(400, {"message": "Fix these first.", "blockers": blockers})
    p.status, p.approved_sig, p.approved_at, p.approved_by = "approved", content_sig(p), now(), user.id
    expiry = now() + timedelta(days=get_settings().photo_retention_days_after_approval)
    for ph in p.photos:
        ph.expires_at = ph.expires_at or expiry
    p.version += 1
    audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.approve", sig=p.approved_sig, checklist=body.model_dump())
    db.commit()
    return project_json(p)


@router.post("/{pid}/unapprove")
def unapprove(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    p.status, p.approved_sig = "draft", ""
    p.version += 1
    audit(db, org_id=user.org_id, user_id=user.id, project_id=p.id, action="project.unapprove")
    db.commit()
    return project_json(p)
