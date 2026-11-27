"""Background work: making a postcard picture, and making the film. Runs in the RQ worker."""
import hashlib
import json
import logging
import traceback
from sqlalchemy.orm import Session
from . import storage, imaging, film
from .ai import prompts, schemas
from .ai import llm
from .ai.client import image_block, AIError
from .checks import photo_ok_for, content_sig
from .config import get_settings
from .db import SessionLocal
from .gpu import gpu, GPUError, IMAGE_W, IMAGE_H
from .models import Job, Project, Slide, Photo, Asset, now, audit

log = logging.getLogger("sama.tasks")


class Cancelled(Exception):
    pass


def image_key(p: Project, s: Slide, photo: Photo | None) -> str:
    raw = json.dumps([s.mode, s.visual, s.colour, p.style, s.photo_id, photo.blurs if photo else None, p.continuity])
    return hashlib.sha1(raw.encode()).hexdigest()


def save_asset(db: Session, p: Project, kind: str, data: bytes, content_type: str, ext: str, **meta) -> Asset:
    import uuid
    a = Asset(id=uuid.uuid4().hex, org_id=p.org_id, project_id=p.id, kind=kind, key="", content_type=content_type, bytes=len(data), meta=meta)
    a.key = f"{p.org_id}/{p.id}/{kind}/{a.id}.{ext}"
    storage.put(a.key, data, content_type)
    db.add(a)
    db.flush()
    return a


def _step(db: Session, job: Job, progress: float, message: str, status: str = "running"):
    db.refresh(job)
    if job.status == "cancelled":
        raise Cancelled()
    job.status, job.progress, job.message = status, progress, message
    db.commit()


def run_job(job_id: str) -> None:
    db = SessionLocal()
    job = db.get(Job, job_id)
    if not job or job.status == "cancelled":
        db.close()
        return
    try:
        {"picture": run_picture, "film": run_film, "impact": run_impact}[job.kind](db, job)
        job.status, job.progress, job.finished_at = "done", 1.0, now()
        db.commit()
    except Cancelled:
        db.rollback()
        job = db.get(Job, job_id)
        job.finished_at = now()
        job.message = "Stopped."
        db.commit()
    except (AIError, GPUError, RuntimeError, ValueError) as e:
        db.rollback()
        job = db.get(Job, job_id)
        job.status, job.finished_at = "failed", now()
        job.error = getattr(e, "message", str(e))[:2000]
        db.commit()
        log.warning("job %s failed: %s", job_id, e)
    except Exception as e:  # unexpected: keep the trace for operators, a plain message for users
        db.rollback()
        job = db.get(Job, job_id)
        job.status, job.finished_at, job.error = "failed", now(), "Something went wrong while making this. Try again."
        db.commit()
        log.error("job %s crashed: %s\n%s", job_id, e, traceback.format_exc())
    finally:
        db.close()


# ---------------------------------------------------------------- pictures

def full_colour(p: Project, s: Slide) -> bool:
    if getattr(p, "pencil", False):
        return False
    return s.colour or p.style in prompts.FULL_COLOUR_STYLES


def style_suffix(p: Project, s: Slide, avoid: list[str]) -> str:
    is_pencil = getattr(p, "pencil", False) or p.style == "pencil"
    if is_pencil:
        colour = "masterpiece fine-art graphite pencil drawing on warm archival paper, rich carbon tonal depth from dark graphite to soft paper grain, chiaroscuro shading, monochrome, strictly black and white, no colour"
    elif p.style in ("oil", "living_canvas"):
        colour = "rich oil painting impasto, heavy textured physical brushstrokes, dramatic chiaroscuro lighting, deep luminous shadows, rich layered colour"
    elif p.style in prompts.FULL_COLOUR_STYLES:
        colour = "rich layered colour with deep atmospheric contrast, raking light, and tactile physical medium texture"
    else:
        colour = "muted, restrained colour with rich tonal depth" if s.colour else "monochrome, black and white tonal graphite, no colour"
    extra = (", no " + ", no ".join(a.strip().rstrip(".") for a in avoid if a.strip())) if avoid else ""
    st_name = p.style or "storybook"
    st_spec = prompts.STYLE_TEXT.get(st_name, prompts.STYLE_TEXT["storybook"])
    return f". Style and medium: {st_spec}; {colour}. {prompts.ALWAYS_EXCLUDE}{extra}."


