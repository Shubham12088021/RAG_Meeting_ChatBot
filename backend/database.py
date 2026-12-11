from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE_URL


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def uid():
    return uuid4().hex


def record(obj):
    return {col.name: getattr(obj, col.name) for col in obj.__table__.columns}


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AssistantAccount(Base):
    __tablename__ = "assistant_accounts"
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(254))


class SessionToken(Base):
    __tablename__ = "sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires: Mapped[datetime] = mapped_column(DateTime)


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(180))
    meeting_url: Mapped[str] = mapped_column(String(150), default="")
    meeting_date: Mapped[datetime] = mapped_column(default=now)
    start_time: Mapped[datetime | None]
    end_time: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    consent: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(32), default="ready")
    detail: Mapped[str] = mapped_column(Text, default="")
    duration: Mapped[float] = mapped_column(Float, default=0)
    recorded: Mapped[bool] = mapped_column(Boolean, default=False)


class MeetingShare(Base):
    __tablename__ = "meeting_shares"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[datetime]
    reader_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )


class Transcript(Base):
    __tablename__ = "transcripts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    speaker_label: Mapped[str] = mapped_column(default="Unknown speaker")
    original_text: Mapped[str] = mapped_column(Text)
    translated_text: Mapped[str | None] = mapped_column(Text)
    detected_language: Mapped[str] = mapped_column(String(16))
    start_timestamp: Mapped[float]
    end_timestamp: Mapped[float]
    indexed: Mapped[bool] = mapped_column(default=False)


class Summary(Base):
    __tablename__ = "meeting_summaries"
    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    through_transcript_id: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[list] = mapped_column(JSON)
    decisions: Mapped[list] = mapped_column(JSON)
    action_items: Mapped[list] = mapped_column(JSON)
    deadlines: Mapped[list] = mapped_column(JSON)
    follow_ups: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Chat(Base):
    __tablename__ = "chat_history"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    meeting_id: Mapped[str | None] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE")
    )
    thread_id: Mapped[str] = mapped_column(String(32), index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)


sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30} if sqlite else {},
)
if sqlite:

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")


Session = sessionmaker(engine, expire_on_commit=False)


def summary_is_current():
    latest_id = (
        select(func.max(Transcript.id))
        .where(Transcript.meeting_id == Summary.meeting_id)
        .correlate(Summary)
        .scalar_subquery()
    )
    return Summary.through_transcript_id == latest_id


def initialize_database():
    Base.metadata.create_all(engine)
    # Existing installations predate transcript versioning. Only certify a legacy
    # recap when it actually cites the last appended segment; others can be rebuilt.
    with engine.begin() as conn:
        columns = inspect(conn).get_columns(Summary.__tablename__)
        if any(col["name"] == "through_transcript_id" for col in columns):
            return
        conn.execute(
            text(
                "ALTER TABLE meeting_summaries ADD COLUMN through_transcript_id INTEGER"
            )
        )
        rows = (
            conn.execute(
                select(Summary.__table__, func.max(Transcript.id).label("last_id"))
                .join(Transcript, Transcript.meeting_id == Summary.meeting_id)
                .group_by(Summary.meeting_id)
            )
            .mappings()
            .all()
        )
        for row in rows:
            findings = (
                item
                for section in (
                    "summary",
                    "decisions",
                    "deadlines",
                    "action_items",
                    "follow_ups",
                )
                for item in row[section]
            )
            if any(row["last_id"] in item.get("ids", []) for item in findings):
                conn.execute(
                    Summary.__table__.update()
                    .where(Summary.meeting_id == row["meeting_id"])
                    .values(through_transcript_id=row["last_id"])
                )


def database():
    with Session() as session:
        yield session
