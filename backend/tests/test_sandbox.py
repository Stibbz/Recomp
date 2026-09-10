"""The test-data switch (development aid, behind SANDBOX_ENABLED).

What matters here is not that a second dataset exists -- it is that the two
cannot bleed into each other, and that the switch cannot strand you. Work done
in test mode must be invisible to the real account and survive nothing when you
switch back, ingest must keep writing real rows while the toggle is on, and the
control must answer from either side.

The dataset itself is seeded out of band and there is no endpoint that builds
or destroys it, so nothing here tests one.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.deps import hash_token
from app.main import create_app
from app.models import Base, DailyLog, Goal, IngestToken, User

USER = "stibbz"

REAL_START = date(2026, 2, 1)
TEST_START = date(2026, 3, 10)


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "sandbox.db"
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


def build_client(db_file, tmp_path, monkeypatch, *, enabled: str = "true"):
    path, _ = db_file
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("SANDBOX_ENABLED", enabled)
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
    return app


@pytest.fixture
def client(db_file, tmp_path, monkeypatch):
    with TestClient(build_client(db_file, tmp_path, monkeypatch)) as c:
        yield c
    get_settings.cache_clear()


def as_user(username: str = USER) -> dict[str, str]:
    return {"X-authentik-username": username}


def seed_real(sync_session: Session, client: TestClient) -> User:
    """A real account with a plan and a fortnight of weigh-ins behind it."""
    client.get("/api/me", headers=as_user())
    user = sync_session.scalar(select(User).where(User.authentik_username == USER))

    sync_session.add(
        Goal(
            user_id=user.id,
            name="Real plan",
            start_date=REAL_START,
            start_weight_kg=100.0,
            target_weight_kg=90.0,
            target_date=date(2026, 8, 1),
        )
    )
    for offset in range(14):
        sync_session.add(
            DailyLog(
                user_id=user.id,
                date=REAL_START + timedelta(days=offset),
                weight_kg=100.0 - offset * 0.05,
                calories=2200.0,
            )
        )
    sync_session.commit()
    sync_session.refresh(user)
    return user


def seed_test_set(sync_session: Session, owner: User) -> User:
    """The shadow and its dataset, made the way the one-off seeding makes it."""
    shadow = User(
        authentik_username=f"{owner.authentik_username}#sandbox",
        sandbox_of_user_id=owner.id,
    )
    sync_session.add(shadow)
    sync_session.commit()
    sync_session.refresh(shadow)

    for offset in range(52):
        sync_session.add(
            DailyLog(
                user_id=shadow.id,
                date=TEST_START + timedelta(days=offset),
                weight_kg=95.0 - offset * 0.05,
                calories=2000.0,
            )
        )
    sync_session.commit()
    return shadow


def toggle(client: TestClient, enabled: bool):
    return client.post("/api/me/sandbox", json={"enabled": enabled}, headers=as_user())


# --- the switch -----------------------------------------------------------


def test_the_switch_is_absent_unless_the_gate_is_open(db_file, tmp_path, monkeypatch):
    """A development aid is not a feature. With the flag off the route 404s --
    not 403, which would confirm it exists."""
    app = build_client(db_file, tmp_path, monkeypatch, enabled="false")
    with TestClient(app) as c:
        assert (
            c.post(
                "/api/me/sandbox", json={"enabled": True}, headers=as_user()
            ).status_code
            == 404
        )
        assert c.get("/api/me", headers=as_user()).json()["sandbox_available"] is False
    get_settings.cache_clear()


def test_closing_the_gate_returns_a_toggled_account_to_real_data(
    client, sync_session, monkeypatch
):
    """The flag outlives the config that created it. Someone left in test mode
    with no way to switch off would see a stranger's app and no way back."""
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)
    toggle(client, True)

    monkeypatch.setenv("SANDBOX_ENABLED", "false")
    get_settings.cache_clear()

    body = client.get("/api/me", headers=as_user()).json()
    assert body["sandbox_active"] is False
    assert body["authentik_username"] == USER

    sync_session.expire_all()
    assert sync_session.get(User, user.id).sandbox_active is False


def test_the_toggle_answers_from_either_side(client, sync_session):
    """A switch reachable only from the side you are already on is a trap."""
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)

    assert toggle(client, True).json()["sandbox_active"] is True
    assert toggle(client, False).json()["sandbox_active"] is False


def test_the_toggle_answers_with_the_dataset_it_switched_to(client, sync_session):
    """The response is what the screens redraw from, so it has to describe the
    side the switch landed on -- not the side it was thrown from."""
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)

    body = toggle(client, True).json()
    assert body["sandbox_active"] is True
    assert body["active_goal"] is None  # the test set has no plan yet

    body = toggle(client, False).json()
    assert body["active_goal"]["name"] == "Real plan"


