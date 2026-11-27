from collections.abc import Iterator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from .config import get_settings

_s = get_settings()
_kw = {"connect_args": {"check_same_thread": False, "timeout": 30}} if _s.database_url.startswith("sqlite") else {"pool_pre_ping": True}
engine = create_engine(_s.database_url, **_kw)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
