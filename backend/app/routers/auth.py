from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User, Org, audit
from ..security import hash_password, verify_password, set_session, clear_session, current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])
from ..ratelimit import throttle as _throttle


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10)
    name: str = ""
    code: str = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str


def me_json(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "orgId": u.org_id, "personal": get_settings().personal_mode}


@router.post("/signup")
def signup(body: SignupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    if s.personal_mode:
        raise HTTPException(404, "There are no accounts in personal mode.")
    _throttle("signup:" + (request.client.host if request.client else "?"))
    first = db.scalar(select(func.count(User.id))) == 0
    if not first and (not s.signup_code or body.code != s.signup_code):
        raise HTTPException(403, "Ask an administrator for the sign-up code.")
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists.")
    org = db.scalar(select(Org)) or Org(name="Sama Digital Foundation")      # single-organisation deployment
    db.add(org)
    db.flush()
    u = User(org_id=org.id, email=body.email.lower(), name=body.name, pw_hash=hash_password(body.password), role="admin" if first else "staff")
    db.add(u)
    db.flush()
    audit(db, org_id=org.id, user_id=u.id, project_id=None, action="user.signup")
    db.commit()
    set_session(response, u)
    return me_json(u)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if get_settings().personal_mode:
        raise HTTPException(404, "There are no accounts in personal mode.")
    _throttle("login:" + body.email.lower())
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.pw_hash):
        raise HTTPException(401, "That email and password don't match.")
    set_session(response, u)
    return me_json(u)


@router.post("/logout")
def logout(response: Response):
    clear_session(response)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return me_json(user)