# --- isolation ------------------------------------------------------------


def test_each_side_serves_only_its_own_days(client, sync_session):
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)

    real = client.get("/api/daily", headers=as_user()).json()
    assert len(real) == 14

    toggle(client, True)
    testing = client.get("/api/daily", headers=as_user()).json()
    assert len(testing) == 52
    assert min(row["date"] for row in testing) == TEST_START.isoformat()

    toggle(client, False)
    assert len(client.get("/api/daily", headers=as_user()).json()) == 14


def test_replacing_the_plan_in_test_mode_leaves_the_real_one_standing(
    client, sync_session
):
    """The scenario the switch exists for: throw the plan away, invent a
    fictional one, switch back, find the real plan exactly where it was.

    Nothing in `goals.py` knows about any of this -- the plans are separated by
    the same `user_id` scoping that separates two people, and the unique index
    on one active goal per user is per user, so both can be active at once.
    """
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)
    real_goal = client.get("/api/goals", headers=as_user()).json()[0]

    toggle(client, True)
    for goal in client.get("/api/goals", headers=as_user()).json():
        client.delete(f"/api/goals/{goal['id']}", headers=as_user())
    client.post(
        "/api/goals",
        json={
            "name": "Fictional",
            "start_date": TEST_START.isoformat(),
            "start_weight_kg": 95.0,
            "target_weight_kg": 88.0,
            "target_date": "2026-05-01",
        },
        headers=as_user(),
    )
    invented = client.get("/api/goals", headers=as_user()).json()
    assert [g["name"] for g in invented] == ["Fictional"]

    toggle(client, False)
    restored = client.get("/api/goals", headers=as_user()).json()
    assert [g["id"] for g in restored] == [real_goal["id"]]
    assert restored[0]["name"] == "Real plan"
    assert restored[0]["start_date"] == REAL_START.isoformat()

    sync_session.expire_all()
    assert sync_session.get(Goal, real_goal["id"]).user_id == user.id


def test_editing_a_day_in_test_mode_never_reaches_the_real_row(client, sync_session):
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)
    overlap = TEST_START + timedelta(days=1)
    sync_session.add(
        DailyLog(user_id=user.id, date=overlap, weight_kg=99.0, calories=2100.0)
    )
    sync_session.commit()

    toggle(client, True)
    client.patch(
        f"/api/daily/{overlap.isoformat()}/flags",
        json={"weight_excluded": True},
        headers=as_user(),
    )

    toggle(client, False)
    real = next(
        row
        for row in client.get("/api/daily", headers=as_user()).json()
        if row["date"] == overlap.isoformat()
    )
    assert real["weight_excluded"] is False


def test_ingest_writes_real_rows_while_the_toggle_is_on(client, sync_session):
    """The phone is not part of the experiment. It carries a token, not a
    session, and a day logged during a test run is still a real day."""
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)
    raw = "tok-for-ingest"
    sync_session.add(IngestToken(user_id=user.id, token_hash=hash_token(raw)))
    sync_session.commit()

    toggle(client, True)

    # Dated relative to the clock: the endpoint rejects payloads dated
    # implausibly far out, and a literal would roll past that bound.
    day = date.today() - timedelta(days=1)
    response = client.post(
        "/api/ingest",
        json={"date": day.isoformat(), "weight": 91.5, "energy": 2100},
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert response.status_code == 200

    rows = sync_session.scalars(select(DailyLog).where(DailyLog.date == day)).all()
    assert [row.user_id for row in rows] == [user.id]


def test_the_phone_routes_describe_the_real_account_in_either_mode(
    client, sync_session
):
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)
    sync_session.add(
        IngestToken(user_id=user.id, token_hash=hash_token("tok"), label="iPhone")
    )
    sync_session.commit()

    toggle(client, True)
    tokens = client.get("/api/me/tokens", headers=as_user()).json()
    assert [t["label"] for t in tokens] == ["iPhone"]


def test_a_username_carrying_the_shadow_suffix_is_refused(client, sync_session):
    """The shadow's identity key is the real one plus the suffix, so a header
    carrying `#` would otherwise resolve a lookup straight onto the test
    dataset -- or collide with it on auto-provision. Authentik does not issue
    such a username; the check is what keeps that a fact rather than a hope."""
    user = seed_real(sync_session, client)
    seed_test_set(sync_session, user)

    assert client.get("/api/me", headers=as_user(f"{USER}#sandbox")).status_code == 401
    assert client.get("/api/daily", headers=as_user("someone#else")).status_code == 401
