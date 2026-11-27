"""Data model. Letters, understanding and postcards live in the database; pixels live in object storage."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Text, Boolean, Integer, Float, DateTime, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def _id() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


class Org(Base):
    __tablename__ = "orgs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    pw_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="staff")      # staff | admin
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(300), default="")
    date: Mapped[str] = mapped_column(String(100), default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    context: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[str] = mapped_column(String(30), default="donors")
    sensitivity: Mapped[str] = mapped_column(Text, default="")
    letter: Mapped[str] = mapped_column(Text, default="")
    is_example: Mapped[bool] = mapped_column(Boolean, default=False)
    interp: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    interp_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    interpretations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    pencil: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    answers: Mapped[str] = mapped_column(Text, default="")
    style: Mapped[str] = mapped_column(String(40), default="pencil")
    tone: Mapped[str] = mapped_column(String(30), default="", server_default="")        # the writer's chosen tone; "" = let the letter decide
    people: Mapped[str] = mapped_column(Text, default="", server_default="")            # who is in the letter, in the writer's words
    layout: Mapped[str] = mapped_column(String(20), default="overlay", server_default="overlay")   # overlay: words over a faded picture | window
    show_quote: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")   # print the letter's own words under each postcard line
    continuity: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_photo_to_claude: Mapped[bool] = mapped_column(Boolean, default=False)
    film: Mapped[dict] = mapped_column(JSON, default=lambda: {"seconds": 30, "sound": False, "soundKind": "room", "showText": True, "titleCard": True})
    stamp: Mapped[bool] = mapped_column(Boolean, default=True)
    seed: Mapped[int] = mapped_column(Integer, default=lambda: uuid.uuid4().int % 2_000_000_000)
    version: Mapped[int] = mapped_column(Integer, default=1)             # optimistic concurrency
    require_writer_review: Mapped[bool] = mapped_column(Boolean, default=True)
    writer_review_waiver: Mapped[str] = mapped_column(Text, default="")  # why the writer can't review (required to waive)
    status: Mapped[str] = mapped_column(String(20), default="draft")     # draft | approved
    approved_sig: Mapped[str] = mapped_column(String(64), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    slides: Mapped[list["Slide"]] = relationship(back_populates="project", order_by="Slide.position", cascade="all, delete-orphan")
    photos: Mapped[list["Photo"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Slide(Base):
    __tablename__ = "slides"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)            # client-generated, stable across saves
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text, default="")
    visual: Mapped[str] = mapped_column(Text, default="")
    why: Mapped[str] = mapped_column(Text, default="")
    colour: Mapped[bool] = mapped_column(Boolean, default=False)
    photo_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default="illustration")   # original | painted | illustration | animated
    svg: Mapped[str] = mapped_column(Text, default="")                      # optional vector fallback from the prototype
    image_asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    image_key: Mapped[str] = mapped_column(String(64), default="")         # hash of the inputs the image was made from
    image_check: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    checks: Mapped[dict | None] = mapped_column(JSON, nullable=True)       # faithfulness check result
    project: Mapped[Project] = relationship(back_populates="slides")


class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)                # the still (for a video: a frame from it)
    video_asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)          # set when this is a video clip
    name: Mapped[str] = mapped_column(String(300), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    # consent record
    permission: Mapped[bool] = mapped_column(Boolean, default=False)
    permission_from: Mapped[str] = mapped_column(String(300), default="")   # who gave permission
    permission_scope: Mapped[str] = mapped_column(String(300), default="")  # e.g. "Sama social media, 2026"
    permission_recorded_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    permission_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vulnerable: Mapped[bool] = mapped_column(Boolean, default=False)
    guardian_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    identifiable_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    blurs: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    project: Mapped[Project] = relationship(back_populates="photos")


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(20))            # photo | image | clip | film | music | impact
    key: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100))
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    slide_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))            # picture | film | impact
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|checking|done|failed|cancelled
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    result_asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_jobs_project_status", "project_id", "status"),)


class WriterReview(Base):
    """A private link the letter's writer (or the partner) uses to approve their own story before export."""
    __tablename__ = "writer_reviews"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)       # only the hash is stored
    sig: Mapped[str] = mapped_column(String(64))                          # writer_sig of the version shown
    writer_name: Mapped[str] = mapped_column(String(200), default="")
    language: Mapped[str] = mapped_column(String(5), default="en", server_default="en")   # en | hi | mr: the page's language
    status: Mapped[str] = mapped_column(String(20), default="pending")    # pending | approved | changes | revoked
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def audit(db, *, org_id: str, user_id: str | None, project_id: str | None, action: str, **detail) -> None:
    db.add(AuditEvent(org_id=org_id, user_id=user_id, project_id=project_id, action=action, detail=detail))
