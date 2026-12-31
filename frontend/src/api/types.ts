export interface GoalSummary {
  id: number;
  name: string | null;
  start_date: string;
  target_date: string;
  start_weight_kg: number;
  target_weight_kg: number;
}

export interface Me {
  id: number;
  authentik_username: string;
  email: string | null;
  display_name: string | null;
  theme_pref: "system" | "light" | "dark";
  show_bodyfat: boolean;
  active_goal: GoalSummary | null;
  /** Whether the test-dataset controls exist at all. Config, not user state. */
  sandbox_available: boolean;
  /** Whether what you are looking at right now IS the test dataset. */
  sandbox_active: boolean;
}

export type Confidence = "good" | "fair" | "low";

export interface WeeklyTdee {
  iso_year: number;
  iso_week: number;
  midpoint_date: string | null;
  days_with_weight: number;
  days_with_calories: number;
  n_complete: number;
  avg_weight_kg: number | null;
  avg_calories: number | null;
  confidence: Confidence;
  tdee: number | null;
  interval_days: number | null;
}

export interface TdeePoint {
  date: string;
  value: number | null;
  margin: number | null;
  trust: number;
}

/** The goal's first fortnight: what the water marks were read from, and the
 *  start weight that fortnight would have chosen. */
export interface OpeningWindow {
  start: string;
  end: string;
  weigh_ins: number;
  mean_weight_kg: number | null;
  min_weight_kg: number | null;
  max_weight_kg: number | null;
  stated_start_kg: number | null;
  suggested_start_kg: number | null;
  complete: boolean;
}

export interface Tdee {
  value: number | null;
  margin: number | null;
  trust: number;
  measured_value: number | null;
  measured_margin: number | null;
  seed_value: number | null;
  mean_calories: number | null;
  slope_kg_per_day: number | null;
  intake_days: number;
  weigh_ins: number;
  span_days: number;
  window_weeks: number;
  reason: string | null;
  water_warning: string[];
  opening: OpeningWindow | null;
  kcal_per_kg: number;
  weeks: WeeklyTdee[];
  history: TdeePoint[];
}

export type CellState =
  | "counted"
  | "suspect"
  | "excluded_auto"
  | "excluded_manual";

export interface DailyLog {
  date: string;
  weight_kg: number | null;
  calories: number | null;
  weight_source: string | null;
  calories_source: string | null;
  weight_excluded: boolean;
  calories_excluded: boolean;
  weight_state: CellState | null;
  calories_state: CellState | null;
  weight_note: string | null;
  calories_note: string | null;
}

export interface Checkpoint {
  id: number;
  goal_id: number;
  week_number: number;
  is_major: boolean;
  target_weight_kg: number | null;
  target_bodyfat_pct: number | null;
  visual_goal_text: string | null;
}

/** Implied by the checkpoints, never stored — see BUILD_SPEC §3.5. */
export interface Segment {
  start_week: number;
  end_week: number;
  start_weight_kg: number;
  end_weight_kg: number;
  weekly_rate: number;
}

export interface Goal {
  id: number;
  name: string | null;
  start_date: string;
  start_weight_kg: number;
  target_weight_kg: number;
  target_date: string;
  start_bodyfat_pct: number | null;
  target_bodyfat_pct: number | null;
  notes: string | null;
  kcal_per_kg: number;
  tdee_rolling_weeks: number;
  photo_interval_weeks: number;
  major_checkpoint_interval_weeks: number;
  is_active: boolean;
  ended_at: string | null;
  checkpoints: Checkpoint[];
  segments: Segment[];
}

export type Angle = "front" | "side" | "back";

export interface Photo {
  id: number;
  angle: Angle;
  width: number | null;
  height: number | null;
  bytes: number | null;
  created_at: string;
}

export interface ProgressEntry {
  id: number;
  goal_id: number | null;
  date: string;
  weight_kg: number | null;
  bodyfat_pct: number | null;
  waist_cm: number | null;
  chest_cm: number | null;
  biceps_cm: number | null;
  notes: string | null;
  updated_at: string;
  photos: Photo[];
}

export type CheckinKind = "start" | "checkpoint" | "target";
export type CheckinStatus = "done" | "due" | "overdue" | "upcoming";

/** One of the plan's own anchors — start, a checkpoint, the target — and
 *  whether its mandatory check-in has been made. Derived per request from the
 *  goal's dates; nothing about a check-in is stored. */
export interface Checkin {
  kind: CheckinKind;
  label: string;
  week: number;
  date: string;
  checkpoint_id: number | null;
  target_weight_kg: number | null;
  measured_weight_kg: number | null;
  entry_id: number | null;
  entry_date: string | null;
  photos: number;
  status: CheckinStatus;
  days_until: number;
  period_weeks: number;
}

export interface TrendPoint {
  date: string;
  raw: number | null;
  trend: number | null;
  goal: number | null;
  week: number;
}

export interface Trend {
  start_date: string | null;
  goal_id: number | null;
  points: TrendPoint[];
}

export interface CheckpointProgress {
  checkpoint: Checkpoint;
  date: string;
  target_weight_kg: number | null;
  trend_at_week: number | null;
  reached: boolean | null;
  is_past: boolean;
}

export interface Note {
  date: string;
  text: string;
}

export interface Summary {
  as_of: string;
  logging_streak: number;
  trend_now: number | null;
  direction: "down" | "steady" | "up";
  direction_delta_kg: number | null;
  direction_text: string;
  progress_pct: number | null;
  personal_best: boolean;
  pace: "ahead" | "on_pace" | "behind";
  pace_delta_kg: number | null;
  pace_text: string;
  consistency: number | null;
  current_week: number | null;
  checkpoints: CheckpointProgress[];
  checkins: Checkin[];
  notes: Note[];
}

export interface IngestToken {
  id: number;
  label: string | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface IngestEvent {
  id: number;
  received_at: string;
  status: string;
  http_status: number;
  payload_bytes: number | null;
  parse_error: string | null;
  dates_written: string | null;
}

export interface IngestStatus {
  last_success_at: string | null;
  hours_since_success: number | null;
  stale: boolean;
  stale_after_hours: number;
  tokens: IngestToken[];
  recent_events: IngestEvent[];
}

export interface ImportResult {
  days_written: number;
  dates: string[];
  errors: string[];
}
