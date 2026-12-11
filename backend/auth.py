import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from .database import Meeting, MeetingShare, SessionToken, User, database, now
from .schemas import Login, Preferences, Register

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher(memory_cost=32768, parallelism=1)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def identity(db, token):
    session = db.get(SessionToken, digest(token))
    if not session or session.expires <= now():
        raise HTTPException(401, "Please sign in again.")
    return db.get(User, session.user_id)


def current_user(
    auth: HTTPAuthorizationCredentials = Depends(bearer), db: DB = Depends(database)
):
    return identity(db, auth.credentials if auth else "")


def owned(db, user, meeting_id):
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or meeting.user_id != user.id:
        raise HTTPException(404, "Meeting not found.")
    return meeting


def accessible(user_id):
    shared = select(MeetingShare.meeting_id).where(MeetingShare.reader_id == user_id)
    return (Meeting.user_id == user_id) | (
        (Meeting.status == "complete") & Meeting.id.in_(shared)
    )


def readable(db, user, mid):
    m = db.scalar(select(Meeting).where(Meeting.id == mid, accessible(user.id)))
    if m is None:
        raise HTTPException(404, "Meeting not found.")
    return m


def public(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "preferences": Preferences(**user.preferences),
    }


def issue(db, user):
    token = secrets.token_urlsafe(40)
    db.execute(delete(SessionToken).where(SessionToken.expires <= now()))
    db.add(
        SessionToken(
            digest=digest(token), user_id=user.id, expires=now() + timedelta(hours=12)
        )
    )
    db.commit()
    return {"token": token, "user": public(user)}


@router.post("/auth/register", status_code=201)
def register(data: Register, db: DB = Depends(database)):
    user = User(
        name=data.name.strip(),
        email=str(data.email).lower(),
        password_hash=hasher.hash(data.password),
    )
    db.add(user)
    try:
        db.flush()
        return issue(db, user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That email already has an account.")


@router.post("/auth/login")
def login(data: Login, db: DB = Depends(database)):
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    try:
        hasher.verify(user.password_hash if user else dummy_hash, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Email or password is incorrect.")
    return issue(db, user)


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return public(user)


@router.post("/auth/logout")
def logout(
    auth=Depends(bearer), user=Depends(current_user), db: DB = Depends(database)
):
    db.delete(db.get(SessionToken, digest(auth.credentials)))
    db.commit()
    return {"ok": True}


@router.put("/settings")
def settings(data: Preferences, user=Depends(current_user), db: DB = Depends(database)):
    user.preferences = data.model_dump()
    db.commit()
    return public(user)
