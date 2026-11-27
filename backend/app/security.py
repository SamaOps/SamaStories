"""Password hashing, session cookies, and org-scoped access to projects."""
from datetime import timedelta
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from .config import get_settings
from .db import get_db
from .models import User, Project, now

_ph = PasswordHasher()
COOKIE = "sama_session"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, h: str) -> bool:
    try:
        return _ph.verify(h, pw)
    except VerifyMismatchError:
        return False


def set_session(resp: Response, user: User) -> None:
    s = get_settings()
    token = jwt.encode({"sub": user.id, "org": user.org_id, "exp": now() + timedelta(hours=s.session_hours)}, s.secret_key, algorithm="HS256")
    resp.set_cookie(COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="strict", max_age=s.session_hours * 3600)


def clear_session(resp: Response) -> None:
    resp.delete_cookie(COOKIE)


PERSONAL_EMAIL = "me@this-computer.local"


def personal_user(db: Session) -> User:
    """Personal mode: the one person using this computer. Created on first use; never signs in."""
    from sqlalchemy import select
    from .models import Org
    u = db.scalar(select(User).where(User.email == PERSONAL_EMAIL))
    if u:
        return u
    org = db.scalar(select(Org)) or Org(name="My stories")
    db.add(org)
    db.flush()
    u = User(org_id=org.id, email=PERSONAL_EMAIL, name="Me", pw_hash="!", role="admin")   # "!" never matches a password
    db.add(u)
    db.commit()
    return u


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    if get_settings().personal_mode:
        return personal_user(db)
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Your session has ended. Sign in again.")
    user = db.get(User, data["sub"])
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    return user


def project_for(db: Session, user: User, project_id: str) -> Project:
    """Projects are visible to everyone in the owner's organisation; nothing crosses organisations."""
    p = db.get(Project, project_id)
    if not p or p.org_id != user.org_id:
        raise HTTPException(404, "Story not found.")
    return p
