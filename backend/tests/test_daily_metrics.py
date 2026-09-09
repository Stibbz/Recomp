"""BUILD_SPEC §7 -- daily_logs CRUD, paste import, and the TDEE endpoint."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.main import create_app
from app.models import Base, DailyLog, User

USER_A = "stibbz"
USER_B = "partner"
MONDAY = date(2026, 9, 14)


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "daily.db"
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


def as_user(username: str = USER_A) -> dict[str, str]:
    return {"X-authentik-username": username}


def seed_week(client, week: int, *, weight: float, calories: float, days: int = 7):
    """A full week of complete days, written through the manual endpoint."""
    monday = MONDAY + timedelta(days=7 * week)
    for offset in range(days):
        client.post(
            "/api/daily",
            json={
                "date": (monday + timedelta(days=offset)).isoformat(),
                "weight_kg": weight,
                "calories": calories,
            },
            headers=as_user(),
        )


# --- CRUD -----------------------------------------------------------------


def test_a_manual_write_round_trips(client):
    response = client.post(
        "/api/daily",
        json={"date": "2026-09-14", "weight_kg": 93.8, "calories": 2130},
        headers=as_user(),
    )
    assert response.status_code == 200
    assert response.json()["weight_source"] == "manual"

    rows = client.get("/api/daily", headers=as_user()).json()
    assert len(rows) == 1
    assert rows[0]["weight_kg"] == 93.8


def test_a_manual_write_can_clear_a_field(client):
    """The reason manual writes are a separate code path from ingest: an
    explicit null has to mean "remove this", which COALESCE would swallow."""
    client.post(
        "/api/daily",
        json={"date": "2026-09-14", "weight_kg": 93.8, "calories": 2130},
        headers=as_user(),
    )
    client.post(
        "/api/daily",
        json={"date": "2026-09-14", "calories": None},
        headers=as_user(),
    )

    row = client.get("/api/daily", headers=as_user()).json()[0]
    assert row["calories"] is None
    assert row["weight_kg"] == 93.8, "an untouched field must be left alone"


def test_omitting_a_field_leaves_it_untouched(client):
    client.post(
        "/api/daily",
        json={"date": "2026-09-14", "weight_kg": 93.8, "calories": 2130},
        headers=as_user(),
    )
    client.post("/api/daily", json={"date": "2026-09-14", "weight_kg": 93.2}, headers=as_user())

    row = client.get("/api/daily", headers=as_user()).json()[0]
    assert row["weight_kg"] == 93.2
    assert row["calories"] == 2130


def test_the_date_range_filter(client):
    for offset in range(5):
        client.post(
            "/api/daily",
            json={"date": (MONDAY + timedelta(days=offset)).isoformat(), "weight_kg": 93.0},
            headers=as_user(),
        )

    rows = client.get(
        "/api/daily",
        params={"from_": "2026-09-15", "to": "2026-09-16"},
        headers=as_user(),
    ).json()
    assert [r["date"] for r in rows] == ["2026-09-15", "2026-09-16"]


def test_delete_removes_a_day(client):
    client.post("/api/daily", json={"date": "2026-09-14", "weight_kg": 93.8}, headers=as_user())

    assert client.delete("/api/daily/2026-09-14", headers=as_user()).status_code == 204
    assert client.get("/api/daily", headers=as_user()).json() == []
    assert client.delete("/api/daily/2026-09-14", headers=as_user()).status_code == 404


def test_one_user_never_sees_or_deletes_the_others_days(client, sync_session):
    client.post("/api/daily", json={"date": "2026-09-14", "weight_kg": 93.8}, headers=as_user(USER_A))

    assert client.get("/api/daily", headers=as_user(USER_B)).json() == []
    assert client.delete("/api/daily/2026-09-14", headers=as_user(USER_B)).status_code == 404
    assert len(sync_session.scalars(select(DailyLog)).all()) == 1


# --- paste import ---------------------------------------------------------


def test_paste_import_accepts_a_pasted_block(client):
    pasted = """date,weight,calories