def reference_images(db: Session, p: Project, s: Slide) -> list[bytes]:
    """The first finished picture in the story anchors style and continuity for the rest."""
    if not p.continuity:
        return []
    for other in p.slides:
        if other.id != s.id and other.image_asset_id and other.mode != "original":
            a = db.get(Asset, other.image_asset_id)
            if a:
                return [storage.get(a.key)]
    return []


def run_picture(db: Session, job: Job) -> None:
    s = get_settings()
    p = db.get(Project, job.project_id)
    sl = db.get(Slide, job.slide_id)
    if not p or not sl or sl.project_id != p.id:
        raise ValueError("This postcard no longer exists.")
    if sl.mode == "original":
        raise ValueError("Original photographs are used as they are; there is nothing to make.")
    photo = db.get(Photo, sl.photo_id) if sl.photo_id else None
    from_photo = sl.mode == "painted"
    photo_bytes = None
    if from_photo:
        ok, why = photo_ok_for("painted", photo)
        if not ok:
            raise ValueError(why)
        photo_bytes = storage.get(db.get(Asset, photo.asset_id).key)          # already blurred and cleaned

    _step(db, job, 0.1, "Writing the picture brief")
    idx = [x.id for x in p.slides].index(sl.id)
    content: list = [{"type": "text", "text": prompts.picture_brief(p, sl, idx, from_photo)}]
    if photo_bytes and p.allow_photo_to_claude:
        content.insert(0, image_block(imaging.downscale_jpeg(photo_bytes)))
    try:
        brief = llm.call("vision" if len(content) > 1 else "fast", system=prompts.SYSTEM, content=content,
                         schema=schemas.PICTURE_BRIEF, max_tokens=1500, project=p)
    except Exception as e:
        log.warning("Could not call LLM for picture brief (%s); using postcard visual directly", e)
        brief = {"prompt": sl.visual or sl.text, "people_visible": False, "must_not_show": []}
    refs = reference_images(db, p, sl)

    prompt = (brief.get("prompt") or sl.visual or sl.text) + style_suffix(p, sl, brief.get("must_not_show", []))
    _step(db, job, 0.3, "Painting" if from_photo else "Drawing")
    seed = p.seed + idx
    img = gpu().edit(prompt, photo_bytes, refs, seed) if from_photo else gpu().generate(prompt, refs, seed)
    if not full_colour(p, sl):
        img = imaging.greyscale(img)                           # the colour rule is enforced, not requested

    check = {"ok": True, "problems": []}
    try:
        _step(db, job, 0.7, "Checking the picture", status="checking")
        check = llm.call("vision", system=prompts.SYSTEM,
                         content=[image_block(imaging.downscale_jpeg(img)), {"type": "text", "text": prompts.image_check(sl)}],
                         schema=schemas.IMAGE_CHECK, max_tokens=800, project=p)
    except Exception as e:
        log.warning("Image check skipped due to LLM rate limit or error (%s); accepting NVIDIA image", e)
        check = {"ok": True, "problems": []}

    a = save_asset(db, p, "image", img, "image/png", "png", prompt=prompt, seed=seed, mode=sl.mode, style=p.style)
    sl = db.get(Slide, sl.id)
    sl.image_asset_id, sl.image_key, sl.image_check = a.id, image_key(p, sl, photo), check
    job.result_asset_id = a.id
    job.message = "Ready" if check["ok"] else "Made, but it didn't pass its check: " + "; ".join(check.get("problems", []))
    audit(db, org_id=p.org_id, user_id=job.created_by, project_id=p.id, action="picture.made", slide=sl.id, ok=check["ok"])
    db.commit()


# ---------------------------------------------------------------- film

def still_for(db: Session, p: Project, s: Slide) -> bytes:
    if s.mode == "original" and s.photo_id:
        ph = db.get(Photo, s.photo_id)
        if ph and ph.asset_id:
            return storage.get(db.get(Asset, ph.asset_id).key)
    if s.image_asset_id:
        a = db.get(Asset, s.image_asset_id)
        if a:
            return storage.get(a.key)
    from PIL import Image
    return imaging.to_png(Image.new("RGB", (IMAGE_W, IMAGE_H), film.PAPER))


FILM_FRAME = {"overlay": (768, 1344), "window": (864, 1072)}      # GPU picture sizes close to the film's picture window
CLIP_FRAME = {"overlay": (704, 1280), "window": (704, 864)}       # Wan sizes (multiples of 32)


