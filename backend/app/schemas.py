from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .clock import EARLIEST_DATE, today
from .services.healthexport import (
    CALORIES_MAX,
    FUTURE_LIMIT_DAYS,
    WEIGHT_MAX_KG,
    WEIGHT_MIN_KG,
)
from .services.tdee import DEFAULT_ROLLING_WEEKS

THEMES = ("system", "light", "dark")

#: A model with a field called `date` shadows the type inside its own class body,
#: so `date | None = None` there resolves the annotation against the default and
#: fails with "unsupported operand for |: NoneType and NoneType". Aliasing the
#: union once, out here, is the cheapest way to keep the field named `date`.
OptionalDate = date | None

#: A goal is counted in whole weeks (§3.5), so a shorter one has no line at all,
#: and checkpoints stop at the same upper bound.
MIN_GOAL_WEEKS = 1
MAX_GOAL_WEEKS = 520


def _plausible(value: date) -> date:
    if value < EARLIEST_DATE:
        raise ValueError(f"date must be {EARLIEST_DATE.isoformat()} or later")
    return value


def _measured(value: date) -> date:
    """A measurement cannot come from the future. Tomorrow is allowed: a phone an
    hour ahead of the server is not an error."""
    if _plausible(value) > today() + timedelta(days=FUTURE_LIMIT_DAYS):
        raise ValueError("date must not be in the future")
    return value


MeasuredDate = Annotated[date, AfterValidator(_measured)]
OptionalMeasuredDate = MeasuredDate | None
PlanDate = Annotated[date, AfterValidator(_plausible)]


def check_goal_span(start: date, target: date) -> None:
    if target <= start:
        raise ValueError("target_date must be after start_date")
    if target < start + timedelta(weeks=MIN_GOAL_WEEKS):
        raise ValueError("a goal must last at least a week")
    if target > start + timedelta(weeks=MAX_GOAL_WEEKS):
        raise ValueError(f"a goal can last at most {MAX_GOAL_WEEKS} weeks")


class GoalSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str | None = None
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
    #: Whether the test-dataset controls exist at all (config, not user state).
    sandbox_available: bool = False
    #: Whether what you are reading right now IS the test dataset. Drives the
    #: banner, so it is deliberately separate from `sandbox_available`.
    sandbox_active: bool = False


