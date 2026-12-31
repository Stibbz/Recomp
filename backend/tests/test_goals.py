"""BUILD_SPEC §3.5, §3.6, §7 / §11 Phase 7 acceptance -- goals, checkpoints,
the trend endpoint and the encouraging metrics."""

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
from app.models import Base, Checkpoint, DailyLog, Goal, ProgressEntry, User
from app.services.tdee import DEFAULT_ROLLING_WEEKS

from .conftest import (
    SEED_CHECKPOINTS,
    SEED_START_DATE,
    SEED_START_WEIGHT,
    SEED_TARGET_DATE,
    SEED_TARGET_WEIGHT,
)

USER_A = "stibbz"
USER_B = "partner"


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "goals.db"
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


SEED_GOAL_BODY = {
    "start_date": SEED_START_DATE.isoformat(),
    "start_weight_kg": SEED_START_WEIGHT,
    "target_weight_kg": SEED_TARGET_WEIGHT,
    "target_date": SEED_TARGET_DATE.isoformat(),
}

SEED_CHECKPOINT_BODY = [
    {"week_number": week, "target_weight_kg": weight, "is_major": True}
    for week, weight in SEED_CHECKPOINTS
]


def create_seed_goal(client, username: str = USER_A) -> dict:
    """User 1's real goal, seeded through the API the way the setup form does."""
    goal = client.post(
        "/api/goals", json=SEED_GOAL_BODY, headers=as_user(username)
    ).json()
    client.post(
        f"/api/goals/{goal['id']}/checkpoints",
        json=SEED_CHECKPOINT_BODY,
        headers=as_user(username),
    )
    return client.get("/api/goals", headers=as_user(username)).json()[0]


# --- goals ----------------------------------------------------------------


def test_a_goal_round_trips(client):
    response = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user())

    assert response.status_code == 201
    body = response.json()
    assert body["start_weight_kg"] == SEED_START_WEIGHT
    assert body["is_active"] is True
    # Defaults come from the model, not from whatever the form happened to send.
    assert body["kcal_per_kg"] == 7700
    # The TDEE window, and it must agree with the service's own default -- a
    # literal in the request schema would quietly beat the column default.
    assert body["tdee_rolling_weeks"] == DEFAULT_ROLLING_WEEKS == 8


def test_a_goal_carries_a_name_and_survives_without_one(client):
    unnamed = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    assert unnamed["name"] is None

    named = client.patch(
        f"/api/goals/{unnamed['id']}",
        json={"name": "Wedding cut"},
        headers=as_user(),
    ).json()
    assert named["name"] == "Wedding cut"


def test_the_summary_schedules_a_check_in_for_every_anchor(client):
    """The plan's dates ARE the check-in schedule: start, each checkpoint, the
    target. Nothing about them is stored, so they follow the goal."""
    create_seed_goal(client)

    summary = client.get("/api/metrics/summary", headers=as_user()).json()
    checkins = summary["checkins"]

    # The seed's last checkpoint sits ON the target week, so it IS the target
    # check-in -- the same fold `build_anchors` does for the goal line. Asking
    # for two sets of photos on one day would be the alternative.
    assert [c["kind"] for c in checkins] == [
        "start",
        "checkpoint",
        "checkpoint",
        "target",
    ]
    assert [c["week"] for c in checkins] == [0, 14, 28, 42]
    assert checkins[0]["date"] == SEED_START_DATE.isoformat()
    assert checkins[-1]["date"] == SEED_TARGET_DATE.isoformat()
    # Each reports on the stretch since the last, never on "the week".
    assert [c["period_weeks"] for c in checkins] == [0, 14, 14, 14]


def test_a_check_in_is_satisfied_by_an_entry_near_its_date(client):
    goal = create_seed_goal(client)
    client.post(
        "/api/progress",
        json={"date": SEED_START_DATE.isoformat(), "weight_kg": 95.0},
        headers=as_user(),
    )

    summary = client.get("/api/metrics/summary", headers=as_user()).json()
    start = summary["checkins"][0]

    assert start["status"] == "done"
    assert start["entry_id"] is not None
    assert start["target_weight_kg"] == goal["start_weight_kg"]


def test_no_goal_means_no_check_ins(client):
    summary = client.get("/api/metrics/summary", headers=as_user()).json()
    assert summary["checkins"] == []


def test_a_target_date_before_the_start_is_rejected(client):
    response = client.post(
        "/api/goals",
        json={**SEED_GOAL_BODY, "target_date": "2026-09-01"},
        headers=as_user(),
    )
    assert response.status_code == 422


