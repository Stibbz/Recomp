"""BUILD_SPEC §2 / §2.1 -- the schema's guarantees, not just its shape.

Exercised against a real SQLite file so the pragmas, the ON DELETE CASCADE
clauses and the partial unique index are actually in play. `alembic check`
proves the migration and these models agree.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import _apply_pragmas
from app.models import Base, DailyLog, Goal, IngestToken, User


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'test.db'}", future=True)
    event.listen(eng, "connect", _apply_pragmas)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


def make_user(session: Session, username: str = "stibbz") -> User:
    user = User(authentik_username=username)
    session.add(user)
    session.commit()
    return user


def make_goal(user: User, *, is_active: bool = True) -> Goal:
    return Goal(
        user_id=user.id,
        start_date=date(2026, 9, 14),
        start_weight_kg=94.0,
        target_weight_kg=80.5,
        target_date=date(2027, 7, 5),
        is_active=is_active,
    )


# --- §2.1 pragmas ---------------------------------------------------------


def test_pragmas_are_applied_on_every_connection(engine):
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_foreign_keys_are_enforced(session):
    """Without PRAGMA foreign_keys=ON this insert would silently succeed."""
    session.add(IngestToken(user_id=999, token_hash="orphan"))
    with pytest.raises(IntegrityError):
        session.commit()


# --- cascades -------------------------------------------------------------


def test_deleting_a_user_cascades_to_their_data(session, engine):
    user = make_user(session)
    session.add_all(
        [
            IngestToken(user_id=user.id, token_hash="abc"),
            make_goal(user),
            DailyLog(user_id=user.id, date=date(2026, 9, 14), weight_kg=94.0),
        ]
    )
    session.commit()

    session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})
    session.commit()

    assert session.scalars(select(IngestToken)).all() == []
    assert session.scalars(select(Goal)).all() == []
    assert session.scalars(select(DailyLog)).all() == []


# --- one active goal per user --------------------------------------------


def test_a_user_cannot_have_two_active_goals(session):
    user = make_user(session)
    session.add(make_goal(user))
    session.commit()

    session.add(make_goal(user))
    with pytest.raises(IntegrityError):
        session.commit()


def test_a_retired_goal_does_not_block_a_new_active_one(session):
    """The handover promises 'one active row per user; historical rows kept'."""
    user = make_user(session)
    session.add(make_goal(user, is_active=False))
    session.commit()

    session.add(make_goal(user, is_active=True))
    session.commit()

    assert len(session.scalars(select(Goal)).all()) == 2


def test_two_users_may_each_have_an_active_goal(session):
    a = make_user(session, "stibbz")
    b = make_user(session, "user2")
    session.add_all([make_goal(a), make_goal(b)])
    session.commit()

    assert len(session.scalars(select(Goal)).all()) == 2


# --- idempotency keys -----------------------------------------------------


def test_daily_logs_are_unique_per_user_and_date(session):
    """The ingest endpoint's idempotency depends on this constraint."""
    user = make_user(session)
    session.add(DailyLog(user_id=user.id, date=date(2026, 9, 14), weight_kg=94.0))
    session.commit()

    session.add(DailyLog(user_id=user.id, date=date(2026, 9, 14), weight_kg=93.0))
    with pytest.raises(IntegrityError):
        session.commit()


def test_the_same_date_is_fine_for_a_different_user(session):
    a = make_user(session, "stibbz")
    b = make_user(session, "user2")
    session.add_all(
        [
            DailyLog(user_id=a.id, date=date(2026, 9, 14), weight_kg=94.0),
            DailyLog(user_id=b.id, date=date(2026, 9, 14), weight_kg=64.0),
        ]
    )
    session.commit()
    assert len(session.scalars(select(DailyLog)).all()) == 2


def test_usernames_are_unique(session):
    make_user(session, "stibbz")
    session.add(User(authentik_username="stibbz"))
    with pytest.raises(IntegrityError):
        session.commit()


# --- storage format -------------------------------------------------------


def test_dates_round_trip_as_iso_text(session, engine):
    """Stored as TEXT per §2's DDL, so plain string comparison sorts correctly."""
    user = make_user(session)
    session.add(DailyLog(user_id=user.id, date=date(2026, 9, 14), weight_kg=94.0))
    session.commit()

    with engine.connect() as conn:
        stored = conn.exec_driver_sql("SELECT date FROM daily_logs").scalar()
    assert stored == "2026-09-14"

    loaded = session.scalars(select(DailyLog)).one()
    assert loaded.date == date(2026, 9, 14)


def test_timestamps_are_set_automatically(session):
    user = make_user(session)
    assert isinstance(user.created_at, datetime)
    assert user.created_at.tzinfo is timezone.utc


def test_user_defaults_match_the_spec(session, engine):
    session.add(User(authentik_username="defaults"))
    session.commit()
    with engine.connect() as conn:
        row = conn.exec_driver_sql(
            "SELECT theme_pref, show_bodyfat FROM users WHERE authentik_username='defaults'"
        ).one()
    assert row == ("system", 1)
