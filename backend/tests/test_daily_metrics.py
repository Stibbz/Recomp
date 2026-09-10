"""BUILD_SPEC §7 -- daily_logs CRUD, paste import, and the TDEE endpoint."""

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


def recent_monday(weeks_back: int) -> date:
    """A Monday in the past, relative to the clock the app reads.

    The TDEE estimate only counts finished days, so tests that seed data must
    seed it in the past -- and anchoring to a literal date would quietly stop
    testing anything once that date rolled by.
    """
    today = datetime.now(timezone.utc).date()
    return today - timedelta(days=today.weekday() + 7 * weeks_back)


def seed_week(
    client,
    week: int,
    *,
    weight: float,
    calories: float,
    days: int = 7,
    start: date | None = None,
):
    """A full week of complete days, written through the manual endpoint."""
    monday = (start or MONDAY) + timedelta(days=7 * week)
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


def test_tdee_is_reported_immediately_with_its_uncertainty(client):
    """ACCEPTANCE: a figure from the first usable pair, never a six-week blank.

    The old behaviour returned nothing until six weeks each carried five
    complete days. What replaces the withholding is the margin and the trust
    score, both of which say plainly how little this is worth yet.
    """
    base = recent_monday(2)
    seed_week(client, 0, weight=94.0, calories=2200, start=base)
    seed_week(client, 1, weight=93.6, calories=2200, start=base)

    body = client.get("/api/metrics/tdee", headers=as_user()).json()

    assert body["value"] is not None
    assert body["margin"] > 0
    assert 0.0 <= body["trust"] <= 1.0
    assert body["weigh_ins"] == 14
    assert len(body["weeks"]) == 2
    assert body["window_weeks"] == 8


def test_tdee_tightens_as_data_accumulates(client):
    """The convergence the screen is built to show."""
    base = recent_monday(7)
    seed_week(client, 0, weight=94.0, calories=2200, start=base)
    seed_week(client, 1, weight=93.6, calories=2200, start=base)
    early = client.get("/api/metrics/tdee", headers=as_user()).json()

    weight = 93.2
    for week in range(2, 7):
        seed_week(client, week, weight=weight, calories=2200, start=base)
        weight -= 0.4
    later = client.get("/api/metrics/tdee", headers=as_user()).json()

    assert later["margin"] < early["margin"]
    assert later["trust"] > early["trust"]
    assert len(later["history"]) > 1


def test_a_thinly_logged_week_still_counts(client):
    """It used to be discarded whole. Its weigh-ins are good data regardless of
    how well the food was logged."""
    base = recent_monday(2)
    seed_week(client, 0, weight=94.0, calories=2200, start=base)
    seed_week(client, 1, weight=93.6, calories=2200, days=2, start=base)

    body = client.get("/api/metrics/tdee", headers=as_user()).json()
    weeks = body["weeks"]

    assert len(weeks) == 2
    assert weeks[1]["confidence"] == "low"  # descriptive, not a verdict
    assert weeks[1]["n_complete"] == 2
    assert weeks[1]["tdee"] is not None
    assert body["weigh_ins"] == 9


def test_switching_a_value_off_removes_it_from_the_estimate(client):
    base = recent_monday(1)
    seed_week(client, 0, weight=94.0, calories=2200, start=base)
    before = client.get("/api/metrics/tdee", headers=as_user()).json()

    day = (base + timedelta(days=2)).isoformat()
    response = client.patch(
        f"/api/daily/{day}/flags", json={"calories_excluded": True}, headers=as_user()
    )
    after = client.get("/api/metrics/tdee", headers=as_user()).json()

    assert response.status_code == 200
    assert response.json()["calories_excluded"] is True
    assert after["intake_days"] == before["intake_days"] - 1


def test_an_exclusion_survives_the_phone_pushing_the_day_again(client):
    """Exclusions are the user's, not the ingest's. A re-push must not quietly
    switch a day back on."""
    seed_week(client, 0, weight=94.0, calories=2200, start=recent_monday(1))
    day = recent_monday(1) + timedelta(days=2)
    client.patch(
        f"/api/daily/{day.isoformat()}/flags",
        json={"calories_excluded": True},
        headers=as_user(),
    )

    client.post(
        "/api/daily",
        json={"date": day.isoformat(), "weight_kg": 94.0, "calories": 2200},
        headers=as_user(),
    )

    rows = client.get("/api/daily", headers=as_user()).json()
    row = next(r for r in rows if r["date"] == day.isoformat())
    assert row["calories_excluded"] is True
    assert row["calories_state"] == "excluded_manual"


def test_the_daily_list_reports_each_cells_state(client):
    client.post(
        "/api/daily",
        json={"date": MONDAY.isoformat(), "weight_kg": 94.0, "calories": 400},
        headers=as_user(),
    )
    rows = client.get("/api/daily", headers=as_user()).json()

    assert rows[0]["weight_state"] == "counted"
    # 400 kcal is a part-logged day, not a 400 kcal day.
    assert rows[0]["calories_state"] == "excluded_auto"


def test_a_range_can_be_switched_off_in_one_action(client):
    base = recent_monday(1)
    seed_week(client, 0, weight=94.0, calories=2200, start=base)

    response = client.post(
        "/api/daily/exclude-range",
        json={
            "from_date": base.isoformat(),
            "to_date": (base + timedelta(days=6)).isoformat(),
            "weight": True,
        },
        headers=as_user(),
    )

    assert response.status_code == 200
    rows = client.get("/api/daily", headers=as_user()).json()
    assert all(r["weight_excluded"] for r in rows)
    assert client.get("/api/metrics/tdee", headers=as_user()).json()["weigh_ins"] == 0


def test_tdee_is_scoped_to_the_caller(client):
    seed_week(client, 0, weight=94.0, calories=2200)
    assert client.get("/api/metrics/tdee", headers=as_user(USER_B)).json()["weeks"] == []


def test_tdee_on_an_empty_account_is_an_empty_state_not_an_error(client):
    body = client.get("/api/metrics/tdee", headers=as_user()).json()
    assert body["value"] is None
    assert body["weeks"] == []
    assert body["kcal_per_kg"] == 7700


def test_the_opening_fortnight_comes_back_with_the_estimate(client):
    """The Data tab explains the water marks from these numbers, and offers the
    fortnight's own average as a steadier start weight than one typed from a
    single morning."""
    start = recent_monday(3)
    seed_week(client, 0, weight=95.8, calories=2200, start=start)
    seed_week(client, 1, weight=94.6, calories=2200, start=start)

    client.post(
        "/api/goals",
        json={
            "start_date": start.isoformat(),
            "start_weight_kg": 95.8,
            "target_weight_kg": 88.0,
            "target_date": (start + timedelta(days=7 * 42)).isoformat(),
        },
        headers=as_user(),
    )

    opening = client.get("/api/metrics/tdee", headers=as_user()).json()["opening"]

    assert opening["start"] == start.isoformat()
    assert opening["weigh_ins"] == 14
    assert opening["stated_start_kg"] == 95.8
    # The typed start was the fortnight's peak; its average is lower.
    assert opening["suggested_start_kg"] == 95.2
    assert opening["complete"] is True


def test_no_goal_means_no_opening_fortnight(client):
    seed_week(client, 0, weight=94.0, calories=2200, start=recent_monday(1))
    assert client.get("/api/metrics/tdee", headers=as_user()).json()["opening"] is None