def test_a_second_goal_deactivates_the_first(client, sync_session):
    """Deactivates rather than deletes: the old line is history worth keeping,
    and the partial unique index would reject a second active row."""
    first = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    second = client.post(
        "/api/goals",
        json={**SEED_GOAL_BODY, "start_date": "2027-01-04", "target_date": "2027-09-06"},
        headers=as_user(),
    )

    assert second.status_code == 201
    rows = {g.id: g for g in sync_session.scalars(select(Goal)).all()}
    assert len(rows) == 2
    assert rows[first["id"]].is_active is False
    assert rows[first["id"]].ended_at is not None
    assert rows[second.json()["id"]].is_active is True


def test_the_active_goal_is_listed_first(client):
    client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user())
    client.post(
        "/api/goals",
        json={**SEED_GOAL_BODY, "start_date": "2027-01-04", "target_date": "2027-09-06"},
        headers=as_user(),
    )

    listed = client.get("/api/goals", headers=as_user()).json()
    assert [g["is_active"] for g in listed] == [True, False]


def test_a_goal_stays_editable(client):
    """Nothing has to be right first time -- a start weight typed from memory on
    day one must not be permanent."""
    goal = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()

    response = client.patch(
        f"/api/goals/{goal['id']}",
        json={"start_weight_kg": 93.4, "notes": "measured properly"},
        headers=as_user(),
    )

    assert response.status_code == 200
    assert response.json()["start_weight_kg"] == 93.4
    assert response.json()["notes"] == "measured properly"


def test_a_patch_cannot_invert_the_dates(client):
    goal = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    response = client.patch(
        f"/api/goals/{goal['id']}",
        json={"target_date": "2026-09-01"},
        headers=as_user(),
    )
    assert response.status_code == 422


def test_reactivating_an_old_goal_stands_the_current_one_down(client, sync_session):
    first = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    second = client.post(
        "/api/goals",
        json={**SEED_GOAL_BODY, "start_date": "2027-01-04", "target_date": "2027-09-06"},
        headers=as_user(),
    ).json()

    response = client.patch(
        f"/api/goals/{first['id']}", json={"is_active": True}, headers=as_user()
    )

    assert response.status_code == 200
    rows = {g.id: g for g in sync_session.scalars(select(Goal)).all()}
    assert rows[first["id"]].is_active is True
    assert rows[first["id"]].ended_at is None
    assert rows[second["id"]].is_active is False


# --- checkpoints ----------------------------------------------------------


def test_checkpoints_are_created_in_bulk(client):
    goal = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()

    response = client.post(
        f"/api/goals/{goal['id']}/checkpoints",
        json=SEED_CHECKPOINT_BODY,
        headers=as_user(),
    )

    assert response.status_code == 201
    assert [c["week_number"] for c in response.json()] == [14, 28, 42]
    assert [c["target_weight_kg"] for c in response.json()] == [88.5, 83.5, 80.5]


def test_posting_the_setup_form_twice_updates_rather_than_conflicts(client):
    """The setup form and the editor are the same form; submitting it again must
    not 409."""
    goal = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    client.post(
        f"/api/goals/{goal['id']}/checkpoints",
        json=SEED_CHECKPOINT_BODY,
        headers=as_user(),
    )

    response = client.post(
        f"/api/goals/{goal['id']}/checkpoints",
        json=[{**SEED_CHECKPOINT_BODY[0], "target_weight_kg": 89.0}],
        headers=as_user(),
    )

    assert response.status_code == 201
    weeks = [c["week_number"] for c in response.json()]
    assert weeks == [14, 28, 42]
    assert response.json()[0]["target_weight_kg"] == 89.0


def test_a_checkpoint_cannot_sit_at_week_zero(client):
    """Week 0 is the goal's own start anchor."""
    goal = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user()).json()
    response = client.post(
        f"/api/goals/{goal['id']}/checkpoints",
        json=[{"week_number": 0, "target_weight_kg": 94.0}],
        headers=as_user(),
    )
    assert response.status_code == 422


def test_moving_a_checkpoint_onto_an_occupied_week_is_rejected(client):
    goal = create_seed_goal(client)
    first = goal["checkpoints"][0]

    response = client.patch(
        f"/api/checkpoints/{first['id']}", json={"week_number": 28}, headers=as_user()
    )
    assert response.status_code == 409


