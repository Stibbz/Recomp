"""BUILD_SPEC §5.2-§5.4 / §11 Phase 3 and Phase 4 acceptance."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.deps import hash_token
from app.main import create_app
from app.models import Base, IngestEvent, IngestToken, User, utcnow
from app.routers.ingest import MAX_INGEST_BYTES

TODAY = datetime.now(timezone.utc).date()


def day_payload(offset: int = 0, weight: float | None = 93.8, energy=2130, **extra):
    """One day in the shape the iOS Shortcut posts. Dates are relative to today
    because the endpoint rejects payloads dated implausibly far out."""
    body = {"date": (TODAY - timedelta(days=offset)).isoformat(), **extra}
    if weight is not None:
        body["weight"] = weight
    if energy is not None:
        body["energy"] = energy
    return body


PAYLOAD = day_payload()


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "ingest.db"
    sync = create_engine(f"sqlite:///{path}", future=True)
    event.listen(sync, "connect", _apply_pragmas)
    Base.metadata.create_all(sync)
    yield path, sync
    sync.dispose()


@pytest.fixture
def sync_session(db_file):
    _, sync = db_file
    with Session(sync) as s:
        yield s


@pytest.fixture
def client(db_file, tmp_path, monkeypatch):
    path, _ = db_file
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    monkeypatch.setenv("STATIC_ROOT", str(tmp_path / "static"))
    get_settings.cache_clear()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", future=True)
    event.listen(engine.sync_engine, "connect", _apply_pragmas)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with maker() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = override
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def issue_token(session: Session, username: str = "stibbz") -> str:
    user = session.scalar(select(User).where(User.authentik_username == username))
    if user is None:
        user = User(authentik_username=username)
        session.add(user)
        session.commit()
    raw = secrets.token_urlsafe(32)
    session.add(IngestToken(user_id=user.id, token_hash=hash_token(raw)))
    session.commit()
    return raw


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- acceptance -----------------------------------------------------------


def test_valid_token_returns_200_and_writes_a_row(client, sync_session):
    """ACCEPTANCE: curl with a valid token -> 200 and a row."""
    token = issue_token(sync_session)

    response = client.post("/api/ingest", json=PAYLOAD, headers=auth(token))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "received"
    assert body["days_written"] == 1
    assert body["errors"] == []

    events = sync_session.scalars(select(IngestEvent)).all()
    assert len(events) == 1
    assert events[0].status == "ok"
    assert events[0].http_status == 200
    assert events[0].user_id is not None
    assert events[0].payload_bytes > 0
    assert TODAY.isoformat() in events[0].dates_written


def test_the_day_reaches_daily_logs(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    client.post("/api/ingest", json=PAYLOAD, headers=auth(token))

    row = sync_session.scalars(select(DailyLog)).one()
    assert row.date == TODAY
    assert row.weight_kg == 93.8
    assert row.calories == 2130
    assert row.weight_source == "ingest"
    assert row.calories_source == "ingest"


def test_invalid_token_returns_401_and_logs_with_a_null_user(client, sync_session):
    """ACCEPTANCE: invalid token -> 401 and an auth_error row with user_id null."""
    issue_token(sync_session)

    response = client.post("/api/ingest", json=PAYLOAD, headers=auth("not-a-token"))

    assert response.status_code == 401
    event_row = sync_session.scalars(select(IngestEvent)).one()
    assert event_row.status == "auth_error"
    assert event_row.http_status == 401
    assert event_row.user_id is None


# --- token handling -------------------------------------------------------


def test_revoked_token_is_rejected(client, sync_session):
    """Revocation must actually take effect -- this is the safety net behind
    'the phone is still pushing with a token I retired'."""
    token = issue_token(sync_session)
    row = sync_session.scalars(select(IngestToken)).one()
    row.revoked_at = utcnow()
    sync_session.commit()

    assert client.post("/api/ingest", json=PAYLOAD, headers=auth(token)).status_code == 401


def test_missing_and_malformed_authorization_are_rejected(client, sync_session):
    issue_token(sync_session)
    assert client.post("/api/ingest", json=PAYLOAD).status_code == 401
    assert client.post(
        "/api/ingest", json=PAYLOAD, headers={"Authorization": "Basic abc"}
    ).status_code == 401
    assert client.post(
        "/api/ingest", json=PAYLOAD, headers={"Authorization": "Bearer "}
    ).status_code == 401


def test_tokens_are_never_stored_in_the_clear(client, sync_session):
    token = issue_token(sync_session)
    row = sync_session.scalars(select(IngestToken)).one()
    assert row.token_hash != token
    assert row.token_hash == hash_token(token)
    assert len(row.token_hash) == 64


def test_last_used_at_is_recorded(client, sync_session):
    """The cheapest possible ingest-health indicator (§5.5)."""
    token = issue_token(sync_session)
    assert sync_session.scalars(select(IngestToken)).one().last_used_at is None

    client.post("/api/ingest", json=PAYLOAD, headers=auth(token))

    sync_session.expire_all()
    assert sync_session.scalars(select(IngestToken)).one().last_used_at is not None


def test_one_users_token_never_resolves_to_the_other(client, sync_session):
    a = issue_token(sync_session, "stibbz")
    issue_token(sync_session, "user2")

    client.post("/api/ingest", json=PAYLOAD, headers=auth(a))

    user_a = sync_session.scalar(select(User).where(User.authentik_username == "stibbz"))
    assert sync_session.scalars(select(IngestEvent)).one().user_id == user_a.id


# --- body handling --------------------------------------------------------


def test_the_body_is_stored_verbatim(client, sync_session):
    """Treat the first real payload as the spec -- so store it byte-for-byte."""
    token = issue_token(sync_session)
    body = '{"weird": "shape", "unicode": "kJ \\u2192 kcal"}'

    client.post(
        "/api/ingest",
        content=body,
        headers={**auth(token), "Content-Type": "application/json"},
    )

    assert sync_session.scalars(select(IngestEvent)).one().raw_payload == body


def test_non_json_bodies_are_rejected_but_kept_for_reading(client, sync_session):
    """A Shortcut misconfigured to send form data must fail clearly, and the
    body has to survive so the mistake is diagnosable."""
    token = issue_token(sync_session)

    response = client.post("/api/ingest", content="not json at all", headers=auth(token))

    assert response.status_code == 400
    row = sync_session.scalars(select(IngestEvent)).one()
    assert row.status == "parse_error"
    assert row.raw_payload == "not json at all"
    assert "valid JSON" in row.parse_error


def test_oversized_payloads_are_rejected_without_being_stored(client, sync_session):
    token = issue_token(sync_session)
    response = client.post(
        "/api/ingest", content="x" * (MAX_INGEST_BYTES + 1), headers=auth(token)
    )

    assert response.status_code == 413
    row = sync_session.scalars(select(IngestEvent)).one()
    assert row.status == "validation_error"
    assert row.raw_payload is None


def test_unauthenticated_bodies_are_truncated_before_storage(client, sync_session):
    """An open write endpoint for anyone who can reach /api/ingest would be a
    poor trade for debuggability."""
    from app.routers.ingest import AUTH_ERROR_PAYLOAD_CHARS

    client.post("/api/ingest", content="y" * 50_000, headers=auth("bad"))

    row = sync_session.scalars(select(IngestEvent)).one()
    assert len(row.raw_payload) == AUTH_ERROR_PAYLOAD_CHARS
    assert row.payload_bytes == 50_000


# --- retention ------------------------------------------------------------


def test_only_the_most_recent_payloads_are_retained(client, sync_session):
    """Enough to debug a regression, not an unbounded log of health data."""
    token = issue_token(sync_session)
    retention = get_settings().ingest_raw_retention

    for i in range(retention + 5):
        client.post("/api/ingest", json=day_payload(offset=i), headers=auth(token))

    rows = sync_session.scalars(
        select(IngestEvent).order_by(IngestEvent.received_at)
    ).all()
    assert len(rows) == retention + 5, "event history is kept, only bodies are pruned"
    assert sum(1 for r in rows if r.raw_payload is not None) == retention
    # The survivors are the newest ones.
    assert all(r.raw_payload is None for r in rows[:5])
    assert all(r.raw_payload is not None for r in rows[5:])


def test_failed_payloads_are_never_pruned(client, sync_session):
    """Every non-ok payload is retained -- those are the ones worth reading."""
    token = issue_token(sync_session)
    client.post("/api/ingest", content="broken", headers=auth("bad"))

    for i in range(get_settings().ingest_raw_retention + 3):
        client.post("/api/ingest", json=day_payload(offset=i), headers=auth(token))

    failed = sync_session.scalars(
        select(IngestEvent).where(IngestEvent.status == "auth_error")
    ).one()
    assert failed.raw_payload == "broken"


def test_pruning_does_not_touch_the_other_user(client, sync_session):
    a = issue_token(sync_session, "stibbz")
    b = issue_token(sync_session, "user2")
    client.post("/api/ingest", json=day_payload(), headers=auth(b))

    for i in range(get_settings().ingest_raw_retention + 3):
        client.post("/api/ingest", json=day_payload(offset=i), headers=auth(a))

    user_b = sync_session.scalar(select(User).where(User.authentik_username == "user2"))
    row = sync_session.scalars(
        select(IngestEvent).where(IngestEvent.user_id == user_b.id)
    ).one()
    assert row.raw_payload is not None


# --- §5.4 upsert / Phase 4 acceptance -------------------------------------


def test_replaying_a_payload_is_idempotent(client, sync_session):
    """ACCEPTANCE: the same payload twice produces identical rows, no duplicates.

    Personal Automations can fire twice; this is what makes that harmless."""
    from app.models import DailyLog

    token = issue_token(sync_session)
    client.post("/api/ingest", json=PAYLOAD, headers=auth(token))
    client.post("/api/ingest", json=PAYLOAD, headers=auth(token))

    rows = sync_session.scalars(select(DailyLog)).all()
    assert len(rows) == 1
    assert rows[0].weight_kg == 93.8
    assert rows[0].calories == 2130


def test_a_weight_only_payload_leaves_existing_calories_intact(client, sync_session):
    """ACCEPTANCE, and the single most likely regression in the whole build.

    The morning weigh-in arrives hours before the day's food is logged. Without
    the COALESCE, the 07:00 push would blank yesterday's calorie total, the day
    would drop out of n_complete, the week would fall to 'low' confidence, and
    it would vanish from the TDEE average with nothing reporting it."""
    from app.models import DailyLog

    token = issue_token(sync_session)
    client.post("/api/ingest", json=day_payload(), headers=auth(token))

    response = client.post(
        "/api/ingest", json=day_payload(energy=None), headers=auth(token)
    )
    assert response.status_code == 200

    sync_session.expire_all()
    row = sync_session.scalars(select(DailyLog)).one()
    assert row.calories == 2130, "the calorie figure must survive a weight-only push"
    assert row.weight_kg == 93.8


def test_a_calories_only_payload_leaves_existing_weight_intact(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    client.post("/api/ingest", json=day_payload(), headers=auth(token))
    client.post("/api/ingest", json=day_payload(weight=None), headers=auth(token))

    sync_session.expire_all()
    row = sync_session.scalars(select(DailyLog)).one()
    assert row.weight_kg == 93.8
    assert row.calories == 2130


def test_a_later_ingest_updates_a_value_it_owns(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    client.post("/api/ingest", json=day_payload(weight=93.8), headers=auth(token))
    client.post("/api/ingest", json=day_payload(weight=93.2), headers=auth(token))

    sync_session.expire_all()
    assert sync_session.scalars(select(DailyLog)).one().weight_kg == 93.2


def test_a_manually_entered_value_is_never_overwritten_by_ingest(client, sync_session):
    """If someone corrected a bad scale reading in the UI, a later push must not
    quietly undo the correction."""
    from app.models import DailyLog

    token = issue_token(sync_session)
    sync_session.add(
        DailyLog(
            user_id=sync_session.scalar(select(User)).id,
            date=TODAY,
            weight_kg=90.0,
            weight_source="manual",
        )
    )
    sync_session.commit()

    client.post("/api/ingest", json=day_payload(weight=93.8), headers=auth(token))

    sync_session.expire_all()
    row = sync_session.scalars(select(DailyLog)).one()
    assert row.weight_kg == 90.0
    assert row.weight_source == "manual"
    # The field nobody claimed manually still fills in.
    assert row.calories == 2130
    assert row.calories_source == "ingest"


def test_a_multi_day_payload_writes_every_day(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    response = client.post(
        "/api/ingest",
        json=[day_payload(offset=0), day_payload(offset=1), day_payload(offset=2)],
        headers=auth(token),
    )

    assert response.json()["days_written"] == 3
    assert len(sync_session.scalars(select(DailyLog)).all()) == 3


def test_a_partially_bad_payload_keeps_its_good_days_and_says_so(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    response = client.post(
        "/api/ingest",
        json=[day_payload(offset=0), {"date": "nonsense", "weight": 93.0}],
        headers=auth(token),
    )

    assert response.status_code == 200
    assert response.json()["days_written"] == 1
    assert len(sync_session.scalars(select(DailyLog)).all()) == 1

    event_row = sync_session.scalars(select(IngestEvent)).one()
    assert event_row.status == "validation_error"
    assert "not a recognisable date" in event_row.parse_error


# --- the rolling week window ----------------------------------------------


def week_samples(weights: dict[int, float] | None = None, energy: dict[int, list] | None = None):
    """Raw Health samples for a trailing week, as the Shortcut sends them."""
    body = {
        "weight_values": [],
        "weight_dates": [],
        "energy_values": [],
        "energy_dates": [],
    }
    for offset, value in (weights or {}).items():
        day = TODAY - timedelta(days=offset)
        body["weight_values"].append(value)
        body["weight_dates"].append(f"{day.isoformat()} 07:12:00")
    for offset, meals in (energy or {}).items():
        day = TODAY - timedelta(days=offset)
        for meal in meals:
            body["energy_values"].append(meal)
            body["energy_dates"].append(f"{day.isoformat()} 13:00:00")
    return body


def test_a_week_of_samples_writes_a_week_of_days(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    payload = week_samples(
        weights={n: 93.8 - n * 0.1 for n in range(7)},
        energy={n: [800, 700, 630] for n in range(7)},
    )

    response = client.post("/api/ingest", json=payload, headers=auth(token))

    assert response.status_code == 200
    assert response.json()["days_written"] == 7
    rows = sync_session.scalars(select(DailyLog)).all()
    assert len(rows) == 7
    assert all(r.calories == 2130 for r in rows)


def test_a_retroactive_edit_reaches_an_earlier_day(client, sync_session):
    """The reason the window is a week rather than a day.

    Health is the source of truth: adding a forgotten meal to a day two days back
    must land on that day the next time the Shortcut runs."""
    from app.models import DailyLog

    token = issue_token(sync_session)
    two_days_ago = TODAY - timedelta(days=2)

    client.post(
        "/api/ingest",
        json=week_samples(energy={2: [800, 700]}),
        headers=auth(token),
    )
    sync_session.expire_all()
    first = sync_session.scalars(
        select(DailyLog).where(DailyLog.date == two_days_ago)
    ).one()
    assert first.calories == 1500

    # A forgotten 630 kcal meal is added in Yazio, so Health's total changes.
    client.post(
        "/api/ingest",
        json=week_samples(energy={2: [800, 700, 630]}),
        headers=auth(token),
    )

    sync_session.expire_all()
    corrected = sync_session.scalars(
        select(DailyLog).where(DailyLog.date == two_days_ago)
    ).one()
    assert corrected.calories == 2130
    assert len(sync_session.scalars(select(DailyLog)).all()) == 1


def test_re_pushing_an_unchanged_week_changes_nothing(client, sync_session):
    from app.models import DailyLog

    token = issue_token(sync_session)
    payload = week_samples(
        weights={n: 93.8 for n in range(7)}, energy={n: [2130] for n in range(7)}
    )

    client.post("/api/ingest", json=payload, headers=auth(token))
    client.post("/api/ingest", json=payload, headers=auth(token))

    rows = sync_session.scalars(select(DailyLog)).all()
    assert len(rows) == 7


def test_a_manual_correction_survives_the_nightly_week_push(client, sync_session):
    """Without this, every manual fix would be silently undone the next night --
    which only became a daily risk once the window covers a whole week."""
    from app.models import DailyLog

    token = issue_token(sync_session)
    yesterday = TODAY - timedelta(days=1)
    sync_session.add(
        DailyLog(
            user_id=sync_session.scalar(select(User)).id,
            date=yesterday,
            weight_kg=91.0,
            weight_source="manual",
        )
    )
    sync_session.commit()

    client.post(
        "/api/ingest",
        json=week_samples(weights={1: 93.8}, energy={1: [2130]}),
        headers=auth(token),
    )

    sync_session.expire_all()
    row = sync_session.scalars(
        select(DailyLog).where(DailyLog.date == yesterday)
    ).one()
    assert row.weight_kg == 91.0
    assert row.calories == 2130


def test_a_quiet_week_is_not_reported_as_a_failure(client, sync_session):
    """A phone with nothing new to say still needs an 'ok' row, or the staleness
    banner cannot tell silence from breakage."""
    token = issue_token(sync_session)

    response = client.post("/api/ingest", json=week_samples(), headers=auth(token))

    assert response.status_code == 200
    assert response.json()["days_written"] == 0
    assert sync_session.scalars(select(IngestEvent)).one().status == "ok"


def test_one_users_data_never_lands_on_the_other(client, sync_session):
    from app.models import DailyLog

    a = issue_token(sync_session, "stibbz")
    b = issue_token(sync_session, "user2")

    client.post("/api/ingest", json=day_payload(weight=93.8), headers=auth(a))
    client.post("/api/ingest", json=day_payload(weight=64.2), headers=auth(b))

    rows = {r.weight_kg: r.user_id for r in sync_session.scalars(select(DailyLog))}
    assert len(rows) == 2
    assert rows[93.8] != rows[64.2]


# --- the metric-named shape ----------------------------------------------


def metric_payload(name, values, dates=None, **extra):
    """One Health quantity, in the shape the generic Shortcut posts. The field
    names never change with the metric -- that is the entire point of it."""
    stamp = f"{TODAY.isoformat()} 12:00:00"
    return {
        "metric": name,
        "values": values,
        "dates": dates or [stamp] * len(values),
        **extra,
    }


def test_a_macro_reaches_daily_metrics(client, sync_session):
    from app.models import DailyMetric

    token = issue_token(sync_session)

    response = client.post(
        "/api/ingest",
        json=metric_payload("Dietary Carbohydrates", [42, 31.5], unit="g"),
        headers=auth(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["days_written"] == 0, "nothing derives from carbs yet"
    assert body["metrics_written"] == 1
    assert body["metrics"] == ["carbohydrates"]

    row = sync_session.scalars(select(DailyMetric)).one()
    assert row.date == TODAY
    assert row.metric == "carbohydrates"
    assert row.value == 73.5
    assert row.unit == "g"
    assert row.source == "ingest"


def test_a_macro_push_is_idempotent(client, sync_session):
    from app.models import DailyMetric

    token = issue_token(sync_session)
    payload = metric_payload("protein", [180])

    client.post("/api/ingest", json=payload, headers=auth(token))
    client.post("/api/ingest", json=payload, headers=auth(token))

    row = sync_session.scalars(select(DailyMetric)).one()
    assert row.value == 180


def test_a_manual_metric_value_survives_a_later_ingest(client, sync_session):
    """Nothing writes these by hand yet. When something does, an ingest that
    silently reverted the correction would be found months later, if at all."""
    from app.models import DailyMetric

    token = issue_token(sync_session)
    client.post("/api/ingest", json=metric_payload("protein", [180]), headers=auth(token))

    row = sync_session.scalars(select(DailyMetric)).one()
    row.value = 210.0
    row.source = "manual"
    sync_session.commit()

    client.post("/api/ingest", json=metric_payload("protein", [180]), headers=auth(token))

    sync_session.expire_all()
    row = sync_session.scalars(select(DailyMetric)).one()
    assert row.value == 210.0
    assert row.source == "manual"


def test_weight_by_metric_name_still_reaches_daily_logs(client, sync_session):
    """The generic Shortcut has to replace the old one outright, not sit
    alongside it."""
    from app.models import DailyLog, DailyMetric

    token = issue_token(sync_session)
    client.post(
        "/api/ingest",
        json=metric_payload("Body Mass", [93.8], unit="kg"),
        headers=auth(token),
    )

    row = sync_session.scalars(select(DailyLog)).one()
    assert row.weight_kg == 93.8
    assert row.weight_source == "ingest"
    assert sync_session.scalars(select(DailyMetric)).all() == []


def test_an_unknown_metric_is_400_and_leaves_a_parse_error_row(client, sync_session):
    token = issue_token(sync_session)

    response = client.post(
        "/api/ingest", json=metric_payload("dietary_unobtainium", [1]), headers=auth(token)
    )

    assert response.status_code == 400
    event = sync_session.scalars(select(IngestEvent)).one()
    assert event.status == "parse_error"
    assert "not one of" in event.parse_error


def test_one_users_macros_never_land_on_the_other(client, sync_session):
    from app.models import DailyMetric

    a = issue_token(sync_session, "stibbz")
    b = issue_token(sync_session, "user2")

    client.post("/api/ingest", json=metric_payload("protein", [180]), headers=auth(a))
    client.post("/api/ingest", json=metric_payload("protein", [95]), headers=auth(b))

    rows = {r.value: r.user_id for r in sync_session.scalars(select(DailyMetric))}
    assert len(rows) == 2
    assert rows[180] != rows[95]
