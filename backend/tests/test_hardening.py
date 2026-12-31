"""Regressions from the December 2026 review: each test is a bug that shipped."""

from __future__ import annotations

import io
import json
import struct
import zlib
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app import clock, deps
from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.main import create_app
from app.models import Base, IngestEvent, User
from app.routers import ingest as ingest_router
from app.services.goalline import build_anchors
from app.services.pasteimport import parse_pasted_rows
from app.services.tdee import (
    DailyRecord,
    bucket_daily_logs,
    classify_cells,
    estimate_history,
)

TODAY = clock.today()
CROSS_SITE = {"sec-fetch-site": "cross-site", "origin": "https://evil.example"}


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "hardening.db"
    sync = create_engine(f"sqlite:///{path}", future=True)
    event.listen(sync, "connect", _apply_pragmas)
    Base.metadata.create_all(sync)
    yield path, sync
    sync.dispose()


@pytest.fixture
def client(db_file, tmp_path, monkeypatch):
    path, _ = db_file
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><title>app</title>")
    (static / "404.html").write_text("<!doctype html><title>Not here</title>")
    (static / "assets" / "index-abc.js").write_text("1")
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("SANDBOX_ENABLED", "true")
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    monkeypatch.setenv("STATIC_ROOT", str(static))
    get_settings.cache_clear()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", future=True)
    event.listen(engine.sync_engine, "connect", _apply_pragmas)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with maker() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = override
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    get_settings.cache_clear()


def as_user(name: str = "stibbz", **extra: str) -> dict[str, str]:
    return {"X-authentik-username": name, **extra}


