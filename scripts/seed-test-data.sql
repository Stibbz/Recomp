-- One-off: build the test dataset, then take the backfill back out of real data.
--
-- Run once, on 2026-09-10, against data/app.db. Kept because what it did is
-- worth being able to read later, not because it is meant to be run again --
-- a second run would copy a real account that no longer holds these dates.
--
--   sqlite3 data/app.db < scripts/seed-test-data.sql
--
-- Context: a Shortcut backfill pushed 2026-03-10..2026-09-10 into the real
-- account (81 rows it did not have before; the three days it overlapped came
-- back byte-identical). The test set is the 2026-03-10..2026-05-01 slice of
-- that, copied under a shadow user; the real account then goes back to exactly
-- the three days it held that morning.
--
-- The shadow is what `deps.current_user` serves while `users.sandbox_active`
-- is set. Isolation is the `user_id` scoping every table already has.

BEGIN;

-- The shadow may already exist: throwing the switch once creates it empty.
INSERT OR IGNORE INTO users (
  authentik_username, display_name, theme_pref, show_bodyfat,
  sandbox_active, sandbox_of_user_id, created_at, updated_at
)
SELECT
  authentik_username || '#sandbox', display_name, theme_pref, show_bodyfat,
  -- IsoDateTime columns are ISO-8601 TEXT with an offset, as the app writes
  -- them; `datetime('now')` would store a shape nothing else in the table has.
  0, id,
  strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now'),
  strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now')
FROM users
WHERE authentik_username = 'Stibbz';

-- Start from empty whatever was there, so the copy below is the whole set.
-- Order matters: progress entries reference goals.
DELETE FROM daily_logs
WHERE user_id = (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox');
DELETE FROM progress_entries
WHERE user_id = (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox');
DELETE FROM checkpoints
WHERE user_id = (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox');
DELETE FROM goals
WHERE user_id = (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox');

-- The measurement history: the window, and only the window.
INSERT INTO daily_logs (
  user_id, date, weight_kg, calories, weight_source, calories_source,
  weight_excluded, calories_excluded, created_at, updated_at
)
SELECT
  (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox'),
  d.date, d.weight_kg, d.calories, d.weight_source, d.calories_source,
  d.weight_excluded, d.calories_excluded, d.created_at, d.updated_at
FROM daily_logs d
JOIN users u ON u.id = d.user_id
WHERE u.authentik_username = 'Stibbz'
  AND d.date BETWEEN '2026-03-10' AND '2026-05-01';

-- The plan is copied whole, dates included. Clipping it to the window would
-- move start_date, and every week number and the goal line with it.
INSERT INTO goals (
  user_id, name, start_date, start_weight_kg, target_weight_kg, target_date,
  start_bodyfat_pct, target_bodyfat_pct, notes, kcal_per_kg,
  tdee_rolling_weeks, photo_interval_weeks, major_checkpoint_interval_weeks,
  is_active, ended_at, created_at, updated_at
)
SELECT
  (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox'),
  g.name, g.start_date, g.start_weight_kg, g.target_weight_kg, g.target_date,
  g.start_bodyfat_pct, g.target_bodyfat_pct, g.notes, g.kcal_per_kg,
  g.tdee_rolling_weeks, g.photo_interval_weeks, g.major_checkpoint_interval_weeks,
  g.is_active, g.ended_at, g.created_at, g.updated_at
FROM goals g
JOIN users u ON u.id = g.user_id
WHERE u.authentik_username = 'Stibbz';

-- Checkpoints hang off the copied goal, matched back to it by start_date --
-- one goal per account here, and start_date is what the week numbering keys
-- off, so it identifies the copy unambiguously.
INSERT INTO checkpoints (
  user_id, goal_id, week_number, is_major, target_weight_kg,
  target_bodyfat_pct, visual_goal_text, photo_angles_required,
  created_at, updated_at
)
SELECT
  (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox'),
  (SELECT sb.id FROM goals sb
     JOIN users su ON su.id = sb.user_id
     WHERE su.authentik_username = 'Stibbz#sandbox'
       AND sb.start_date = rg.start_date),
  c.week_number, c.is_major, c.target_weight_kg,
  c.target_bodyfat_pct, c.visual_goal_text, c.photo_angles_required,
  c.created_at, c.updated_at
FROM checkpoints c
JOIN users u ON u.id = c.user_id
JOIN goals rg ON rg.id = c.goal_id
WHERE u.authentik_username = 'Stibbz';

-- Photos are deliberately not copied: the rows are cheap, the files are not,
-- and a half-copied <user_id>/<entry_id>/ tree is worse than no pictures.
-- Progress entries come across without them, so their photo lists read empty.
INSERT INTO progress_entries (
  user_id, goal_id, date, weight_kg, bodyfat_pct, waist_cm, chest_cm,
  biceps_cm, notes, created_at, updated_at
)
SELECT
  (SELECT id FROM users WHERE authentik_username = 'Stibbz#sandbox'),
  (SELECT sb.id FROM goals sb
     JOIN users su ON su.id = sb.user_id
     WHERE su.authentik_username = 'Stibbz#sandbox'
       AND sb.start_date = rg.start_date),
  p.date, p.weight_kg, p.bodyfat_pct, p.waist_cm, p.chest_cm,
  p.biceps_cm, p.notes, p.created_at, p.updated_at
FROM progress_entries p
JOIN users u ON u.id = p.user_id
LEFT JOIN goals rg ON rg.id = p.goal_id
WHERE u.authentik_username = 'Stibbz'
  AND p.date BETWEEN '2026-03-10' AND '2026-05-01';

-- Real data back to the three days it held before the backfill. Scoped to the
-- real row, which is why this has to run after the copy above and not before.
DELETE FROM daily_logs
WHERE user_id = (SELECT id FROM users WHERE authentik_username = 'Stibbz')
  AND date < '2026-09-08';

COMMIT;