def test_clearing_a_target_weight_makes_a_checkpoint_visual_only(client):
    """A null target must stop anchoring the line, not be ignored as 'unset'."""
    goal = create_seed_goal(client)
    middle = goal["checkpoints"][1]

    response = client.patch(
        f"/api/checkpoints/{middle['id']}",
        json={"target_weight_kg": None, "visual_goal_text": "jeans fit"},
        headers=as_user(),
    )

    assert response.status_code == 200
    assert response.json()["target_weight_kg"] is None

    after = client.get("/api/goals", headers=as_user()).json()[0]
    assert [s["end_week"] for s in after["segments"]] == [14, 42]


def test_a_checkpoint_can_be_deleted(client):
    goal = create_seed_goal(client)
    last = goal["checkpoints"][-1]

    assert (
        client.delete(f"/api/checkpoints/{last['id']}", headers=as_user()).status_code
        == 204
    )
    remaining = client.get(
        f"/api/goals/{goal['id']}/checkpoints", headers=as_user()
    ).json()
    assert [c["week_number"] for c in remaining] == [14, 28]


# --- the goal line --------------------------------------------------------


def test_the_goal_line_passes_through_every_checkpoint(client):
    """ACCEPTANCE (§11 Phase 7): seed the goal through the UI's own endpoints,
    then the line hits 88.5 / 83.5 / 80.5 at weeks 14 / 28 / 42."""
    create_seed_goal(client)

    points = {p["date"]: p for p in client.get(
        "/api/metrics/trend", headers=as_user()
    ).json()["points"]}

    for week, expected in SEED_CHECKPOINTS:
        day = (SEED_START_DATE + timedelta(days=7 * week)).isoformat()
        assert abs(points[day]["goal"] - expected) < 0.05


def test_the_implied_rates_come_back_with_the_goal(client):
    """The rate is an output of the checkpoints, never a stored constant -- so
    the client can show it without anyone having to pick one."""
    goal = create_seed_goal(client)

    rates = [round(s["weekly_rate"] * 100, 3) for s in goal["segments"]]
    assert rates == [-0.430, -0.415, -0.261]


def test_a_goal_with_no_checkpoints_is_a_single_segment(client):
    client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user())
    goal = client.get("/api/goals", headers=as_user()).json()[0]

    assert len(goal["segments"]) == 1
    assert goal["segments"][0]["end_week"] == 42


# --- the trend endpoint ---------------------------------------------------


def seed_weights(client, start: date, weights: list[float], username: str = USER_A):
    for offset, kg in enumerate(weights):
        client.post(
            "/api/daily",
            json={"date": (start + timedelta(days=offset)).isoformat(), "weight_kg": kg},
            headers=as_user(username),
        )


def test_the_trend_axis_holds_both_series(client):
    """Aligned server-side: the chart's fill is a per-index comparison, and a
    client-side date join is the one place that could silently mislead."""
    create_seed_goal(client)
    seed_weights(client, SEED_START_DATE, [94.0, 93.8, 93.9, 93.6])

    body = client.get("/api/metrics/trend", headers=as_user()).json()

    assert body["start_date"] == SEED_START_DATE.isoformat()
    first = body["points"][0]
    assert first["date"] == SEED_START_DATE.isoformat()
    assert first["week"] == 0
    assert first["raw"] == 94.0
    # Fewer than three readings in the window, so the line breaks rather than
    # interpolating.
    assert first["trend"] is None
    assert abs(first["goal"] - SEED_START_WEIGHT) < 0.01


def test_the_trend_axis_covers_weigh_ins_that_predate_the_goal(client):
    create_seed_goal(client)
    seed_weights(client, SEED_START_DATE - timedelta(days=3), [95.0, 94.8, 94.6])

    points = client.get("/api/metrics/trend", headers=as_user()).json()["points"]

    assert points[0]["date"] == (SEED_START_DATE - timedelta(days=3)).isoformat()
    assert points[0]["week"] == -1
    # Before week 0 the goal line does not exist -- it is not extrapolated back.
    assert points[0]["goal"] is None


def test_the_trend_endpoint_is_empty_with_no_goal_and_no_logs(client):
    assert client.get("/api/metrics/trend", headers=as_user()).json()["points"] == []


def test_the_trend_endpoint_works_without_a_goal(client):
    seed_weights(client, date.today() - timedelta(days=3), [94.0, 93.8, 93.9, 93.6])

    body = client.get("/api/metrics/trend", headers=as_user()).json()

    assert body["goal_id"] is None
    assert all(p["goal"] is None for p in body["points"])
    assert any(p["trend"] is not None for p in body["points"])


