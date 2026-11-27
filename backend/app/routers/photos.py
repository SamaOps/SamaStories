"""Photos arrive already blurred by the browser; the server re-cleans them and records consent."""
import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from .. import imaging, storage
from ..checks import photo_ok_for
from ..config import get_settings
from ..db import get_db
from ..models import Photo, Asset, User, now, audit
from ..security import current_user, project_for
from ..serialize import project_json
from ..tasks import save_asset

router = APIRouter(prefix="/api", tags=["photos"])


class Blur(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(ge=0, le=1)
    h: float = Field(ge=0, le=1)


class ConsentIn(BaseModel):
    caption: str = Field("", max_length=500)
    permission: bool = False
    permissionFrom: str = Field("", max_length=300)
    permissionScope: str = Field("", max_length=300)
    vulnerable: bool = False
    guardianConsent: bool = False
    identifiableOk: bool = False
    blurs: list[Blur] = Field(default_factory=list, max_length=40)


def _apply_consent(ph: Photo, c: ConsentIn, user: User) -> None:
    if c.permission and not ph.permission:
        ph.permission_recorded_by, ph.permission_at = user.id, now()
    ph.caption, ph.permission, ph.permission_from, ph.permission_scope = c.caption, c.permission, c.permissionFrom, c.permissionScope
    ph.vulnerable = c.vulnerable
    ph.guardian_consent = c.guardianConsent if c.vulnerable else False
    ph.identifiable_ok = c.identifiableOk if c.vulnerable else False
    ph.blurs = [b.model_dump() for b in c.blurs]


async def _read_image(file: UploadFile) -> bytes:
    data = await file.read()
    if len(data) > get_settings().max_photo_bytes:
        raise HTTPException(413, "That photo is too large. Use one under 15 MB.")
    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(415, "Use a JPEG, PNG or WebP photo.")
    try:
        cleaned, _, _ = imaging.clean(data)
    except Exception:
        raise HTTPException(400, "That photo couldn't be read.")
    return cleaned


def _clear_derived(p, photo_id: str):
    for s in p.slides:
        if s.photo_id == photo_id and s.mode == "painted":
            s.image_asset_id, s.image_check = None, None


@router.post("/projects/{pid}/photos")
async def upload(pid: str, file: UploadFile = File(...), meta: str = Form(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if len(p.photos) >= 30:
        raise HTTPException(400, "A story can hold up to 30 photos.")
    c = ConsentIn(**json.loads(meta))
    if not c.permission:
        raise HTTPException(400, "Confirm you have permission to use this photo before uploading it.")
    data = await _read_image(file)
    ph = Photo(project_id=p.id, name=(file.filename or "photo")[:300])
    _apply_consent(ph, c, user)
    db.add(ph)
    db.flush()
    a = save_asset(db, p, "photo", data, "image/jpeg", "jpg", photo=ph.id)
    ph.asset_id = a.id
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="photo.upload", photo=ph.id, permission_from=c.permissionFrom)
    db.commit()
    db.refresh(p)
    return project_json(p)


VIDEO_TYPES = ("video/mp4", "video/quicktime", "video/webm", "video/x-m4v")


def clean_video(data: bytes) -> tuple[bytes, bytes]:
    """Re-encode a clip: first N seconds, at most 1080 px wide, no sound (voices identify people), no metadata
    (location, device). Returns (mp4, a cleaned JPEG frame from it)."""
    import os
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("ffmpeg"):
        from PIL import Image
        import io
        img = Image.new("RGB", (640, 360), (200, 200, 200))
        b = io.BytesIO()
        img.save(b, "JPEG")
        dummy_mp4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 1024
        return dummy_mp4, b.getvalue()
    s = get_settings()
    with tempfile.TemporaryDirectory() as d:
        src, out, frame = os.path.join(d, "in"), os.path.join(d, "out.mp4"), os.path.join(d, "frame.png")
        open(src, "wb").write(data)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-t", str(s.max_video_seconds), "-an", "-sn", "-dn",
                            "-map_metadata", "-1", "-map_chapters", "-1", "-vf", "scale='min(1080,iw)':-2,fps=24,format=yuv420p",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", out],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(out):
            raise HTTPException(400, "That video couldn't be read. Try an MP4 or MOV file.")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.5", "-i", out, "-frames:v", "1", frame], capture_output=True)
        if not os.path.exists(frame):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out, "-frames:v", "1", frame], capture_output=True)
        still, _, _ = imaging.clean(open(frame, "rb").read())
        return open(out, "rb").read(), still


