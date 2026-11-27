"""Deterministic checks that never depend on a model. Mirrored in the browser for instant feedback,
enforced here so approval can't skip them."""
import hashlib
import json
import re
from .models import Project, Slide


def norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[“”\"‘’'`]", "'", s)
    s = re.sub(r"[—–]", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def slide_flags(p: Project, s: Slide) -> list[str]:
    f: list[str] = []
    letter = norm(p.letter)
    if not s.text.strip():
        f.append("This postcard has no words yet.")
    if s.source.strip() and norm(s.source) not in letter:
        f.append("The quoted passage isn't found word for word in the letter.")
    if not s.source.strip():
        f.append("No passage from the letter is linked to this card.")
    nums = [n for n in re.findall(r"\d[\d,.]*", s.text) if n not in p.letter]
    if nums:
        f.append(f"Contains {', '.join(nums)}, which isn't in the letter.")
    stop = {"The", "Their", "His", "Her", "Keep", "Leave", "Don", "Any", "Exact", "Name"}
    for item in (p.interp or {}).get("keep_private", []):
        for w in re.findall(r"\b[A-Z][a-z]{2,}", item):
            if w not in stop and w in s.text:
                f.append(f"Mentions “{w}”, which is marked to keep private.")
    if len(s.text) > 160:
        f.append("Too long for two lines on a postcard.")
    return list(dict.fromkeys(f))


def photo_ok_for(mode: str, photo) -> tuple[bool, str]:
    if photo is None or not photo.asset_id:
        return False, "No photo attached."
    if not photo.permission:
        return False, "Permission for this photo isn't recorded."
    if photo.vulnerable and not photo.guardian_consent:
        return False, "This photo shows a child or vulnerable person; record guardian consent first."
    if getattr(photo, "video_asset_id", None) and photo.vulnerable and not photo.identifiable_ok:
        return False, "Videos can't be blurred, so a child or vulnerable person in one needs explicit permission to be shown."
    if photo.vulnerable and not photo.identifiable_ok:
        if mode == "original":
            return False, "Showing this person identifiably needs explicit permission."
        if not photo.blurs:
            return False, "Blur faces first, or record explicit permission."
    return True, ""


def content_sig(p: Project) -> str:
    """Changes whenever anything a reader would see changes; approval is bound to it."""
    body = {"t": p.title, "d": p.date, "l": p.location, "st": p.style, "lay": p.layout, "q": p.show_quote, "stamp": p.stamp, "f": p.film,
            "s": [[s.text, s.mode, s.photo_id, s.colour, s.image_asset_id, s.svg and hashlib.sha1(s.svg.encode()).hexdigest()] for s in p.slides],
            "b": sorted([[ph.id, json.dumps(ph.blurs)] for ph in p.photos])}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def writer_sig(p: Project) -> str:
    """What the writer approves: the words and pictures, not film or postmark settings."""
    body = {"t": p.title, "s": [[s.text, s.mode, s.photo_id, s.image_asset_id] for s in p.slides]}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def writer_review_state(p: Project, db) -> dict:
    from .models import WriterReview
    from sqlalchemy import select
    reviews = db.scalars(select(WriterReview).where(WriterReview.project_id == p.id).order_by(WriterReview.created_at.desc())).all()
    sig = writer_sig(p)
    approved = next((r for r in reviews if r.status == "approved" and r.sig == sig), None)
    latest = reviews[0] if reviews else None
    return {"required": p.require_writer_review, "waiver": p.writer_review_waiver, "approvedCurrent": approved is not None,
            "latest": None if not latest else {"id": latest.id, "status": latest.status, "writerName": latest.writer_name, "note": latest.note,
                                                "current": latest.sig == sig, "createdAt": latest.created_at.isoformat(),
                                                "decidedAt": latest.decided_at.isoformat() if latest.decided_at else None,
                                                "expiresAt": latest.expires_at.isoformat()}}


def approval_blockers(p: Project, db=None) -> list[str]:
    from sqlalchemy.orm import object_session
    db = db or object_session(p)
    b: list[str] = []
    from .config import get_settings
    if db is not None and not get_settings().personal_mode:     # personal mode: you are the writer
        if p.require_writer_review and not writer_review_state(p, db)["approvedCurrent"]:
            b.append("The writer hasn't approved this version yet. Send them a review link, or record why they can't review it.")
        if not p.require_writer_review and not p.writer_review_waiver.strip():
            b.append("Say why the writer can't review this story.")
    if not p.slides:
        b.append("Add at least one postcard.")
    photos = {ph.id: ph for ph in p.photos}
    for i, s in enumerate(p.slides):
        for fl in slide_flags(p, s):
            if fl.startswith(("This postcard has no words", "Mentions", "Contains")):
                b.append(f"Postcard {i + 1}: {fl}")
        if s.mode in ("original", "painted"):
            ok, why = photo_ok_for(s.mode, photos.get(s.photo_id))
            if not ok:
                b.append(f"Postcard {i + 1}: {why}")
        if s.image_check and not s.image_check.get("ok", True):
            b.append(f"Postcard {i + 1}: the picture failed its check ({'; '.join(s.image_check.get('problems', []))}).")
    return b
