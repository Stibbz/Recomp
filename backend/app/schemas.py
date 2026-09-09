from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

THEMES = ("system", "light", "dark")


class GoalSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    start_date: date
    target_date: date
    start_weight_kg: float
    target_weight_kg: float


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    authentik_username: str
    email: str | None = None
    display_name: str | None = None
    theme_pref: str
    show_bodyfat: bool
    active_goal: GoalSummary | None = None


class MePatch(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    theme_pref: Literal["system", "light", "dark"] | None = None
    show_bodyfat: bool | None = None


class TokenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str | None = None
    created_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None


class TokenCreate(BaseModel):
    label: str | None = Field(default=None, max_length=80)


class TokenCreated(TokenOut):
    #: Returned exactly once, at creation. Only the SHA-256 hash is stored.
    token: str


class IngestEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    received_at: datetime
    status: str
    http_status: int
    payload_bytes: int | None = None
    parse_error: str | None = None
    dates_written: str | None = None


class DailyLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: date
    weight_kg: float | None = None
    calories: float | None = None
    weight_source: str | None = None
    calories_source: str | None = None


class DailyLogIn(BaseModel):
    """Manual entry. Unlike ingest, an explicit null CLEARS the field -- which is
    the whole point of having a separate write path (§5.4)."""

    date: date
    weight_kg: float | None = None
    calories: float | None = None


class ImportOut(BaseModel):
    days_written: int
    dates: list[date]
    errors: list[str]


class WeeklyTdeeOut(BaseModel):
    iso_year: int
    iso_week: int
    midpoint_date: date | None = None
    days_with_weight: int
    days_with_calories: int
    n_complete: int
    avg_weight_kg: float | None = None
    avg_calories: float | None = None
    confidence: str
    tdee: float | None = None
    interval_days: int | None = None


class TdeeOut(BaseModel):
    #: Null until a full rolling window of GOOD weeks exists -- never a rolling
    #: average computed from three noisy points presented as though reliable.
    value: float | None = None
    reason: str | None = None
    have: int
    need: int
    kcal_per_kg: float
    weeks: list[WeeklyTdeeOut]


class IngestStatusOut(BaseModel):
    last_success_at: datetime | None = None
    hours_since_success: float | None = None
    #: True when nothing has landed for longer than the staleness window, which
    #: is what the TDEE screen's banner keys on (§5.5).
    stale: bool
    stale_after_hours: int
    tokens: list[TokenOut]
    recent_events: list[IngestEventOut]
