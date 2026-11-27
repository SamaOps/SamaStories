"""Story intelligence. Synchronous: each call takes seconds to a minute and returns the updated story."""
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from ..ai import prompts, schemas
from ..ai import llm
from ..db import get_db
from ..models import Slide, User, audit
from ..security import current_user, project_for
from ..serialize import project_json

router = APIRouter(prefix="/api/projects/{pid}", tags=["ai"])


def _arr(v):
    return [str(x) for x in v if str(x).strip()] if isinstance(v, list) else []


@router.post("/understand")
def understand(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    if not p.letter.strip():
        raise HTTPException(400, "Add the letter first.")
    r = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.understand(p), schema=schemas.UNDERSTAND, project=p)

    # Populate compatibility keys
    if "emotional_centre" in r and not r.get("centre"):
        r["centre"] = r["emotional_centre"]
    if "speaker" in r and not r.get("point_of_view"):
        r["point_of_view"] = r["speaker"]
    if "the_turn" in r and not r.get("key_moment"):
        r["key_moment"] = r["the_turn"]
    if "unclear" in r and not r.get("questions"):
        r["questions"] = r["unclear"]

    # Store full understanding
    p.interp = dict(r)
    p.interp_confirmed = False
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="ai.understand")
    db.commit()
    return project_json(p)


@router.post("/interpretations")
def interpretations(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stage B: Propose three visual interpretations of the letter."""
    p = project_for(db, user, pid)
    if not p.interp:
        raise HTTPException(400, "Understand the story first.")
    r = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.interpretations(p), schema=schemas.INTERPRETATIONS, max_tokens=4000, project=p)
    p.interpretations = r.get("interpretations") or []
    if p.interpretations and not p.style:
        p.style = p.interpretations[0].get("style", "storybook")
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="ai.interpretations", n=len(p.interpretations))
    db.commit()
    return project_json(p)


@router.post("/postcards")
def postcards(pid: str, body: dict = Body(default={}), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stage C: Write the postcard sequence for the chosen interpretation and style."""
    p = project_for(db, user, pid)
    if not p.interp_confirmed:
        raise HTTPException(400, "Confirm the story understanding first.")

    chosen_style = body.get("style") or p.style or "storybook"
    p.style = chosen_style
    if "pencil" in body:
        p.pencil = bool(body["pencil"])

    permitted = [ph for ph in p.photos if ph.permission and ph.asset_id]
    r = llm.call(
        "reasoning",
        system=prompts.SYSTEM,
        content=prompts.postcards(p, [("(video clip) " if ph.video_asset_id else "") + (ph.caption or "") for ph in permitted], style=chosen_style),
        schema=schemas.POSTCARDS,
        max_tokens=8000,
        project=p
    )
    cards = r["postcards"][:8]
    if len(cards) < 3:
        raise HTTPException(502, "Model returned too few postcards. Try again.")

    import uuid
    slides = []
    for i, c in enumerate(cards):
        n = c.get("photo")
        ph = permitted[n - 1] if isinstance(n, int) and 1 <= n <= len(permitted) else None
        usable = ph is not None and (not ph.vulnerable or ph.identifiable_ok or ph.blurs)
        slides.append(Slide(
            id="s_" + uuid.uuid4().hex[:12],
            project_id=p.id,
            position=i,
            text=c["text"],
            source=c["source"],
            visual=c["visual"],
            why=c["why"],
            colour=bool(c["colour"]),
            photo_id=ph.id if ph else None,
            mode="painted" if usable else "illustration"
        ))
    p.slides = slides
    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="ai.postcards", n=len(slides))
    db.commit()
    return project_json(p)


@router.post("/slides/{sid}/rewrite")
def rewrite(pid: str, sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = project_for(db, user, pid)
    idx = next((i for i, s in enumerate(p.slides) if s.id == sid), None)
    if idx is None:
        raise HTTPException(404, "Postcard not found.")
    r = llm.call("fast", system=prompts.SYSTEM, content=prompts.rewrite(p, idx), schema=schemas.REWRITE, max_tokens=1500, project=p)
    s = p.slides[idx]
    s.text, s.source, s.why, s.checks = r["text"], r["source"] or s.source, r["why"] or s.why, None
    p.version += 1
    db.commit()
    return project_json(p)


@router.post("/check")
def check(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stage E: The editor's pass."""
    p = project_for(db, user, pid)
    if not p.slides:
        raise HTTPException(400, "There are no postcards to check.")

    r = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.check(p), schema=schemas.CHECK, project=p)
    letter_lower = (p.letter or "").lower()

    for c in r["checks"]:
        if 1 <= c["n"] <= len(p.slides):
            sl = p.slides[c["n"] - 1]
            ok = c["ok"]
            issue = c["issue"]
            suggestion = c["suggestion"]

            # Automated validation checks
            words = sl.text.split()
            if len(words) > 18:
                ok = False
                issue = (issue + "; " if issue else "") + f"Line is {len(words)} words (max 18 words)"

            # Check banned phrases
            text_lower = sl.text.lower()
            found_banned = [bp for bp in prompts.BANNED_PHRASES if bp in text_lower and bp not in letter_lower]
            if found_banned:
                ok = False
                issue = (issue + "; " if issue else "") + f"Contains generic phrase '{found_banned[0]}'"

            sl.checks = {"ok": ok, "issue": issue, "suggestion": suggestion}

    p.version += 1
    audit(db, org_id=p.org_id, user_id=user.id, project_id=p.id, action="ai.check", failed=sum(not s.checks.get("ok") for s in p.slides if s.checks))
    db.commit()
    return {**project_json(p), "sequenceNote": r.get("sequence", "One connected story.")}