def days_ago(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def new_goal(client, **over) -> dict:
    body = {
        "name": "Cut",
        "start_date": days_ago(70),
        "start_weight_kg": 95,
        "target_weight_kg": 85,
        "target_date": (TODAY + timedelta(days=210)).isoformat(),
        "checkpoints": [
            {"week_number": 14, "target_weight_kg": 91},
            {"week_number": 28, "target_weight_kg": 88},
        ],
        **over,
    }
    response = client.post("/api/goals", json=body, headers=as_user())
    assert response.status_code == 201, response.text
    return response.json()


# --- security -------------------------------------------------------------


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_another_site_cannot_write_with_the_visitors_session(client, site):
    """text/plain is a "simple" request: no preflight stands in its way."""
    response = client.post(
        "/api/daily/import",
        content=f"{days_ago(1)},90,2000",
        headers=as_user(**{"content-type": "text/plain", "sec-fetch-site": site}),
    )

    assert response.status_code == 403
    assert client.get("/api/daily", headers=as_user()).json() == []


def test_an_older_browser_is_judged_by_its_origin(client):
    foreign = as_user(origin="https://evil.example")
    own = as_user(origin="http://testserver")
    body = {"theme_pref": "dark"}

    assert client.patch("/api/me", json=body, headers=foreign).status_code == 403
    assert client.patch("/api/me", json=body, headers=own).status_code == 200


def test_ingest_answers_to_its_token_and_not_to_the_site_check(client):
    token = client.post("/api/me/tokens", json={}, headers=as_user()).json()["token"]
    response = client.post(
        "/api/ingest",
        json={"date": days_ago(1), "weight": 90},
        headers={"Authorization": f"Bearer {token}", **CROSS_SITE},
    )
    assert response.status_code == 200


def test_every_response_carries_the_security_headers(client):
    for path in ("/", "/api/me", "/healthz", "/nope"):
        headers = client.get(path, headers=as_user()).headers
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert "unsafe-inline" not in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"


def test_cache_rules(client):
    """Health data is never cached, the shell is always revalidated, and only the
    content-hashed files are kept."""
    cached = lambda p: client.get(p, headers=as_user()).headers["cache-control"]  # noqa: E731
    assert cached("/api/me") == "no-store"
    assert cached("/") == "no-cache"
    assert "immutable" in cached("/assets/index-abc.js")


def test_an_unknown_address_gets_the_404_page(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert "Not here" in response.text


def test_an_oversized_ingest_body_is_refused_unread(client, monkeypatch):
    monkeypatch.setattr(ingest_router, "MAX_INGEST_BYTES", 100)

    def chunks():
        for _ in range(50):
            yield b"x" * 50

    assert client.post("/api/ingest", content=b"x" * 101).status_code == 413
    # No content-length to go by here.
    assert client.post("/api/ingest", content=chunks()).status_code == 413


# --- accounts -------------------------------------------------------------


def test_an_email_already_in_use_does_not_lock_the_second_account_out(client):
    mail = {"X-authentik-email": "shared@example.com"}
    assert client.get("/api/me", headers=as_user("one", **mail)).status_code == 200
    second = client.get("/api/me", headers=as_user("two", **mail))
    assert second.status_code == 200
    assert second.json()["email"] is None


@pytest.mark.asyncio
async def test_losing_the_first_login_race_reads_the_winners_row(db_file):
    path, sync = db_file
    with Session(sync) as s:
        s.add(User(authentik_username="racer"))
        s.commit()
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", future=True)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        user = await deps._provision(db, "racer", None)
        assert user.id is not None
    await engine.dispose()


def test_saving_a_preference_keeps_saying_which_dataset_is_shown(client):
    client.post("/api/me/sandbox", json={"enabled": True}, headers=as_user())
    body = client.patch("/api/me", json={"theme_pref": "dark"}, headers=as_user()).json()
    assert body["sandbox_active"] is True
    assert body["sandbox_available"] is True


# --- plausible dates and numbers ------------------------------------------


@pytest.mark.parametrize("kg", [0, -5, 1e9])
def test_a_hand_typed_weight_has_the_same_bounds_as_everywhere(client, kg):
    response = client.post(
        "/api/daily", json={"date": days_ago(1), "weight_kg": kg}, headers=as_user()
    )
    assert response.status_code == 422


@pytest.mark.parametrize("day", ["0206-09-14", "2206-09-14"])
def test_a_mistyped_year_never_reaches_the_log(client, day):
    """One such row made the trend endpoint return a point for every day since."""
    single = client.post(
        "/api/daily", json={"date": day, "weight_kg": 90}, headers=as_user()
    )
    assert single.status_code == 422
    result = parse_pasted_rows(f"{day},90,2000\n{days_ago(1)},90,2000", today=TODAY)
    assert [d.date.isoformat() for d in result.days] == [days_ago(1)]
    assert "not a plausible date" in result.errors[0]


def test_an_import_survives_a_byte_order_mark():
    assert len(parse_pasted_rows("\ufeff2026-09-01,95.4,2180").days) == 1


def test_today_follows_the_local_clock(monkeypatch):
    import time

    monkeypatch.setenv("TZ", "Pacific/Kiritimati")
    time.tzset()
    try:
        assert clock.today() == datetime.now(ZoneInfo("Pacific/Kiritimati")).date()
        monkeypatch.setenv("TZ", "Pacific/Pago_Pago")
        time.tzset()
        assert clock.today() == datetime.now(ZoneInfo("Pacific/Pago_Pago")).date()
    finally:
        monkeypatch.undo()
        time.tzset()


# --- goals ----------------------------------------------------------------


def test_a_goals_name_can_be_cleared(client):
    goal = new_goal(client)
    body = client.patch(
        f"/api/goals/{goal['id']}", json={"name": None}, headers=as_user()
    ).json()
    assert body["name"] is None
    assert body["start_weight_kg"] == 95


def test_null_cannot_clear_a_required_field(client):
    goal = new_goal(client)
    response = client.patch(
        f"/api/goals/{goal['id']}", json={"start_weight_kg": None}, headers=as_user()
    )
    assert response.json()["start_weight_kg"] == 95


def test_a_double_tap_starts_one_goal(client):
    first, second = new_goal(client), new_goal(client)
    assert first["id"] == second["id"]
    assert len(client.get("/api/goals", headers=as_user()).json()) == 1


def test_a_different_goal_still_replaces_the_running_one(client):
    first, second = new_goal(client), new_goal(client, target_weight_kg=84)
    assert first["id"] != second["id"]


def test_moving_a_checkpoint_does_not_leave_the_old_week_behind(client):
    goal = new_goal(client)
    body = client.patch(
        f"/api/goals/{goal['id']}",
        json={"checkpoints": [{"week_number": 16, "target_weight_kg": 91}]},
        headers=as_user(),
    ).json()
    assert [c["week_number"] for c in body["checkpoints"]] == [16]


def test_a_rejected_ladder_saves_nothing(client):
    goal = new_goal(client)
    response = client.patch(
        f"/api/goals/{goal['id']}",
        json={
            "name": "Changed",
            "checkpoints": [{"week_number": 4}, {"week_number": 4}],
        },
        headers=as_user(),
    )
    assert response.status_code == 422
    assert client.get("/api/goals", headers=as_user()).json()[0]["name"] == "Cut"


def test_ending_a_goal_records_when(client):
    goal = new_goal(client)
    body = client.patch(
        f"/api/goals/{goal['id']}", json={"is_active": False}, headers=as_user()
    ).json()
    assert body["ended_at"] is not None


@pytest.mark.parametrize("days", [3, 365 * 40])
def test_a_goal_lasts_between_a_week_and_ten_years(client, days):
    response = client.post(
        "/api/goals",
        json={
            "start_date": days_ago(0),
            "start_weight_kg": 95,
            "target_weight_kg": 85,
            "target_date": (TODAY + timedelta(days=days)).isoformat(),
        },
        headers=as_user(),
    )
    assert response.status_code == 422


def test_a_shortened_goal_ends_at_its_target():
    """A checkpoint past the end made the line run back up."""
    start = date(2026, 9, 14)
    anchors = build_anchors(
        start_weight_kg=95,
        start_date=start,
        target_weight_kg=85,
        target_date=start + timedelta(weeks=15),
        checkpoints=[(20, 90)],
    )
    assert [(a.week, a.weight_kg) for a in anchors] == [(0, 95), (15, 85)]


# --- switched-off values --------------------------------------------------


def _flat(n: int = 20) -> list[DailyRecord]:
    start = date(2026, 9, 1)
    return [
        DailyRecord(date=start + timedelta(days=i), weight_kg=90.0, calories=2200.0)
        for i in range(n)
    ]


def test_the_day_after_a_switched_off_typo_loses_its_mark():
    rows = _flat()
    typo = rows[17].date
    rows[17] = DailyRecord(date=typo, weight_kg=120.0, weight_excluded=True)
    states = {s.date: s for s in classify_cells(rows, date(2026, 10, 1))}
    assert states[typo + timedelta(days=1)].weight_state == "counted"


def test_the_weekly_table_leaves_out_what_was_switched_off():
    monday = date(2026, 9, 7)
    week = [
        DailyRecord(date=monday, weight_kg=90, calories=2000),
        DailyRecord(
            date=monday + timedelta(days=1),
            weight_kg=120,
            calories=6000,
            weight_excluded=True,
            calories_excluded=True,
        ),
    ]
    (bucket,) = bucket_daily_logs(week)
    assert (bucket.avg_weight_kg, bucket.avg_calories, bucket.n_complete) == (90, 2000, 1)


def test_a_switched_off_weight_does_not_seed_the_estimate(client):
    for n, kg in ((3, 90), (2, 90), (1, 180)):
        client.post(
            "/api/daily",
            json={"date": days_ago(n), "weight_kg": kg, "calories": 2200},
            headers=as_user(),
        )
    client.patch(
        f"/api/daily/{days_ago(1)}/flags", json={"weight_excluded": True}, headers=as_user()
    )
    seed = client.get("/api/metrics/tdee", headers=as_user()).json()["seed_value"]
    assert seed == pytest.approx(90 * 13 * 2.20462)


def test_the_history_only_knows_what_was_known_then():
    start = date(2026, 9, 1)
    rows = [
        DailyRecord(date=start, weight_kg=100.0),
        DailyRecord(date=start + timedelta(days=30), weight_kg=80.0),
    ]
    points = estimate_history(rows, start + timedelta(days=30), seed_weight_kg=80.0)
    assert points[0].value > points[-1].value


def test_only_the_marked_days_are_left_out_and_undo_brings_them_back(client):
    for n in (5, 4, 3):
        client.post(
            "/api/daily", json={"date": days_ago(n), "weight_kg": 90}, headers=as_user()
        )
    body = {"from_date": days_ago(5), "to_date": days_ago(3), "dates": [days_ago(5), days_ago(3)]}
    flags = lambda: [  # noqa: E731
        d["weight_excluded"] for d in client.get("/api/daily", headers=as_user()).json()
    ]
    client.post("/api/daily/exclude-range", json=body, headers=as_user())
    assert flags() == [True, False, True]
    client.post(
        "/api/daily/exclude-range", json={**body, "excluded": False}, headers=as_user()
    )
    assert flags() == [False, False, False]


# --- check-ins and photos -------------------------------------------------


def test_a_second_check_in_of_the_day_keeps_the_first_ones_figures(client):
    day = days_ago(0)
    client.post(
        "/api/progress", json={"date": day, "waist_cm": 94, "notes": "am"}, headers=as_user()
    )
    body = client.post(
        "/api/progress",
        json={"date": day, "waist_cm": None, "chest_cm": 104, "notes": None},
        headers=as_user(),
    ).json()
    assert (body["waist_cm"], body["chest_cm"], body["notes"]) == (94, 104, "am")


def test_an_edit_from_an_old_copy_is_refused(client):
    entry = client.post(
        "/api/progress", json={"date": days_ago(0), "waist_cm": 94}, headers=as_user()
    ).json()
    url, stamp = f"/api/progress/{entry['id']}", entry["updated_at"]
    first = client.patch(url, json={"waist_cm": 93, "if_updated_at": stamp}, headers=as_user())
    second = client.patch(url, json={"waist_cm": 92, "if_updated_at": stamp}, headers=as_user())
    assert (first.status_code, second.status_code) == (200, 409)
    assert client.get("/api/progress", headers=as_user()).json()[0]["waist_cm"] == 93


def _png(width: int, height: int) -> bytes:
    """A few dozen bytes that claim to be `width` x `height`."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0" * 100))
        + chunk(b"IEND", b"")
    )


def _upload(client, entry_id: int, data: bytes):
    return client.post(
        f"/api/progress/{entry_id}/photos",
        data={"angle": "front"},
        files={"file": ("photo", data)},
        headers=as_user(),
    )


def test_an_image_that_claims_to_be_enormous_is_refused(client):
    entry = client.post("/api/progress", json={"date": days_ago(0)}, headers=as_user()).json()
    assert _upload(client, entry["id"], _png(30_000, 30_000)).status_code == 422
    assert _upload(client, entry["id"], _png(10_000, 9_000)).status_code == 422


def test_a_format_no_camera_makes_is_refused(client):
    entry = client.post("/api/progress", json={"date": days_ago(0)}, headers=as_user()).json()
    out = io.BytesIO()
    Image.new("RGB", (10, 10)).save(out, "EPS")
    assert _upload(client, entry["id"], out.getvalue()).status_code == 422


def test_replacing_a_photo_changes_the_stamp_its_address_is_built_from(client):
    entry = client.post("/api/progress", json={"date": days_ago(0)}, headers=as_user()).json()

    def shot(colour: str) -> dict:
        out = io.BytesIO()
        Image.new("RGB", (10, 10), colour).save(out, "PNG")
        return _upload(client, entry["id"], out.getvalue()).json()

    first, second = shot("red"), shot("blue")
    assert first["id"] == second["id"]
    assert first["created_at"] != second["created_at"]


# --- ingest: a bad body is reported, never a 500 --------------------------


@pytest.mark.parametrize(
    "body",
    [
        json.dumps({"metrics": [1]}),
        "[" * 100_000 + "]" * 100_000,
        "9" * 5000,
    ],
    ids=["not-an-object", "too-deep", "too-long-a-number"],
)
def test_a_malformed_body_is_a_logged_400(client, db_file, body):
    token = client.post("/api/me/tokens", json={}, headers=as_user()).json()["token"]
    response = client.post(
        "/api/ingest", content=body, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400
    with Session(db_file[1]) as s:
        assert s.scalars(select(IngestEvent)).one().status == "parse_error"


def test_a_parser_bug_is_logged_too(client, db_file, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("surprise")

    monkeypatch.setattr(ingest_router, "parse_payload", broken)
    token = client.post("/api/me/tokens", json={}, headers=as_user()).json()["token"]
    response = client.post(
        "/api/ingest", json={}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400
    with Session(db_file[1]) as s:
        assert "KeyError" in s.scalars(select(IngestEvent)).one().parse_error


@pytest.mark.parametrize(
    ("body", "errors", "written"),
    [
        (
            {
                "metric": "weight",
                "unit": "kg",
                "values": [91, 90],
                "dates": ["{d}T09:00:00", "{d}T08:00:00+02:00"],
            },
            0,
            ("weight_kg", 90),
        ),
        ({"metric": "carbs", "values": ["nan", "inf"], "dates": ["{d}", "{d}"]}, 2, None),
        ({"date": "0001-01-01T01:00:00", "weight": 90}, 1, None),
    ],
    ids=["mixed-offsets", "not-finite", "year-one"],
)
def test_odd_samples_cost_only_themselves(client, body, errors, written):
    token = client.post("/api/me/tokens", json={}, headers=as_user()).json()["token"]
    text = json.dumps(body).replace("{d}", days_ago(1))
    response = client.post(
        "/api/ingest", content=text, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert len(response.json()["errors"]) == errors
    assert response.json()["metrics_written"] == 0
    rows = client.get("/api/daily", headers=as_user()).json()
    if written is None:
        assert rows == []
    else:
        assert rows[0][written[0]] == written[1]


def test_sleep_with_offsets_on_some_segments_still_adds_up(client):
    token = client.post("/api/me/tokens", json={}, headers=as_user()).json()["token"]
    d = days_ago(1)
    response = client.post(
        "/api/ingest",
        json={
            "metric": "sleep",
            "values": ["Asleep", "Asleep"],
            "dates": [f"{d}T01:00:00", f"{d}T03:00:00+02:00"],
            "end_dates": [f"{d}T03:00:00", f"{d}T07:00:00+02:00"],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["metrics_written"] == 1


def test_the_trend_stops_today(client):
    """Yesterday's readings fill part of next week's window: the line ran on into
    days that had not happened, and was compared with the plan there."""
    new_goal(client)
    for n in range(4):
        client.post(
            "/api/daily",
            json={"date": days_ago(n), "weight_kg": 90},
            headers=as_user(),
        )
    points = client.get("/api/metrics/trend", headers=as_user()).json()["points"]
    by_day = {p["date"]: p for p in points}
    assert by_day[days_ago(0)]["trend"] == 90
    assert by_day[days_ago(-1)]["trend"] is None
    assert by_day[days_ago(-1)]["goal"] is not None
