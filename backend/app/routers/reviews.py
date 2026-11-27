"""Writer approval. Staff create a private link; the letter's writer (or the partner) opens it without an account,
sees the postcards exactly as they'll be shared, and approves them or asks for changes."""
import hashlib
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import storage
from ..checks import writer_sig, slide_flags
from ..db import get_db
from ..models import WriterReview, Project, Asset, Photo, User, now, audit
from ..ratelimit import throttle
from ..security import current_user, project_for
from ..serialize import project_json

router = APIRouter(tags=["writer review"])
LINK_DAYS = 14


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class CreateIn(BaseModel):
    writerName: str = Field("", max_length=200)
    language: str | None = Field(None, pattern="^(en|hi|mr)$")


def guess_language(p: Project) -> str:
    """Default the page to the letter's language when Claude identified it as Hindi or Marathi."""
    lang = ((p.interp or {}).get("language") or "").lower()
    if "marathi" in lang or "मराठी" in lang:
        return "mr"
    if "hindi" in lang or "हिन्दी" in lang or "हिंदी" in lang:
        return "hi"
    letter = p.letter or ""
    if sum("\u0900" <= ch <= "\u097f" for ch in letter) > len(letter) * 0.3:
        return "hi"
    return "en"


@router.post("/api/projects/{pid}/reviews")
def create_link(pid: str, body: CreateIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if not p.slides:
        raise HTTPException(400, "Write the postcards before asking the writer to review them.")
    if any(f.startswith(("This postcard has no words", "Mentions", "Contains")) for s in p.slides for f in slide_flags(p, s)):
        raise HTTPException(400, "Fix the flagged postcards before sending them to the writer.")
    for old in db.scalars(select(WriterReview).where(WriterReview.project_id == p.id, WriterReview.status == "pending")):
        old.status = "revoked"
    token = secrets.token_urlsafe(32)
    r = WriterReview(project_id=p.id, token_hash=_hash(token), sig=writer_sig(p), writer_name=body.writerName,
                     language=body.language or guess_language(p),
                     created_by=user.id, expires_at=now() + timedelta(days=LINK_DAYS))
    db.add(r)
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="writer_review.link", writer=body.writerName)
    db.commit()
    base = str(request.base_url).rstrip("/")
    return {"url": f"{base}/review/{token}", "language": r.language, "expiresAt": r.expires_at.isoformat(), "project": project_json(p)}


@router.post("/api/projects/{pid}/reviews/revoke")
def revoke(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    for r in db.scalars(select(WriterReview).where(WriterReview.project_id == p.id, WriterReview.status == "pending")):
        r.status = "revoked"
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="writer_review.revoke")
    db.commit()
    return project_json(p)


def _open(db: Session, token: str, request: Request) -> tuple[WriterReview, Project]:
    throttle("review:" + (request.client.host if request.client else "?"), limit=120, window=900)
    r = db.scalar(select(WriterReview).where(WriterReview.token_hash == _hash(token)))
    if not r or r.status == "revoked":
        raise HTTPException(404, "This link isn't valid. Ask Sama for a new one.")
    if r.expires_at.replace(tzinfo=None) < now().replace(tzinfo=None):
        raise HTTPException(410, "This link has expired. Ask Sama for a new one.")
    return r, db.get(Project, r.project_id)


def _visible_asset_ids(db: Session, p: Project) -> dict[str, str]:
    """Only the pictures on the postcards are reachable through a review link: never other photos or files."""
    ids = {}
    for s in p.slides:
        if s.mode == "original" and s.photo_id:
            ph = db.get(Photo, s.photo_id)
            if ph and ph.asset_id:
                ids[s.id] = ph.asset_id
        elif s.image_asset_id:
            ids[s.id] = s.image_asset_id
    return ids


@router.get("/api/review/{token}")
def view(token: str, request: Request, db: Session = Depends(get_db)):
    r, p = _open(db, token, request)
    assets = _visible_asset_ids(db, p)
    current = r.sig == writer_sig(p)
    return {"title": p.title, "writerName": r.writer_name, "language": r.language, "status": r.status, "current": current, "note": r.note,
            "expiresAt": r.expires_at.isoformat(),
            "postcards": [{"n": i + 1, "text": s.text, "source": s.source, "visual": s.visual,
                           "image": f"/api/review/{token}/image/{s.id}" if s.id in assets else None} for i, s in enumerate(p.slides)]}


@router.get("/api/review/{token}/image/{sid}")
def image(token: str, sid: str, request: Request, db: Session = Depends(get_db)):
    r, p = _open(db, token, request)
    aid = _visible_asset_ids(db, p).get(sid)
    a = db.get(Asset, aid) if aid else None
    if not a:
        raise HTTPException(404, "Picture not found.")
    return Response(storage.get(a.key), media_type=a.content_type, headers={"Cache-Control": "private, no-store"})


class DecideIn(BaseModel):
    decision: str = Field(pattern="^(approve|changes)$")
    name: str = Field(min_length=1, max_length=200)
    note: str = Field("", max_length=4000)


@router.post("/api/review/{token}")
def decide(token: str, body: DecideIn, request: Request, db: Session = Depends(get_db)):
    r, p = _open(db, token, request)
    if r.status != "pending":
        raise HTTPException(409, "You've already answered. Thank you.")
    if r.sig != writer_sig(p):
        raise HTTPException(409, "The postcards changed after this link was sent. Ask Sama for a new link.")
    if body.decision == "changes" and not body.note.strip():
        raise HTTPException(400, "Tell us what you'd like changed.")
    r.status = "approved" if body.decision == "approve" else "changes"
    r.writer_name, r.note, r.decided_at = body.name, body.note, now()
    audit(db, org_id=p.org_id, user_id=None, project_id=p.id, action=f"writer_review.{r.status}", writer=body.name)
    db.commit()
    return {"status": r.status}