# --- the encouraging metrics ---------------------------------------------


def test_the_summary_reports_pace_against_the_goal_line(client):
    """Pace is trend minus goal line, and the copy never goes red."""
    today = date.today()
    start = today - timedelta(days=28)
    client.post(
        "/api/goals",
        json={
            "start_date": start.isoformat(),
            "start_weight_kg": 94.0,
            "target_weight_kg": 80.5,
            "target_date": (start + timedelta(days=294)).isoformat(),
        },
        headers=as_user(),
    )
    # Well ahead of a -0.43%/week line after four weeks.
    seed_weights(client, today - timedelta(days=6), [90.0] * 7)

    body = client.get("/api/metrics/summary", headers=as_user()).json()

    assert body["pace"] == "ahead"
    assert "ahead of plan" in body["pace_text"]
    assert body["current_week"] == 4
    assert body["progress_pct"] > 0


def test_falling_behind_stays_encouraging(client):
    """§3.6: no red, no 'off track'. The copy acknowledges the trend instead."""
    today = date.today()
    start = today - timedelta(days=28)
    client.post(
        "/api/goals",
        json={
            "start_date": start.isoformat(),
            "start_weight_kg": 94.0,
            "target_weight_kg": 80.5,
            "target_date": (start + timedelta(days=294)).isoformat(),
        },
        headers=as_user(),
    )
    seed_weights(client, today - timedelta(days=6), [95.0] * 7)

    body = client.get("/api/metrics/summary", headers=as_user()).json()

    assert body["pace"] == "behind"
    assert body["pace_text"] in (
        "trend's still pointed the right way",
        "worth a look at the last few weeks",
    )


def test_the_streak_keys_on_calories_not_on_row_existence(client):
    """Weight arrives from the scale by itself; logging food is the part the
    user actually controls."""
    today = date.today()
    for offset in range(3):
        client.post(
            "/api/daily",
            json={
                "date": (today - timedelta(days=offset)).isoformat(),
                "weight_kg": 93.0,
                "calories": 2100 if offset < 2 else None,
            },
            headers=as_user(),
        )

    body = client.get("/api/metrics/summary", headers=as_user()).json()
    assert body["logging_streak"] == 2


def test_checkpoint_progress_leaves_the_future_unanswered(client):
    """A checkpoint that has not happened yet is a question, not a failure."""
    # Relative to the clock: the seed goal's own first checkpoint has passed.
    start = date.today()
    goal = client.post(
        "/api/goals",
        json={
            "start_date": start.isoformat(),
            "start_weight_kg": SEED_START_WEIGHT,
            "target_date": (start + timedelta(weeks=42)).isoformat(),
            "target_weight_kg": SEED_TARGET_WEIGHT,
            "checkpoints": [
                {"week_number": w, "target_weight_kg": kg} for w, kg in SEED_CHECKPOINTS
            ],
        },
        headers=as_user(),
    )
    assert goal.status_code == 201

    body = client.get("/api/metrics/summary", headers=as_user()).json()

    assert len(body["checkpoints"]) == 3
    assert all(c["reached"] is None for c in body["checkpoints"])
    assert all(c["is_past"] is False for c in body["checkpoints"])


def test_notes_resurface_newest_first(client, sync_session):
    create_seed_goal(client)
    user = sync_session.scalars(select(User)).one()
    sync_session.add_all(
        [
            ProgressEntry(user_id=user.id, date=date(2026, 9, 20), notes="jeans looser"),
            ProgressEntry(user_id=user.id, date=date(2026, 10, 4), notes="  "),
            ProgressEntry(user_id=user.id, date=date(2026, 10, 11), notes="belt notch"),
        ]
    )
    sync_session.commit()

    notes = client.get("/api/metrics/summary", headers=as_user()).json()["notes"]

    assert [n["text"] for n in notes] == ["belt notch", "jeans looser"]


def test_the_summary_is_honest_with_no_goal(client):
    body = client.get("/api/metrics/summary", headers=as_user()).json()

    assert body["pace_text"] == "no goal set yet"
    assert body["progress_pct"] is None
    assert body["personal_best"] is False


# --- the boundary ---------------------------------------------------------


