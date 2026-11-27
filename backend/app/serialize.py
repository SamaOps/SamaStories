"""One JSON shape for a story, shared by the API and the browser."""
from sqlalchemy.orm import object_session
from .checks import content_sig, approval_blockers, slide_flags, writer_review_state
from .models import Project


def iso(d):
    return d.isoformat() if d else None


def project_json(p: Project, full: bool = True) -> dict:
    base = {"id": p.id, "title": p.title, "status": p.status, "isExample": p.is_example, "updatedAt": iso(p.updated_at),
            "slidesN": len(p.slides), "letter": (p.letter or "")[:90]}
    if not full:
        return base
    sig = content_sig(p)
    return {**base, "letter": p.letter, "version": p.version, "date": p.date, "location": p.location, "context": p.context,
            "audience": p.audience, "sensitivity": p.sensitivity, "interp": p.interp, "interpConfirmed": p.interp_confirmed,
            "interpretations": getattr(p, "interpretations", None), "pencil": getattr(p, "pencil", False),
            "answers": p.answers, "style": p.style, "tone": p.tone, "people": p.people, "layout": p.layout, "showQuote": p.show_quote, "continuity": p.continuity, "allowPhotoToClaude": p.allow_photo_to_claude,
            "film": p.film, "stamp": p.stamp, "approvedSig": p.approved_sig, "approvedAt": iso(p.approved_at), "createdAt": iso(p.created_at),
            "requireWriterReview": p.require_writer_review, "writerReviewWaiver": p.writer_review_waiver,
            "writerReview": writer_review_state(p, object_session(p)) if object_session(p) else None,
            "sig": sig, "approvedCurrent": p.status == "approved" and p.approved_sig == sig, "blockers": approval_blockers(p),
            "slides": [{"id": s.id, "text": s.text, "source": s.source, "visual": s.visual, "why": s.why, "colour": s.colour,
                        "photoId": s.photo_id, "mode": s.mode, "svg": s.svg, "imageAssetId": s.image_asset_id, "imageKey": s.image_key,
                        "imageCheck": s.image_check, "checks": s.checks, "flags": slide_flags(p, s)} for s in p.slides],
            "photos": [{"id": ph.id, "assetId": ph.asset_id, "videoAssetId": ph.video_asset_id, "name": ph.name, "caption": ph.caption, "permission": ph.permission,
                        "permissionFrom": ph.permission_from, "permissionScope": ph.permission_scope, "permissionAt": iso(ph.permission_at),
                        "vulnerable": ph.vulnerable, "guardianConsent": ph.guardian_consent, "identifiableOk": ph.identifiable_ok,
                        "blurs": ph.blurs, "expiresAt": iso(ph.expires_at)} for ph in p.photos]}