class MePatch(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    theme_pref: Literal["system", "light", "dark"] | None = None
    show_bodyfat: bool | None = None


class SandboxToggle(BaseModel):
    enabled: bool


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
    weight_excluded: bool = False
    calories_excluded: bool = False
    #: counted | suspect | excluded_auto | excluded_manual -- what the Data tab
    #: colours each cell by. Computed per request, never stored.
    weight_state: str | None = None
    calories_state: str | None = None
    weight_note: str | None = None
    calories_note: str | None = None


class DailyFlags(BaseModel):
    """Switching a value off, per value rather than per day."""

    weight_excluded: bool | None = None
    calories_excluded: bool | None = None


class ExcludeRange(BaseModel):
    """The one-tap action behind the opening-water-weight warning."""

    from_date: date
    to_date: date
    weight: bool = True
    calories: bool = False
    #: Only these days inside the range. The warning marks single days, and the
    #: unmarked ones between them are good readings.
    dates: list[date] | None = None
    #: False puts the same stretch back, which is what Undo sends.
    excluded: bool = True


class DailyLogIn(BaseModel):
    """Manual entry. Unlike ingest, an explicit null CLEARS the field -- which is
    the whole point of having a separate write path (§5.4)."""

    date: MeasuredDate
    weight_kg: float | None = Field(default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG)
    #: No lower bound beyond zero: a fast is a real day, typed by hand.
    calories: float | None = Field(default=None, ge=0, le=CALORIES_MAX)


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


class TdeePointOut(BaseModel):
    date: date
    value: float | None = None
    margin: float | None = None
    trust: float


class OpeningWindowOut(BaseModel):
    """The goal's first fortnight — what the water marks were read from, and
    the start weight that fortnight would have chosen."""

    start: date
    end: date
    weigh_ins: int
    mean_weight_kg: float | None = None
    min_weight_kg: float | None = None
    max_weight_kg: float | None = None
    stated_start_kg: float | None = None
    suggested_start_kg: float | None = None
    complete: bool


class TdeeOut(BaseModel):
    """A number from the first usable pair, with the honesty attached.

    There is no longer an "insufficient data" state that withholds the figure.
    Early on it is mostly the bodyweight seed and the margin is enormous, which
    `trust` reports and the screen colours -- rather than six weeks of nothing.
    """

    value: float | None = None
    #: One standard deviation of `value`, in kcal/day.
    margin: float | None = None
    #: 0-1. Drives the colour of the headline and the progress bar.
    trust: float = 0.0
    #: The measurement alone, unblended, so the seed never hides the data.
    measured_value: float | None = None
    measured_margin: float | None = None
    seed_value: float | None = None
    mean_calories: float | None = None
    slope_kg_per_day: float | None = None
    intake_days: int = 0
    weigh_ins: int = 0
    span_days: int = 0
    window_weeks: int
    reason: str | None = None
    #: Dates whose weigh-in looks like opening water loss rather than fat.
    water_warning: list[date] = []
    #: Context for those marks, and the start weight the fortnight suggests.
    opening: OpeningWindowOut | None = None
    kcal_per_kg: float
    weeks: list[WeeklyTdeeOut]
    history: list[TdeePointOut] = []


class CheckpointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal_id: int
    week_number: int
    is_major: bool
    target_weight_kg: float | None = None
    target_bodyfat_pct: float | None = None
    visual_goal_text: str | None = None


class CheckpointIn(BaseModel):
    """Week 0 is the goal's own start anchor, so a checkpoint cannot sit there."""

    week_number: int = Field(ge=1, le=520)
    is_major: bool = False
    target_weight_kg: float | None = Field(
        default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG
    )
    target_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    visual_goal_text: str | None = Field(default=None, max_length=400)


class CheckpointPatch(BaseModel):
    week_number: int | None = Field(default=None, ge=1, le=520)
    is_major: bool | None = None
    target_weight_kg: float | None = Field(
        default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG
    )
    target_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    visual_goal_text: str | None = Field(default=None, max_length=400)


class SegmentOut(BaseModel):
    """The rate is derived from the anchors, never stored -- see §3.5."""

    start_week: int
    end_week: int
    start_weight_kg: float
    end_weight_kg: float
    weekly_rate: float


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str | None = None
    start_date: date
    start_weight_kg: float
    target_weight_kg: float
    target_date: date
    start_bodyfat_pct: float | None = None
    target_bodyfat_pct: float | None = None
    notes: str | None = None
    kcal_per_kg: float
    tdee_rolling_weeks: int
    photo_interval_weeks: int
    major_checkpoint_interval_weeks: int
    is_active: bool
    ended_at: datetime | None = None
    checkpoints: list[CheckpointOut] = []
    segments: list[SegmentOut] = []


def _unique_weeks(value: list[CheckpointIn] | None) -> list[CheckpointIn] | None:
    if value is not None and len({c.week_number for c in value}) != len(value):
        raise ValueError("two checkpoints sit at the same week")
    return value


class GoalIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    start_date: PlanDate
    start_weight_kg: float = Field(ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG)
    target_weight_kg: float = Field(ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG)
    target_date: date
    start_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    target_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    notes: str | None = Field(default=None, max_length=2000)
    kcal_per_kg: float = Field(default=7700, ge=1000, le=15000)
    #: Sourced from the service rather than restated: a literal here is always
    #: sent on create, so it silently overrides the column default.
    tdee_rolling_weeks: int = Field(default=DEFAULT_ROLLING_WEEKS, ge=2, le=26)
    photo_interval_weeks: int = Field(default=4, ge=1, le=52)
    major_checkpoint_interval_weeks: int = Field(default=14, ge=1, le=104)

    #: The whole ladder, saved with the goal or not at all. Left out, no
    #: checkpoints are created.
    checkpoints: list[CheckpointIn] | None = None

    _unique_weeks = field_validator("checkpoints")(_unique_weeks)

    @model_validator(mode="after")
    def span_must_be_sane(self) -> GoalIn:
        check_goal_span(self.start_date, self.target_date)
        return self


class GoalPatch(BaseModel):
    """Everything stays editable after setup -- a start weight typed from memory
    on day one should not be permanent."""

    name: str | None = Field(default=None, max_length=80)
    start_date: PlanDate | None = None
    start_weight_kg: float | None = Field(
        default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG
    )
    target_weight_kg: float | None = Field(
        default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG
    )
    target_date: date | None = None
    start_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    target_bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    notes: str | None = Field(default=None, max_length=2000)
    kcal_per_kg: float | None = Field(default=None, ge=1000, le=15000)
    tdee_rolling_weeks: int | None = Field(default=None, ge=2, le=26)
    photo_interval_weeks: int | None = Field(default=None, ge=1, le=52)
    major_checkpoint_interval_weeks: int | None = Field(default=None, ge=1, le=104)
    is_active: bool | None = None
    #: Replaces the whole ladder when sent: a week that moved or went away must
    #: not leave its old row behind.
    checkpoints: list[CheckpointIn] | None = None

    _unique_weeks = field_validator("checkpoints")(_unique_weeks)


class PhotoOut(BaseModel):
    """Metadata only. The bytes come from GET /api/photos/{id}, which checks
    ownership in the query (§6.2)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    angle: str
    width: int | None = None
    height: int | None = None
    bytes: int | None = None
    created_at: datetime


class ProgressEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal_id: int | None = None
    date: date
    weight_kg: float | None = None
    bodyfat_pct: float | None = None
    waist_cm: float | None = None
    chest_cm: float | None = None
    biceps_cm: float | None = None
    notes: str | None = None
    #: Sent back on an edit, so that one made from an old copy is refused.
    updated_at: datetime
    photos: list[PhotoOut] = []


class ProgressEntryIn(BaseModel):
    """A measurement of a body on a date. Every field but the date is optional:
    a photo-only entry is a perfectly good entry."""

    date: MeasuredDate
    weight_kg: float | None = Field(default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG)
    bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    waist_cm: float | None = Field(default=None, ge=30, le=250)
    chest_cm: float | None = Field(default=None, ge=30, le=250)
    biceps_cm: float | None = Field(default=None, ge=15, le=100)
    notes: str | None = Field(default=None, max_length=2000)


class ProgressEntryPatch(BaseModel):
    """An explicit null clears, as on a checkpoint: a waist typed into the wrong
    field has to be removable, not merely overwritable."""

    date: OptionalMeasuredDate = None
    #: The `updated_at` this edit was made from. Someone who saved in another tab
    #: meanwhile gets their version kept, and this one a 409.
    if_updated_at: datetime | None = None
    weight_kg: float | None = Field(default=None, ge=WEIGHT_MIN_KG, le=WEIGHT_MAX_KG)
    bodyfat_pct: float | None = Field(default=None, ge=1, le=70)
    waist_cm: float | None = Field(default=None, ge=30, le=250)
    chest_cm: float | None = Field(default=None, ge=30, le=250)
    biceps_cm: float | None = Field(default=None, ge=15, le=100)
    notes: str | None = Field(default=None, max_length=2000)


class TrendPointOut(BaseModel):
    date: date
    raw: float | None = None
    trend: float | None = None
    goal: float | None = None
    week: int


class TrendOut(BaseModel):
    """Both series against one date axis, so the chart never has to align them
    client-side (§7)."""

    start_date: date | None = None
    goal_id: int | None = None
    points: list[TrendPointOut]


class CheckpointProgressOut(BaseModel):
    checkpoint: CheckpointOut
    date: date
    target_weight_kg: float | None = None
    trend_at_week: float | None = None
    reached: bool | None = None
    is_past: bool


class CheckinOut(BaseModel):
    """One of the plan's own anchors, and whether it has been met.

    Derived per request from the goal's dates -- nothing about a check-in is
    stored, so correcting a start date reschedules the lot.
    """

    #: start | checkpoint | target
    kind: str
    label: str
    week: int
    date: date
    checkpoint_id: int | None = None
    target_weight_kg: float | None = None
    #: What the scale said, for the form to prefill. Never typed by hand.
    measured_weight_kg: float | None = None
    entry_id: int | None = None
    entry_date: OptionalDate = None
    photos: int = 0
    #: done | due | overdue | upcoming
    status: str
    days_until: int
    #: The stretch this check-in reports on, in weeks since the previous anchor.
    period_weeks: int


class NoteOut(BaseModel):
    date: date
    text: str


class SummaryOut(BaseModel):
    """The encouraging metrics of §3.6. Bodyfat appears in none of them."""

    as_of: date
    logging_streak: int
    trend_now: float | None = None
    #: down | steady | up
    direction: str
    direction_delta_kg: float | None = None
    direction_text: str
    progress_pct: float | None = None
    personal_best: bool
    #: ahead | on_pace | behind
    pace: str
    pace_delta_kg: float | None = None
    pace_text: str
    consistency: float | None = None
    current_week: int | None = None
    checkpoints: list[CheckpointProgressOut] = []
    #: The plan's mandatory check-ins, in week order.
    checkins: list[CheckinOut] = []
    notes: list[NoteOut] = []


class IngestStatusOut(BaseModel):
    last_success_at: datetime | None = None
    hours_since_success: float | None = None
    #: True when nothing has landed for longer than the staleness window, which
    #: is what the TDEE screen's banner keys on (§5.5).
    stale: bool
    stale_after_hours: int
    tokens: list[TokenOut]
    recent_events: list[IngestEventOut]
