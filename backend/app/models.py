"""SQLAlchemy 2.0 declarative models mirroring BUILD_SPEC §2.

Dates and timestamps are stored as ISO-8601 TEXT, exactly as the spec's DDL
says, via the type decorators below -- so the columns keep TEXT affinity (and
sort correctly with plain string comparison) while the Python side still gets
real `date` / `datetime` objects.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Float,
    Text,
    TypeDecorator,
    UniqueConstraint,
    text,
)
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

DEFAULT_PHOTO_ANGLES = '["front","side","back"]'

#: Deterministic constraint names, so later migrations can reference them --
#: SQLite's batch ALTER needs a name to work with.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IsoDate(TypeDecorator):
    """A calendar date as ISO TEXT. Always a LOCAL date -- see §5.1."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: date | None, dialect) -> str | None:
        return value.isoformat() if value is not None else None

    def process_result_value(self, value: str | None, dialect) -> date | None:
        return date.fromisoformat(value) if value is not None else None


class IsoDateTime(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> str | None:
        return value.isoformat() if value is not None else None

    def process_result_value(self, value: str | None, dialect) -> datetime | None:
        return datetime.fromisoformat(value) if value is not None else None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(IsoDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        IsoDateTime, default=utcnow, onupdate=utcnow
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: Identity key. Authentik's email claim can change or be absent depending
    #: on the source; the username is the stable header value.
    authentik_username: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    theme_pref: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'system'")
    )
    show_bodyfat: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1")
    )

    #: Development aid: while set, `current_user` serves this account's shadow
    #: row instead, so every screen reads and writes a throwaway dataset. The
    #: flag stays on the real row -- the shadow never carries it.
    sandbox_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )
    #: Set on the shadow row only, pointing back at the account that owns it.
    #: Non-null is what makes a row a sandbox; deleting it cascades the whole
    #: test dataset away.
    sandbox_of_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )

    tokens: Mapped[list[IngestToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    goals: Mapped[list[Goal]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class IngestToken(Base):
    """A table, not a column on `users`: a column makes rotation destructive --
    you cannot issue a new token before retiring the old one, so the phone
    breaks between the two steps."""

    __tablename__ = "ingest_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    label: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(IsoDateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(IsoDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(IsoDateTime)

    user: Mapped[User] = relationship(back_populates="tokens")

    __table_args__ = (Index("ix_tokens_hash", "token_hash"),)


class Goal(Base, TimestampMixin):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: What the person calls this plan. Optional -- a goal without one still
    #: works everywhere; the screens fall back to describing it by its dates.
    name: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(IsoDate, nullable=False)
    start_weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    target_weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    target_date: Mapped[date] = mapped_column(IsoDate, nullable=False)
    start_bodyfat_pct: Mapped[float | None] = mapped_column(Float)
    target_bodyfat_pct: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)
    kcal_per_kg: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("7700")
    )
    #: Length of the trailing window the TDEE estimate fits over, in weeks --
    #: not a count of weeks that must qualify. See services/tdee.py.
    tdee_rolling_weeks: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("8")
    )
    photo_interval_weeks: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("4")
    )
    major_checkpoint_interval_weeks: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("14")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1")
    )
    ended_at: Mapped[datetime | None] = mapped_column(IsoDateTime)

    user: Mapped[User] = relationship(back_populates="goals")
    checkpoints: Mapped[list[Checkpoint]] = relationship(
        back_populates="goal", cascade="all, delete-orphan"
    )

    __table_args__ = (
        # Enforces "one active goal per user" in the database rather than in
        # application code that a later refactor could drop.
        Index(
            "ux_goals_one_active",
            "user_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
    )


class Checkpoint(Base, TimestampMixin):
    """`week_number` IS stored here -- for a checkpoint it is the definition,
    not a derivation."""

    __tablename__ = "checkpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("goals.id", ondelete="CASCADE"), nullable=False
    )
    week_number: Mapped[int] = mapped_column(Integer, nullable=False)
    is_major: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )
    target_weight_kg: Mapped[float | None] = mapped_column(Float)
    target_bodyfat_pct: Mapped[float | None] = mapped_column(Float)
    visual_goal_text: Mapped[str | None] = mapped_column(Text)
    photo_angles_required: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text(f"'{DEFAULT_PHOTO_ANGLES}'")
    )

    goal: Mapped[Goal] = relationship(back_populates="checkpoints")

    __table_args__ = (UniqueConstraint("goal_id", "week_number"),)


