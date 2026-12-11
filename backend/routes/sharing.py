"""Owner-issued, single-use invitations to completed meeting recaps."""

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from ..auth import current_user, digest, owned
from ..database import Meeting, MeetingShare, User, database, now

router = APIRouter(prefix="/api")


class InviteCode(BaseModel):
    code: str = Field(min_length=20, max_length=100)


@router.post("/meetings/{mid}/shares", status_code=201)
def invite(mid: str, user=Depends(current_user), db=Depends(database)):
    meeting = owned(db, user, mid)
    if meeting.status != "complete":
        raise HTTPException(409, "Finish the meeting before sharing its recap.")
    code = secrets.token_urlsafe(24)
    grant = MeetingShare(
        meeting_id=mid, digest=digest(code), expires=now() + timedelta(hours=24)
    )
    db.add(grant)
    db.commit()
    return {"id": grant.id, "code": code, "expires": grant.expires}


@router.get("/meetings/{mid}/shares")
def list_shares(mid: str, user=Depends(current_user), db=Depends(database)):
    owned(db, user, mid)
    rows = db.execute(
        select(MeetingShare, User.email)
        .outerjoin(User, User.id == MeetingShare.reader_id)
        .where(MeetingShare.meeting_id == mid)
        .order_by(MeetingShare.expires.desc())
    )
    return [
        {
            "id": grant.id,
            "reader": email,
            "expired": not email and grant.expires <= now(),
        }
        for grant, email in rows
    ]


@router.delete("/meetings/{mid}/shares/{grant_id}")
def revoke(mid: str, grant_id: str, user=Depends(current_user), db=Depends(database)):
    owned(db, user, mid)
    grant = db.get(MeetingShare, grant_id)
    if not grant or grant.meeting_id != mid:
        raise HTTPException(404, "Invitation not found.")
    if grant.reader_id:
        db.execute(
            delete(MeetingShare).where(
                MeetingShare.meeting_id == mid,
                MeetingShare.reader_id == grant.reader_id,
            )
        )
    else:
        db.delete(grant)
    db.commit()
    return {"ok": True}


@router.post("/shares/redeem")
def redeem(data: InviteCode, user=Depends(current_user), db=Depends(database)):
    valid_meetings = select(Meeting.id).where(
        Meeting.status == "complete", Meeting.user_id != user.id
    )
    code_hash = digest(data.code.strip())
    db.execute(
        update(MeetingShare)
        .where(
            MeetingShare.digest == code_hash,
            MeetingShare.reader_id.is_(None),
            MeetingShare.expires > now(),
            MeetingShare.meeting_id.in_(valid_meetings),
        )
        .values(reader_id=user.id)
    )
    mid = db.scalar(
        select(MeetingShare.meeting_id).where(
            MeetingShare.digest == code_hash,
            MeetingShare.reader_id == user.id,
            MeetingShare.meeting_id.in_(valid_meetings),
        )
    )
    if not mid:
        raise HTTPException(
            404, "This invitation is unavailable. Ask the organizer for a new code."
        )
    db.commit()
    return {"meeting_id": mid}