def test_a_goal_belonging_to_someone_else_is_a_404(client):
    """404 rather than 403 everywhere: never confirm that another user's id
    exists."""
    goal = create_seed_goal(client, USER_A)

    assert (
        client.get(
            f"/api/goals/{goal['id']}/checkpoints", headers=as_user(USER_B)
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/goals/{goal['id']}", json={"notes": "mine now"}, headers=as_user(USER_B)
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/checkpoints/{goal['checkpoints'][0]['id']}",
            json={"target_weight_kg": 70.0},
            headers=as_user(USER_B),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/checkpoints/{goal['checkpoints'][0]['id']}", headers=as_user(USER_B)
        ).status_code
        == 404
    )


def test_each_user_gets_their_own_goal_line(client):
    create_seed_goal(client, USER_A)
    client.post(
        "/api/goals",
        json={
            "start_date": "2026-09-14",
            "start_weight_kg": 72.0,
            "target_weight_kg": 65.0,
            "target_date": "2027-07-05",
        },
        headers=as_user(USER_B),
    )

    a = client.get("/api/goals", headers=as_user(USER_A)).json()
    b = client.get("/api/goals", headers=as_user(USER_B)).json()

    assert len(a) == 1 and len(b) == 1
    assert a[0]["start_weight_kg"] == 94.0
    assert b[0]["start_weight_kg"] == 72.0
    assert b[0]["checkpoints"] == []


def test_two_users_can_each_hold_an_active_goal(client, sync_session):
    """The 'one active goal' index is per user; it must not become a race for a
    single global slot."""
    client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user(USER_A))
    response = client.post("/api/goals", json=SEED_GOAL_BODY, headers=as_user(USER_B))

    assert response.status_code == 201
    active = sync_session.scalars(select(Goal).where(Goal.is_active.is_(True))).all()
    assert len(active) == 2


# --- reset ----------------------------------------------------------------


def test_resetting_a_goal_keeps_every_measurement(client, sync_session):
    """The whole promise of the reset: the plan goes, the data does not."""
    goal = create_seed_goal(client)
    seed_weights(client, SEED_START_DATE, [95.0, 94.8, 94.6])
    client.patch(
        f"/api/daily/{SEED_START_DATE.isoformat()}/flags",
        json={"weight_excluded": True},
        headers=as_user(),
    )

    response = client.delete(f"/api/goals/{goal['id']}", headers=as_user())

    assert response.status_code == 204
    assert client.get("/api/goals", headers=as_user()).json() == []

    days = client.get("/api/daily", headers=as_user()).json()
    assert len(days) == 3
    assert [d["weight_kg"] for d in days] == [95.0, 94.8, 94.6]
    # Including which values were switched off by hand.
    assert days[0]["weight_excluded"] is True


def test_resetting_takes_the_checkpoints_with_it(client, sync_session):
    goal = create_seed_goal(client)
    assert len(goal["checkpoints"]) == 3

    client.delete(f"/api/goals/{goal['id']}", headers=as_user())

    assert sync_session.scalars(select(Checkpoint)).all() == []


def test_the_same_goal_can_be_rebuilt_afterwards(client):
    """Retyping the original start date gives the original line back, because
    nothing the line is drawn from was ever stored."""
    first = create_seed_goal(client)
    before = client.get("/api/metrics/trend", headers=as_user()).json()["points"]

    client.delete(f"/api/goals/{first['id']}", headers=as_user())
    create_seed_goal(client)
    after = client.get("/api/metrics/trend", headers=as_user()).json()["points"]

    assert [p["goal"] for p in before] == [p["goal"] for p in after]


def test_a_progress_entry_survives_the_reset_detached(client, sync_session):
    """An entry is a measurement of a body on a date. It does not stop being
    true because the plan it was filed under is gone."""
    goal = create_seed_goal(client)
    user = sync_session.scalars(select(User)).one()
    sync_session.add(
        ProgressEntry(
            user_id=user.id,
            goal_id=goal["id"],
            date=date(2026, 9, 20),
            notes="jeans looser",
        )
    )
    sync_session.commit()

    assert client.delete(f"/api/goals/{goal['id']}", headers=as_user()).status_code == 204

    sync_session.expire_all()
    entry = sync_session.scalars(select(ProgressEntry)).one()
    assert entry.goal_id is None
    assert entry.notes == "jeans looser"


def test_resetting_someone_elses_goal_is_a_404(client, sync_session):
    goal = create_seed_goal(client, USER_A)

    assert (
        client.delete(f"/api/goals/{goal['id']}", headers=as_user(USER_B)).status_code
        == 404
    )
    assert len(sync_session.scalars(select(Goal)).all()) == 1
