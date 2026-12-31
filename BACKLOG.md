# Backlog — gaps between the API and the UI

What exists on one side of the wire and not the other, as of the dark-first
palette commit. `BUILD_SPEC.md` stays authoritative for *what the app is*; this
file only records **what is built but unreached, and what is drawn but unbacked**.

Every claim here was checked against the code, not inferred from the spec.

## Decisions already taken

- **Macros and steps come later.** When they land, the macro rings, macro bars
  and nutrient rows from the design land with them — not before. See
  [Deferred](#deferred-until-macros--steps-exist).
- **No "Log Foods" and no "Add Weight" buttons.** The design shows both; neither
  is wanted. Weight arrives by ingest, and entries are added from Progress.
- **Kilograms, everywhere.** The design mocks up `180.0 lbs`. Ignore it. There
  is no unit preference and none is planned.

---

## 1. The API provides it; the UI never shows it

### 1.1 Endpoints that exist and are never called

| Endpoint | What it does | Why it's unreached |
|---|---|---|
| `POST /api/daily` | Create or overwrite one day's weight/calories | There is no hand-entry path for a *day*. `EntryForm` writes `/api/progress`, which is a different record. If ingest misses a day, the only repair is the CSV import. |
| `DELETE /api/daily/{day}` | Remove a day outright | The Data screen only toggles exclusion flags. Nothing can delete a row. |
| `PATCH /api/checkpoints/{id}`, `POST /api/goals/{id}/checkpoints`, `DELETE /api/checkpoints/{id}` | Edit single checkpoints | `GoalForm` now sends the whole ladder inside the goal's own POST or PATCH, so a plan is saved entirely or not at all. |
| `GET /api/me/tokens` | List ingest tokens | Redundant: `GET /api/me/ingest-status` already returns `tokens`, and that is what Settings reads. |

**Worth deciding:** is `POST /api/daily` / `DELETE /api/daily/{day}` a missing
feature or a dead route? A "fix this day by hand" affordance on the Data screen
is the obvious home for both, and **needs a design** — the Data grid currently
has exactly one gesture (tap to toggle) and this would be a second.

### 1.2 Fields sent on every response and never rendered

Twenty-five in total. Grouped by whether they're worth surfacing.

**Genuinely interesting — these explain the number the app is built around:**

| Field | On | Why it matters |
|---|---|---|
| `reason` | `Tdee` | Free-text explanation of *why* the estimate is what it is. Completely invisible today. Probably the single highest-value unused field. |
| `slope_kg_per_day` | `Tdee` | The Theil–Sen slope — the input that makes TDEE rise above intake. §3.4's "losing weight makes the slope negative" is currently something the user must take on faith. |
| `mean_calories` | `Tdee` | The other half of the arithmetic. |
| `span_days` | `Tdee` | How much history the estimate rests on. |
| `seed_value` | `Tdee` | The bodyweight-only starting estimate, i.e. what the number was before it was measured. |
| `avg_calories`, `days_with_weight`, `days_with_calories` | `WeeklyTdee` | The weekly table shows `n_complete` and a confidence dot but not the averages behind them. |

→ **Done** (31 Dec 2026), except the weekly averages of calories and day counts:
"How this number is made" on the TDEE screen shows the rest.

**Configuration the API accepts but the UI can't change:**

| Field | On | Note |
|---|---|---|
| `kcal_per_kg` | `Goal` | Defaults to 7700. Editable via `PATCH /api/goals/{id}`, but no control exists. |
| `tdee_rolling_weeks` | `Goal` | Migration `0002` moved it 6 → 8. Invisible and uneditable. |
| `photo_interval_weeks` | `Goal` | Nothing reads it. |
| `start_bodyfat_pct`, `target_bodyfat_pct` | `Goal` | `GoalForm` never offers them, though `EntryForm` does record per-entry body fat. **Inconsistent** — see §3. |

→ **Needs a design** only if you want them user-editable. An "advanced" group in
`GoalForm` is the natural place. Otherwise, consider dropping them from the
schema rather than leaving them as settable-but-unreachable.

**Plumbing — no design needed, likely fine as-is:**

`display_name` (Me) · `is_active`, `ended_at` (Goal) · `direction_delta_kg`,
`as_of` (Summary) · `midpoint_date` (WeeklyTdee) · `bytes`, `created_at` (Photo)
· `goal_id` (ProgressEntry) · `stale_after_hours` (IngestStatus) ·
`payload_bytes`, `dates_written`, `http_status` (IngestEvent)

Most are harmless. Two stand out:

- **`Me.active_goal` is dead payload.** A whole `GoalSummary` is serialised on
  every `/api/me` call and never read — the frontend fetches `/api/goals`
  instead. Either read it (and skip the second request) or stop sending it.
- **`ended_at` / `is_active` suggest goals can be *ended*.** The UI can only
  delete them. If ending is a real concept, it has no surface; if it isn't, the
  columns are misleading.

### 1.3 Dead backend code

- **`services/goalline.py::goal_series()`** — has two passing tests and **zero
  production callers**. `routers/metrics.py` imports `goal_weight_at` and builds
  the series itself. Not a drift risk (both sit on the same primitive), but the
  tests give false confidence that a shipped path is covered. Delete it, or use
  it in `metrics.py` and delete the inline loop.

---

## 2. The UI defines it; nothing backs it

Short list — the app is tight. Nothing here is user-visible breakage.

Nothing at the moment: the unused class names, the needless export and the tokens
for a dashboard that was never built went with the redesign of 31 Dec 2026.

---

## 3. Inconsistencies and things that don't quite add up

1. **Body fat is recorded per entry but absent from the goal.**
   `EntryForm` collects `bodyfat_pct` behind a disclosure, and `Goal` has
   `start_bodyfat_pct` / `target_bodyfat_pct` columns — but `GoalForm` never
   asks for them, and nothing ever displays a body-fat trend. So the app
   collects a measurement it never uses for anything, and stores goal fields it
   never fills. Either close the loop (a body-fat trend, a body-fat target) or
   admit it's write-only. `trust.ts`'s sibling comment already says home scales
   are "wildly imprecise… only worth reading as a direction over months", which
   argues for a sparkline, not a target.

2. ~~**`n_complete` is still shown**~~ Dropped. The week's mark stays, with a line
   saying that it only describes the week and that every week counts.

3. **Two different "this day doesn't count" mechanisms.**
   Exclusion flags (`weight_excluded` / `calories_excluded`, user state, which
   ingest must never overwrite) and `DELETE /api/daily/{day}` (destroys the
   row). Only the first has a UI. If the second is ever surfaced, the difference
   between "switched off" and "deleted" needs to be obvious, or people will
   destroy data meaning to hide it.

4. **The goal line is rebuilt per-day in the router** while a tested
   `goal_series()` sits unused (§1.3). Same output today; two places to change
   tomorrow.

5. **`GET /api/me/tokens` vs `ingest-status.tokens`** — two routes to the same
   list, one of them unused. Pick one.

6. **The design system's harness only ever renders light.** Now that dark is the
   `:root` fallback, every preview screenshot and every grade describes the
   *secondary* palette. `.ds-sync/dark-check.mjs` exists to cover this but has
   to be re-created after each script restage. See
   `frontend/.design-sync/NOTES.md`.

---

7. **Switching a value off changes TDEE and not the trend.** The Data tab says so
   ("leave it out of the TDEE calculation"), but a mistyped 915 still bends the
   weight line. Leaving switched-off values out of the trend too would blank its
   first days when the opening water weight is switched off. **Needs a decision.**

8. **Goals saved before 31 Dec 2026 from east of Greenwich end a day early.**
   Opening Edit goal and saving once puts the end date right.

---

## Deferred until macros & steps exist

Do not build these before the data does. When the schema grows
protein/fat/carb/fiber and steps, all of this lands together:

**Ingest and storage are done** (migration `0006`). The phones post the
metric-named payload and `daily_metrics` is accumulating carbs/protein/fat/fiber
/sugar/steps now, so by the time the screens are built there is a real history
behind them rather than an empty table. Nothing reads it yet — that is the rest
of this list.

- **Backend first:** ~~columns or a `daily_nutrition` table, an alembic
  migration, `healthexport.py` parsing~~ — done; what remains is macro targets
  on `Goal`, and endpoints. Remember
  the house rule — every derived number is computed server-side, so "grams
  left", "% split" and the weekly averages are the API's job, not the screen's.
- **Then the components**, all of which already have a design in the Claude
  Design project (`templates/nutrition-dashboard`): `MacroRing`, `MacroBar`,
  `NutrientRow`.
- **Then the tokens**, which are specified in that project's
  `tokens-proposal.md` and deliberately not yet applied: `--macro-protein`,
  `--macro-fat`, `--macro-carb`, `--macro-none`.
- **And the red-rule amendment that comes with them.** `--macro-carb` is
  reddish. The proposal's argument is that macros are composition, not
  judgement, so no macro colour implies failure. If you accept it, add that
  sentence to the rule in `CLAUDE.md` and `tokens.css` — don't silently weaken
  the existing one.

## Elements that still need a design

Ranked by how much they'd add:

1. ~~**"How this number is made"**~~ (done) — a TDEE disclosure absorbing `reason`,
   `slope_kg_per_day`, `mean_calories`, `span_days`, `seed_value` and the weekly
   averages. Highest value: it turns the app's central number from an assertion
   into an argument.
2. **The dashboard itself** — stat header, range tabs, energy-balance bars,
   metric cards, habit grids, toggles. Designed already; blocked only on range
   params and two user-pref columns.
3. **Fix-a-day-by-hand** on the Data screen — unlocks `POST /api/daily` and
   `DELETE /api/daily/{day}`, and needs a clear distinction from exclusion.
4. **Advanced goal settings** — `kcal_per_kg`, `tdee_rolling_weeks`,
   `photo_interval_weeks`, and the body-fat targets, if they're to be real.
5. **A body-fat trend** — or a decision to stop collecting it.