def music_for(db: Session, film_settings: dict) -> tuple[bytes, str] | None:
    aid = (film_settings or {}).get("musicAssetId")
    a = db.get(Asset, aid) if aid else None
    if not a or a.kind != "music":
        return None
    return storage.get(a.key), a.key.rsplit(".", 1)[-1]


def oil_frames(db: Session, job: Job, p: Project, slides: list[Slide], stills: list[bytes], layout: str,
               start: float, span: float) -> list[bytes]:
    """Repaint every scene as an oil painting for the film (the postcards keep their own style)."""
    w, h = FILM_FRAME[layout]
    out: list[bytes] = []
    refs: list[bytes] = []                             # the first oil frame anchors the look of the rest
    for i, (sl, still) in enumerate(zip(slides, stills)):
        if sl.mode == "original" and sl.photo_id and (ph := db.get(Photo, sl.photo_id)) and ph.video_asset_id:
            out.append(still)                          # real footage isn't repainted; it gets an overlay instead
            continue
        _step(db, job, start + span * i / len(slides), f"Painting scene {i + 1} of {len(slides)} in oils")
        prompt = (prompts.OIL_FILM_EDIT + f"The moment: {sl.visual} Style: {prompts.STYLE_TEXT['oil']}. "
                  f"{prompts.ALWAYS_EXCLUDE}.")
        frame = gpu().edit(prompt, imaging.to_png(imaging.fit(still, w, h)), refs[:1], p.seed + 101 + i, w, h)
        refs.append(frame)
        save_asset(db, p, "filmframe", frame, "image/png", "png", slide=sl.id, look="oil")
        db.commit()
        out.append(frame)
    return out


def animate_scenes(db: Session, job: Job, p: Project, slides: list[Slide], frames: list[bytes], indices: list[int],
                   layout: str, look: str, start: float, span: float) -> dict[int, bytes]:
    if not indices:
        return {}
    _step(db, job, start, "Directing the motion")
    mo = llm.call("fast", system=prompts.SYSTEM, content=prompts.motion(p, indices), schema=schemas.MOTION, max_tokens=2000, project=p)
    motion = {c["n"] - 1: c["motion"] for c in mo["clips"]}
    cw, ch = CLIP_FRAME[layout]
    style = prompts.STYLE_TEXT["oil"] if look == "oil" else prompts.STYLE_TEXT.get(p.style, "")
    clips: dict[int, bytes] = {}
    for k, i in enumerate(indices):
        _step(db, job, start + span * (k + 1) / (len(indices) + 1), f"Animating postcard {i + 1} ({k + 1} of {len(indices)})")
        frame = imaging.to_png(imaging.fit(frames[i], cw, ch))
        prompt = motion.get(i, "Locked camera. Gentle light moves slowly across the scene; the brushwork stays.") + f" Keep the {style} look."
        clip = gpu().animate(frame, prompt, prompts.MOTION_NEGATIVE, p.seed + i)
        save_asset(db, p, "clip", clip, "video/mp4", "mp4", slide=slides[i].id, prompt=prompt, look=look, layout=layout)
        clips[i] = clip
        db.commit()
    return clips


def real_video(db: Session, s: Slide) -> bytes | None:
    """The user's own clip, when the postcard shows an original video."""
    if s.mode != "original" or not s.photo_id:
        return None
    ph = db.get(Photo, s.photo_id)
    a = db.get(Asset, ph.video_asset_id) if ph and ph.video_asset_id else None
    return storage.get(a.key) if a else None