class ProgressEntry(Base, TimestampMixin):
    """No `week_number` column: it is a pure function of goal.start_date and
    entry.date, and storing it would go stale the moment a start date is
    corrected, with nothing in the app noticing."""

    __tablename__ = "progress_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    goal_id: Mapped[int | None] = mapped_column(ForeignKey("goals.id"))
    date: Mapped[date] = mapped_column(IsoDate, nullable=False)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    bodyfat_pct: Mapped[float | None] = mapped_column(Float)
    waist_cm: Mapped[float | None] = mapped_column(Float)
    chest_cm: Mapped[float | None] = mapped_column(Float)
    biceps_cm: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)

    photos: Mapped[list[Photo]] = relationship(
        back_populates="entry", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("user_id", "date"),)


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    progress_entry_id: Mapped[int] = mapped_column(
        ForeignKey("progress_entries.id", ondelete="CASCADE"), nullable=False
    )
    angle: Mapped[str] = mapped_column(Text, nullable=False)
    #: Relative to PHOTO_ROOT: <user_id>/<entry_id>/<angle>.jpg
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    bytes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(IsoDateTime, default=utcnow)

    entry: Mapped[ProgressEntry] = relationship(back_populates="photos")

    __table_args__ = (UniqueConstraint("progress_entry_id", "angle"),)


class DailyLog(Base, TimestampMixin):
    __tablename__ = "daily_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: LOCAL calendar date as sent by the phone, never converted to UTC (§5.1).
    date: Mapped[date] = mapped_column(IsoDate, nullable=False)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    calories: Mapped[float | None] = mapped_column(Float)
    weight_source: Mapped[str | None] = mapped_column(Text)
    calories_source: Mapped[str | None] = mapped_column(Text)

    #: Switched off by hand, per value rather than per day: a restaurant night
    #: where the food log was abandoned is not a low-intake day, but that
    #: morning's weigh-in is still perfectly good. Ingest never writes these.
    weight_excluded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )
    calories_excluded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )

    __table_args__ = (
        UniqueConstraint("user_id", "date"),
        Index("ix_daily_user_date", "user_id", "date"),
    )


class DailyMetric(Base, TimestampMixin):
    """A day's figure for a Health metric that has no column on `daily_logs`.

    Long and narrow on purpose. Macros and steps are collected now so the
    history exists by the time anything reads them, and a column per metric
    would mean a migration and a model edit for each -- while the whole point of
    the metric-named payload is that adding one costs nothing but a duplicated
    Shortcut. `ingest_events.raw_payload` is not a substitute: it is pruned to
    the last few successful pushes per user, so data kept only there is gone
    inside a month.

    Weight and dietary energy stay on `daily_logs`. The TDEE maths, the
    exclusion flags and every metrics endpoint are built on those two columns,
    and moving them here would buy nothing.
    """

    __tablename__ = "daily_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: LOCAL calendar date as sent by the phone, never converted to UTC (§5.1).
    date: Mapped[date] = mapped_column(IsoDate, nullable=False)
    #: A canonical name from `healthexport.METRICS`, never the phone's spelling.
    metric: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    #: Stored alongside the value rather than assumed from the name, so a later
    #: change to the canonical unit cannot silently reinterpret old rows.
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("user_id", "date", "metric"),
        Index("ix_daily_metrics_user_metric_date", "user_id", "metric", "date"),
    )


class IngestEvent(Base):
    """Health Auto Export fires and forgets. Without a record of what arrived, a
    silent failure -- expired token, renamed metric after an iOS update, phone
    on airplane mode -- is invisible for weeks while the TDEE numbers rot."""

    __tablename__ = "ingest_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: Null when the token did not resolve to a user.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    received_at: Mapped[datetime] = mapped_column(
        IsoDateTime, nullable=False, default=utcnow
    )
    #: ok | parse_error | auth_error | validation_error
    status: Mapped[str] = mapped_column(Text, nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    payload_bytes: Mapped[int | None] = mapped_column(Integer)
    raw_payload: Mapped[str | None] = mapped_column(Text)
    parse_error: Mapped[str | None] = mapped_column(Text)
    #: JSON array of the dates this payload touched.
    dates_written: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_ingest_user_time", "user_id", text("received_at DESC")),
    )
