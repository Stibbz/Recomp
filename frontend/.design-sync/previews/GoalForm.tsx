import { GoalForm } from "health-frontend";

/* The goal editor. Every rate on screen is derived from the checkpoints as you
 * type -- no field holds a weekly rate, because the rate is an output of the
 * ladder, never a stored constant (BUILD_SPEC §3.5). All local state, so it
 * renders faithfully without a server. */

type Checkpoint = {
  id: number;
  goal_id: number;
  week_number: number;
  is_major: boolean;
  target_weight_kg: number | null;
  target_bodyfat_pct: number | null;
  visual_goal_text: string | null;
};

const checkpoint = (
  id: number,
  week_number: number,
  target_weight_kg: number,
  is_major: boolean,
  visual_goal_text: string | null = null,
): Checkpoint => ({
  id,
  goal_id: 1,
  week_number,
  is_major,
  target_weight_kg,
  target_bodyfat_pct: null,
  visual_goal_text,
});

const EXISTING = {
  id: 1,
  // A named plan, so the two cells differ in the field that was just added:
  // New shows the placeholder, Editing shows a name someone actually chose.
  name: "Slow cut",
  start_date: "2025-07-07",
  start_weight_kg: 88.4,
  target_weight_kg: 80.0,
  target_date: "2025-12-22",
  start_bodyfat_pct: 22.0,
  target_bodyfat_pct: 15.0,
  notes: "Slow cut. Hold the lifts, lose the waist.",
  kcal_per_kg: 7700,
  tdee_rolling_weeks: 8,
  photo_interval_weeks: 4,
  major_checkpoint_interval_weeks: 4,
  is_active: true,
  ended_at: null,
  checkpoints: [
    checkpoint(1, 4, 86.9, true, "Waistband sits easier"),
    checkpoint(2, 8, 85.4, false),
    checkpoint(3, 12, 83.9, true, "Shoulders start to separate"),
    checkpoint(4, 16, 82.4, false),
    checkpoint(5, 20, 81.0, true),
    checkpoint(6, 24, 80.0, false),
  ],
  segments: [
    { start_week: 0, end_week: 12, start_weight_kg: 88.4, end_weight_kg: 83.9, weekly_rate: -0.375 },
    { start_week: 12, end_week: 24, start_weight_kg: 83.9, end_weight_kg: 80.0, weekly_rate: -0.325 },
  ],
};

const noop = () => {};

/** A fresh goal: the ladder is suggested from the defaults before anything is
 *  typed, and the implied weekly rate updates as the target moves. */
export const New = () => <GoalForm goal={null} onLeave={noop} onReload={noop} />;

/** Editing a live goal, with a six-rung checkpoint ladder and two segments at
 *  different rates. */
export const Editing = () => (
  <GoalForm goal={EXISTING} onLeave={noop} onReload={noop} />
);
