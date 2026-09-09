"""BUILD_SPEC §4, §7 / §11 Phase 5 acceptance -- the auth boundary."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.main import create_app
from app.models import Base, DailyLog, IngestEvent, IngestToken, User

USER_A = "stibbz"
USER_B = "partner"


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "me.db"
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


def as_user(username: str) -> dict[str, str]:
    return {"X-authentik-username": username}


# --- identity -------------------------------------------------------------


def test_a_new_user_is_provisioned_on_first_request(client, sync_session):
    """No manual create step: this sits behind an SSO wall that has already
    decided who may enter."""
    assert sync_session.scalars(select(User)).all() == []

    response = client.get("/api/me", headers=as_user(USER_A))

    assert response.status_code == 200
    assert response.json()["authentik_username"] == USER_A
    assert sync_session.scalars(select(User)).one().authentik_username == USER_A


def test_provisioning_happens_once(client, sync_session):
    client.get("/api/me", headers=as_user(USER_A))
    client.get("/api/me", headers=as_user(USER_A))
    assert len(sync_session.scalars(select(User)).all()) == 1


def test_the_email_header_is_recorded_but_is_not_the_identity_key(client, sync_session):
    client.get(
        "/api/me",
        headers={**as_user(USER_A), "X-authentik-email": "s@draak.org"},
    )
    # Same username, different email -- still one user, identity unchanged.
    client.get(
        "/api/me",
        headers={**as_user(USER_A), "X-authentik-email": "other@draak.org"},
    )

    rows = sync_session.scalars(select(User)).all()
    assert len(rows) == 1
    assert rows[0].email == "s@draak.org"


def test_a_request_with_no_identity_header_is_rejected(client):
    assert client.get("/api/me").status_code == 401


def test_an_empty_identity_header_is_rejected(client):
    assert client.get("/api/me", headers={"X-authentik-username": ""}).status_code == 401


# --- the boundary that matters -------------------------------------------


def test_each_user_sees_only_their_own_identity(client, sync_session):
    """ACCEPTANCE: identity resolves to the correct authentik_username."""
    a = client.get("/api/me", headers=as_user(USER_A)).json()
    b = client.get("/api/me", headers=as_user(USER_B)).json()

    assert a["authentik_username"] == USER_A
    assert b["authentik_username"] == USER_B
    assert a["id"] != b["id"]


def test_no_endpoint_accepts_a_user_id_from_the_client(client, sync_session):
    """A forged header is Traefik's problem; a forged *parameter* would be ours.
    Asking for another id must change nothing about who you are."""
    b = client.get("/api/me", headers=as_user(USER_B)).json()

    response = client.get(f"/api/me?user_id={b['id']}", headers=as_user(USER_A))

    assert response.json()["authentik_username"] == USER_A
    assert response.json()["id"] != b["id"]


def test_one_users_tokens_are_invisible_to_the_other(client, sync_session):
    client.post("/api/me/tokens", json={"label": "A phone"}, headers=as_user(USER_A))

    assert client.get("/api/me/tokens", headers=as_user(USER_B)).json() == []
    assert len(client.get("/api/me/tokens", headers=as_user(USER_A)).json()) == 1


def test_a_user_cannot_revoke_someone_elses_token(client, sync_session):
    created = client.post(
        "/api/me/tokens", json={"label": "A phone"}, headers=as_user(USER_A)
    ).json()
    client.get("/api/me", headers=as_user(USER_B))

    response = client.delete(f"/api/me/tokens/{created['id']}", headers=as_user(USER_B))

    # 404, not 403 -- never confirm that someone else's token id exists.
    assert response.status_code == 404
    sync_session.expire_all()
    assert sync_session.scalars(select(IngestToken)).one().revoked_at is None


def test_a_users_daily_data_is_scoped_to_them(client, sync_session):
    a = client.get("/api/me", headers=as_user(USER_A)).json()
    b = client.get("/api/me", headers=as_user(USER_B)).json()
    sync_session.add(DailyLog(user_id=a["id"], date=date(2026, 9, 14), weight_kg=93.8))
    sync_session.commit()

    status = client.get("/api/me/ingest-status", headers=as_user(USER_B)).json()
    assert status["recent_events"] == []
    assert status["tokens"] == []


# --- tokens ---------------------------------------------------------------


def test_a_created_token_is_shown_once_and_stored_hashed(client, sync_session):
    created = client.post(
        "/api/me/tokens", json={"label": "iPhone"}, headers=as_user(USER_A)
    ).json()

    assert created["token"]
    assert created["label"] == "iPhone"

    stored = sync_session.scalars(select(IngestToken)).one()
    assert stored.token_hash != created["token"]

    # The listing never returns it again.
    listed = client.get("/api/me/tokens", headers=as_user(USER_A)).json()
    assert "token" not in listed[0]


def test_revoking_a_token_is_idempotent(client, sync_session):
    created = client.post("/api/me/tokens", json={}, headers=as_user(USER_A)).json()

    assert client.delete(f"/api/me/tokens/{created['id']}", headers=as_user(USER_A)).status_code == 204
    assert client.delete(f"/api/me/tokens/{created['id']}", headers=as_user(USER_A)).status_code == 204

    sync_session.expire_all()
    assert sync_session.scalars(select(IngestToken)).one().revoked_at is not None


def test_a_new_token_can_be_issued_before_the_old_one_is_retired(client, sync_session):
    """Rotation must not break the phone in the gap between the two steps."""
    first = client.post("/api/me/tokens", json={}, headers=as_user(USER_A)).json()
    second = client.post("/api/me/tokens", json={}, headers=as_user(USER_A)).json()

    assert first["token"] != second["token"]
    assert len(sync_session.scalars(select(IngestToken)).all()) == 2


# --- preferences ----------------------------------------------------------


def test_preferences_round_trip(client):
    response = client.patch(
        "/api/me",
        json={"theme_pref": "dark", "show_bodyfat": False, "display_name": "Stibbz"},
        headers=as_user(USER_A),
    )

    assert response.status_code == 200
    assert response.json()["theme_pref"] == "dark"
    assert response.json()["show_bodyfat"] is False
    assert client.get("/api/me", headers=as_user(USER_A)).json()["display_name"] == "Stibbz"


def test_an_unknown_theme_is_refused(client):
    response = client.patch(
        "/api/me", json={"theme_pref": "neon"}, headers=as_user(USER_A)
    )
    assert response.status_code == 422


def test_defaults_match_the_spec(client):
    me = client.get("/api/me", headers=as_user(USER_A)).json()
    assert me["theme_pref"] == "system"
    assert me["show_bodyfat"] is True
    assert me["active_goal"] is None


# --- staleness ------------------------------------------------------------


def test_a_user_who_has_never_ingested_reads_as_stale(client):
    status = client.get("/api/me/ingest-status", headers=as_user(USER_A)).json()
    assert status["stale"] is True
    assert status["last_success_at"] is None
    assert status["stale_after_hours"] == 48


def test_a_recent_push_clears_the_stale_flag(client, sync_session):
    from app.deps import hash_token

    me = client.get("/api/me", headers=as_user(USER_A)).json()
    raw = "test-token-value"
    sync_session.add(IngestToken(user_id=me["id"], token_hash=hash_token(raw)))
    sync_session.commit()

    today = datetime.now(timezone.utc).date()
    client.post(
        "/api/ingest",
        json={"date": today.isoformat(), "weight": 93.8},
        headers={"Authorization": f"Bearer {raw}"},
    )

    status = client.get("/api/me/ingest-status", headers=as_user(USER_A)).json()
    assert status["stale"] is False
    assert status["hours_since_success"] < 1
    assert len(status["recent_events"]) == 1


def test_a_push_that_went_quiet_reads_as_stale_again(client, sync_session):
    """Phase 10's check, without waiting two days for it.

    The window is what the banner keys on, and the failure it exists to catch is
    a phone that pushed happily for months and then stopped -- a revoked token, a
    Shortcut someone deleted. `last_success_at` staying populated is exactly why
    a "have we ever had data" test would not catch it.
    """
    me = client.get("/api/me", headers=as_user(USER_A)).json()
    sync_session.add(
        IngestEvent(
            user_id=me["id"],
            received_at=datetime.now(timezone.utc) - timedelta(hours=50),
            status="ok",
            http_status=200,
        )
    )
    sync_session.commit()

    status = client.get("/api/me/ingest-status", headers=as_user(USER_A)).json()
    assert status["last_success_at"] is not None
    assert status["hours_since_success"] > 48
    assert status["stale"] is True


# --- the placeholder ------------------------------------------------------


def test_the_root_serves_a_placeholder_until_the_frontend_exists(client):
    """A bare JSON 404 at / looks like a broken deployment rather than an
    unfinished one."""
    response = client.get("/", headers=as_user(USER_A))
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