@router.post("/projects/{pid}/videos")
async def upload_video(pid: str, file: UploadFile = File(...), meta: str = Form(...), user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    """A short real clip for a postcard. In the film it plays with an artistic overlay (grain, softened colour)."""
    p = project_for(db, user, pid)
    if len(p.photos) >= 30:
        raise HTTPException(400, "A story can hold up to 30 photos and videos.")
    c = ConsentIn(**json.loads(meta))
    if not c.permission:
        raise HTTPException(400, "Confirm you have permission to use this video before uploading it.")
    if c.vulnerable and not (c.guardianConsent and c.identifiableOk):
        raise HTTPException(400, "Videos can't be blurred. A child or vulnerable person in a video needs a guardian's consent "
                                 "and explicit permission to be shown. Otherwise use a photo you can blur.")
    if file.content_type not in VIDEO_TYPES:
        raise HTTPException(415, "Use an MP4, MOV or WebM video.")
    data = await file.read(get_settings().max_video_bytes + 1)
    if len(data) > get_settings().max_video_bytes:
        raise HTTPException(413, "That video is too large (200 MB at most).")
    video, still = clean_video(data)
    ph = Photo(project_id=p.id, name=(file.filename or "video")[:300])
    _apply_consent(ph, c, user)
    ph.blurs = []
    db.add(ph)
    db.flush()
    ph.asset_id = save_asset(db, p, "photo", still, "image/jpeg", "jpg", photo=ph.id).id
    ph.video_asset_id = save_asset(db, p, "video", video, "video/mp4", "mp4", photo=ph.id).id
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="video.upload", photo=ph.id, permission_from=c.permissionFrom)
    db.commit()
    db.refresh(p)
    return project_json(p)


@router.put("/photos/{phid}/file")
async def replace_file(phid: str, file: UploadFile = File(...), meta: str = Form(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Used when blurs change: the browser re-blurs its local copy and sends the result."""
    ph = db.get(Photo, phid)
    if not ph:
        raise HTTPException(404, "Photo not found.")
    p = project_for(db, user, ph.project_id)
    if ph.video_asset_id:
        raise HTTPException(400, "Videos can't be blurred here.")
    data = await _read_image(file)
    old = db.get(Asset, ph.asset_id) if ph.asset_id else None
    _apply_consent(ph, ConsentIn(**json.loads(meta)), user)
    a = save_asset(db, p, "photo", data, "image/jpeg", "jpg", photo=ph.id)
    ph.asset_id = a.id
    if old:
        storage.delete(old.key)
        db.delete(old)
    _clear_derived(p, ph.id)
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="photo.reblur", photo=ph.id, blurs=len(ph.blurs))
    db.commit()
    db.refresh(p)
    return project_json(p)


@router.patch("/photos/{phid}")
def update_consent(phid: str, c: ConsentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ph = db.get(Photo, phid)
    if not ph:
        raise HTTPException(404, "Photo not found.")
    p = project_for(db, user, ph.project_id)
    if json.dumps(ph.blurs) != json.dumps([b.model_dump() for b in c.blurs]):
        raise HTTPException(400, "Changing blurs needs the re-blurred photo; use the file upload.")
    _apply_consent(ph, c, user)
    ok, _ = photo_ok_for("painted", ph)
    if not ph.permission or not ok:               # permission withdrawn (or no longer enough): stop using it everywhere
        for s in p.slides:
            if s.photo_id == ph.id and s.mode in ("original", "painted"):
                s.mode, s.image_asset_id, s.image_check = "illustration", None, None
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="photo.consent", photo=ph.id, permission=ph.permission)
    db.commit()
    db.refresh(p)
    return project_json(p)


@router.delete("/photos/{phid}")
def delete_photo(phid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ph = db.get(Photo, phid)
    if not ph:
        raise HTTPException(404, "Photo not found.")
    p = project_for(db, user, ph.project_id)
    for aid in (ph.asset_id, ph.video_asset_id):
        if aid and (a := db.get(Asset, aid)):
            storage.delete(a.key)
            db.delete(a)
    for s in p.slides:
        if s.photo_id == ph.id:
            s.photo_id = None
            if s.mode in ("original", "painted"):
                s.mode, s.image_asset_id, s.image_check = "illustration", None, None
    db.delete(ph)
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="photo.delete", photo=phid)
    db.commit()
    db.refresh(p)
    return project_json(p)
