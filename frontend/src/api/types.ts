export interface GoalSummary {
  id: number;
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

export interface Tdee {
  value: number | null;
  reason: string | null;
  have: number;
  need: number;
  kcal_per_kg: number;
  weeks: WeeklyTdee[];
}

export interface DailyLog {
  date: string;
  weight_kg: number | null;
  calories: number | null;
  weight_source: string | null;
  calories_source: string | null;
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