2026-09-14,93.8,2130
2026-09-15,93.6,2210
2026-09-16,93.5,1980"""

    response = client.post(
        "/api/daily/import",
        content=pasted,
        headers={**as_user(), "Content-Type": "text/plain"},
    )

    assert response.status_code == 200
    assert response.json()["days_written"] == 3
    assert client.get("/api/daily", headers=as_user()).json()[0]["weight_source"] == "import"


def test_paste_import_tolerates_semicolons_and_day_first_dates(client):
    """A spreadsheet exported in a Dutch locale gives both."""
    response = client.post(
        "/api/daily/import",
        content="14-09-2026;93,8;2130",
        headers={**as_user(), "Content-Type": "text/plain"},
    )

    assert response.json()["dates"] == ["2026-09-14"]
    assert client.get("/api/daily", headers=as_user()).json()[0]["weight_kg"] == 93.8


def test_paste_import_reports_bad_lines_and_keeps_the_good_ones(client):
    response = client.post(
        "/api/daily/import",
        content="2026-09-14,93.8,2130\nlast tuesday,93.6,2200\n2026-09-16,93.5,1980",
        headers={**as_user(), "Content-Type": "text/plain"},
    )

    body = response.json()
    assert body["days_written"] == 2
    assert len(body["errors"]) == 1
    assert "line 2" in body["errors"][0]


def test_an_import_does_not_pin_the_day_against_later_ingest(client, sync_session):
    """Imported rows are backfill, not corrections -- Health stays the source of
    truth, so a later push must still be able to update them."""
    client.post(
        "/api/daily/import",
        content="2026-09-14,93.8,2130",
        headers={**as_user(), "Content-Type": "text/plain"},
    )
    row = client.get("/api/daily", headers=as_user()).json()[0]
    assert row["weight_source"] == "import"
    assert row["weight_source"] != "manual"


# --- TDEE endpoint --------------------------------------------------------


def test_tdee_reports_the_shortfall_before_the_window_is_full(client):
    """ACCEPTANCE: the 'n of 6 good weeks' state, never a premature headline."""
    seed_week(client, 0, weight=94.0, calories=2200)
    seed_week(client, 1, weight=93.6, calories=2200)

    body = client.get("/api/metrics/tdee", headers=as_user()).json()

    assert body["value"] is None
    assert body["reason"] == "insufficient_data"
    assert body["need"] == 6
    assert body["have"] < 6
    assert len(body["weeks"]) == 2


def test_tdee_produces_a_headline_once_six_good_weeks_exist(client):
    weight = 94.0
    for week in range(7):
        seed_week(client, week, weight=weight, calories=2200)
        weight -= 0.4

    body = client.get("/api/metrics/tdee", headers=as_user()).json()

    assert body["have"] == 6
    assert body["value"] is not None
    assert abs(body["value"] - (2200 + 0.4 * 7700 / 7)) < 1.0


def test_low_confidence_weeks_are_listed_but_excluded(client):
    """The weekly table is where you find out WHY a week did not count."""
    seed_week(client, 0, weight=94.0, calories=2200)
    seed_week(client, 1, weight=93.6, calories=2200, days=2)

    weeks = client.get("/api/metrics/tdee", headers=as_user()).json()["weeks"]

    assert len(weeks) == 2
    assert weeks[1]["confidence"] == "low"
    assert weeks[1]["tdee"] is None
    assert weeks[1]["n_complete"] == 2


def test_tdee_is_scoped_to_the_caller(client):
    seed_week(client, 0, weight=94.0, calories=2200)
    assert client.get("/api/metrics/tdee", headers=as_user(USER_B)).json()["weeks"] == []


def test_tdee_on_an_empty_account_is_an_empty_state_not_an_error(client):
    body = client.get("/api/metrics/tdee", headers=as_user()).json()
    assert body["value"] is None
    assert body["weeks"] == []
    assert body["kcal_per_kg"] == 7700