def run_film(db: Session, job: Job) -> None:
    p = db.get(Project, job.project_id)
    if p.status != "approved" or p.approved_sig != content_sig(p):
        raise ValueError("Approve the current version before making the film.")
    f = p.film or {}
    layout, look = p.layout or "window", f.get("look", "postcards")
    slides = list(p.slides)
    stills = [still_for(db, p, x) for x in slides]
    frames = oil_frames(db, job, p, slides, stills, layout, 0.03, 0.3) if look == "oil" else stills
    animated = [i for i, x in enumerate(slides) if x.mode == "animated"]
    clips = animate_scenes(db, job, p, slides, frames, animated, layout, look, 0.35 if look == "oil" else 0.05, 0.4)
    _step(db, job, 0.8, "Putting the film together")
    scenes = []
    for i, x in enumerate(slides):
        video = real_video(db, x)                      # real footage stays real, with an artistic overlay
        grade = film.video_grade("oil" if look == "oil" else p.style, x.colour) if video else ""
        scenes.append(film.Scene(stills[i] if video else frames[i], video or clips.get(i), x.text, grade=grade))
    meta = ", ".join(x for x in (p.location, p.date) if x)
    data = film.build(scenes, total=float(f.get("seconds", 30)), title=p.title if f.get("titleCard") and p.title else "",
                      meta=meta, show_text=f.get("showText", True), sound=f.get("soundKind") if f.get("sound") else None,
                      music=music_for(db, f), music_volume=float(f.get("musicVolume", 0.8)), layout=layout)
    a = save_asset(db, p, "film", data, "video/mp4", "mp4", seconds=f.get("seconds"), look=look, layout=layout)
    job.result_asset_id = a.id
    job.message = "Film ready"
    audit(db, org_id=p.org_id, user_id=job.created_by, project_id=p.id, action="film.made", asset=a.id)
    db.commit()


# ---------------------------------------------------------------- impact film (several letters in one film)

def pick_cards(n: int, k: int) -> list[int]:
    """k cards spread across a story of n, always keeping the last (where the feeling lands)."""
    if k >= n:
        return list(range(n))
    if k == 1:
        return [n - 1]
    return sorted({round(j * (n - 1) / (k - 1)) for j in range(k)})


def latest_asset(db: Session, p: Project, kind: str, slide_id: str, **match) -> Asset | None:
    rows = db.query(Asset).filter(Asset.project_id == p.id, Asset.kind == kind).order_by(Asset.created_at.desc()).all()
    for a in rows:
        m = a.meta or {}
        if m.get("slide") == slide_id and all(m.get(k) == v for k, v in match.items()):
            return a
    return None


def run_impact(db: Session, job: Job) -> None:
    """One film from several approved stories: a title card per letter, then its key postcards."""
    import uuid
    prm = job.params or {}
    layout = prm.get("layout", "overlay")
    scenes: list[film.Scene] = []
    music, used = None, []
    ids = prm.get("projectIds", [])
    for n, pid in enumerate(ids):
        _step(db, job, 0.05 + 0.5 * n / max(1, len(ids)), f"Gathering story {n + 1} of {len(ids)}")
        p = db.get(Project, pid)
        if not p or p.org_id != job.project_id:
            continue
        if p.status != "approved" or p.approved_sig != content_sig(p):
            raise ValueError(f"“{p.title or 'Untitled story'}” has changed since it was approved. Approve it again first.")
        used.append(p.id)
        slides = list(p.slides)
        scenes.append(film.Scene(None, None, "", title=p.title or "A letter", meta=", ".join(x for x in (p.location, p.date) if x)))
        for i in pick_cards(len(slides), int(prm.get("perStory", 3))):
            sl = slides[i]
            video = real_video(db, sl)
            if video:
                scenes.append(film.Scene(still_for(db, p, sl), video, sl.text,
                                         grade=film.video_grade("oil" if prm.get("look") == "oil" else p.style, sl.colour)))
                continue
            clip = latest_asset(db, p, "clip", sl.id, layout=layout)
            frame = latest_asset(db, p, "filmframe", sl.id) if prm.get("look") == "oil" else None
            still = storage.get(frame.key) if frame else still_for(db, p, sl)
            scenes.append(film.Scene(still, storage.get(clip.key) if clip else None, sl.text))
        if prm.get("music") and music is None:
            music = music_for(db, p.film or {})
    if not scenes:
        raise ValueError("Choose at least one approved story.")
    _step(db, job, 0.6, "Putting the film together")
    data = film.build(scenes, total=float(prm.get("seconds", 60)), title=prm.get("title", ""), meta=prm.get("subtitle", ""),
                      show_text=prm.get("showText", True), music=music, layout=layout, max_total=90.0)
    a = Asset(id=uuid.uuid4().hex, org_id=job.project_id, project_id=job.project_id, kind="impact", key="",
              content_type="video/mp4", bytes=len(data), meta={"stories": used, "title": prm.get("title", "")})
    a.key = f"{job.project_id}/impact/{a.id}.mp4"
    storage.put(a.key, data, "video/mp4")
    db.add(a)
    job.result_asset_id = a.id
    job.message = "Impact film ready"
    audit(db, org_id=job.project_id, user_id=job.created_by, project_id=None, action="impact.made", asset=a.id, stories=used)
    db.commit()
