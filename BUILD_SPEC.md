# Build Spec — Body Recomposition Tracker

**Status:** Built. Every phase in §11 is done; this remains the authoritative statement of what the app is.

**Reading it:** the body was written before implementation and is amended in place by **[CORRECTION]** blocks rather than silent edits, so a section and the correction that follows it must be read together — the correction wins. The `Handover §N` citations inside those blocks refer to a superseded planning document, since deleted; each quotes the text it corrects, so nothing is lost.

Appendices A and B record what the live `draak.org` stack actually looked like and how this build reconciles with it.

---

## 0. Locked decisions

| Axis | Decision |
|---|---|
| Backend | FastAPI (Python 3.12), `aiosqlite`, SQLite on a mounted volume |
| Frontend | React 18 + Vite + TypeScript, built to static assets, served by FastAPI |
| Charts | Hand-rolled SVG components. **No chart library.** |
| Goal line | Piecewise geometric interpolation through the user's own checkpoints |
| Ingest tokens | Generated from a settings page behind Authentik forward-auth |
| Auth (UI) | Authentik forward-auth via Traefik, header-derived identity |
| Auth (ingest) | Per-user bearer token, SHA-256 hashed at rest |
| Packaging | One multi-stage Dockerfile, one compose service, one named volume |
| Migrations | Alembic from commit one |
| Units | Metric internally (kg, cm, kcal). Normalize on ingest. |
| Domain | `health.draak.org` (apex `draak.org`) |

Non-goals for v1: social features, workout logging, macro tracking, meal logging, notifications/push, offline write support.

---

## 0.1 Ground rule: assess the live system first, assume nothing

**This app is joining a mature, working stack. It is a tenant, not a founder.**

Traefik, Authentik, TLS, rate limiting and security headers are already in production on `draak.org` and are already solving these problems for other services. Every piece of infrastructure configuration in this document — §4.2, §4.3, §9 — is written as **the properties that must hold**, not as configuration to paste in. In almost every case the correct implementation is *reference an existing middleware chain*, not *define a new one*.

Do Phase 0 (§11) before writing infrastructure code, and record the findings in `README.md` under a "Target system as found" heading so the next session doesn't re-discover it.

### 0.1.1 What to inventory

**Traefik**
- Version, and whether config is file-provider, Docker labels, or a CRD/dynamic mix. Match whatever the neighbouring services use — do not introduce a second style.
- The full list of defined middlewares and chains. Specifically: is there already a chain that combines security headers + rate limiting + forward-auth? What is it called? Which services use it?
- Existing rate-limit middleware: name, `average`, `burst`, `period`. **If it exists, use it.** §4.3's numbers are a suggestion for a route that has none, and 10/min is likely stricter than whatever is already there — check before overriding.
- Existing security-headers middleware: name, and whether it already strips or overwrites inbound `X-authentik-*` headers. This is the one property in §4.2 that is *not* commonly covered by a generic security-headers middleware, so verify it specifically rather than assuming a chain named `secure-headers@file` handles it.
- How router priority is handled on other multi-router services. Is priority set explicitly anywhere, or does the stack rely on rule-length defaults?
- Entrypoints, TLS cert resolver name, and how wildcard vs. per-host certs are issued for `*.draak.org`.
- The Docker network name Traefik uses to reach service containers.

**Authentik**
- Version, and the URL of the Authentik host itself (needed for §4.5's same-parent-domain requirement — confirm it is on `draak.org`).
- Whether existing protected services use a **proxy provider with forward-auth**, or OIDC per-app. If the house pattern is forward-auth, follow it. If the stack has moved to something else, follow that instead and adjust §4 accordingly.
- **The exact headers the outpost injects.** Do not trust `X-authentik-username`. Read the outpost's `authResponseHeaders` list in the Traefik middleware definition, and confirm against a live request — the cheapest way is a one-line echo service, or temporarily log all inbound headers from this app's own Phase 1 skeleton.
- Whether the outpost is embedded or a separate container, and its address.
- The existing application/provider naming convention and where new apps get registered.
- Which user objects exist for the two users, and what their `username` values actually are — these become the `users.authentik_username` values and must match exactly.
- What the outpost returns for an unauthenticated `/api/*` request: 302 or 401. §4.5 assumes 302 and handles it client-side; if the stack is already configured to 401 on API paths, the client wrapper still works but note it.

**Docker / host**
- Compose file location and layout: one big file, or per-service files with an override? Follow the existing pattern.
- Volume naming convention, and where volumes actually live on disk.
- Whether there is an existing backup job, what it covers, and whether this app's volume can simply be added to it rather than getting the bespoke script in §10.
- Host timezone and whether `TZ` is set globally for containers.
- Whether a container registry is in use or images are built on the host.
- Existing logging/monitoring: is there anything that would surface a container's stderr, or an uptime check? If so, §5.5's staleness banner may have a cheaper home.

**DNS / TLS**
- Confirm `health.draak.org` is free, and how records are created (provider, wildcard, or per-host).

### 0.1.2 The reconciliation rule

For each of §4.2 (a) header stripping, (b) router priority, (c) no published port, and §4.3 rate limiting:

1. Find whether an existing chain already provides it.
2. If yes → reference the existing chain by name. Record the name in the README. **Delete the corresponding YAML from this spec's implementation; do not add a duplicate.**
3. If partially → add only the missing middleware, and prefer extending the existing chain over creating a parallel one.
4. If no → then, and only then, define it as written here.

The one property to verify empirically regardless of what the config appears to say is header stripping, because its failure mode is silent and total. Phase 5's forged-header curl is the test that settles it.

---

## 1. Repository layout

```
voortgang/
  backend/
    app/
      main.py                 # app factory, static mount, lifespan
      config.py               # pydantic-settings
      db.py                   # engine, session, WAL pragmas
      models.py               # SQLAlchemy 2.0 declarative
      schemas.py              # pydantic request/response
      deps.py                 # current_user (header), current_user_by_token
      routers/
        me.py                 # identity, settings, token management
        goals.py
        checkpoints.py
        progress.py           # entries + photos
        daily.py              # daily_logs CRUD + paste import
        metrics.py            # TDEE, trend, goal line, encouraging metrics
        ingest.py             # POST /api/ingest
        photos.py             # authenticated photo serving
      services/
        tdee.py               # pure functions, unit-tested
        trend.py              # pure functions, unit-tested
        goalline.py           # pure functions, unit-tested
        metrics.py            # pure functions, unit-tested
        images.py             # Pillow + pillow-heif pipeline
        healthexport.py       # HAE payload parser
    alembic/
    tests/
    pyproject.toml
  frontend/
    src/
      main.tsx, App.tsx
      api/client.ts           # fetch wrapper w/ session-expiry handling
      components/
        charts/               # TrendChart, TdeeChart, Sparkline
        ui/                   # Card, Row, Button, Sheet, TabBar, Field
      screens/
        Progress.tsx, Tdee.tsx, Goal.tsx, Settings.tsx
        EntryEditor.tsx, CompareView.tsx
      styles/tokens.css
    public/
      manifest.webmanifest, icon-192.png, icon-512.png, apple-touch-icon.png
    index.html, vite.config.ts
  Dockerfile
  docker-compose.snippet.yml
  scripts/backup.sh
  README.md
```

---

## 2. Data model

Full DDL below. Differences from handover §2.4 are marked.

```sql
-- users -----------------------------------------------------------------
CREATE TABLE users (
  id                  INTEGER PRIMARY KEY,
  authentik_username  TEXT    NOT NULL UNIQUE,   -- [CORRECTION] identity key
  email               TEXT    UNIQUE,
  display_name        TEXT,
  theme_pref          TEXT    NOT NULL DEFAULT 'system',  -- system|light|dark
  show_bodyfat        INTEGER NOT NULL DEFAULT 1,
  created_at          TEXT    NOT NULL,
  updated_at          TEXT    NOT NULL
);
```

**[CORRECTION] Identity key is `authentik_username`, not `email`.** Authentik's email claim can change or be absent depending on the source; the username is the stable header value. Email is informational.

**[CORRECTION] Users are auto-provisioned.** On the first authenticated UI request for an unknown username, create the row. This is a two-person deployment behind an SSO wall that already decides who may enter; a manual user-creation step is pure friction and a source of "why does it 500 for my wife."

```sql
-- ingest tokens ---------------------------------------------------------
CREATE TABLE ingest_tokens (
  id           INTEGER PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT    NOT NULL UNIQUE,   -- sha256 hex of the raw token
  label        TEXT,                      -- "Ruben's iPhone"
  created_at   TEXT    NOT NULL,
  last_used_at TEXT,
  revoked_at   TEXT
);
CREATE INDEX ix_tokens_hash ON ingest_tokens(token_hash);
```

**[CORRECTION] Tokens are a table, not an `ingest_token_hash` column on `users`.** A column makes rotation destructive (you cannot issue a new token before retiring the old one, so the phone breaks between the two steps) and makes it impossible to run the Shortcut fallback alongside Health Auto Export. `last_used_at` also gives the settings page a "last seen" line, which is the cheapest possible ingest-health indicator.

```sql
-- goals -----------------------------------------------------------------
CREATE TABLE goals (
  id                              INTEGER PRIMARY KEY,
  user_id                         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  start_date                      TEXT    NOT NULL,      -- ISO date, local
  start_weight_kg                 REAL    NOT NULL,
  target_weight_kg                REAL    NOT NULL,
  target_date                     TEXT    NOT NULL,
  start_bodyfat_pct               REAL,
  target_bodyfat_pct              REAL,
  notes                           TEXT,
  kcal_per_kg                     REAL    NOT NULL DEFAULT 7700,
  tdee_rolling_weeks              INTEGER NOT NULL DEFAULT 6,
  photo_interval_weeks            INTEGER NOT NULL DEFAULT 4,
  major_checkpoint_interval_weeks INTEGER NOT NULL DEFAULT 14,
  is_active                       INTEGER NOT NULL DEFAULT 1,   -- [ADDED]
  ended_at                        TEXT,                          -- [ADDED]
  created_at                      TEXT NOT NULL,
  updated_at                      TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_goals_one_active
  ON goals(user_id) WHERE is_active = 1;
```

The handover's §2.4 comment promises "one active row per user; historical rows kept" but gives no column to express it. The partial unique index enforces it at the database level.

```sql
-- checkpoints -----------------------------------------------------------
CREATE TABLE checkpoints (
  id                    INTEGER PRIMARY KEY,
  user_id               INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  goal_id               INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
  week_number           INTEGER NOT NULL,
  is_major              INTEGER NOT NULL DEFAULT 0,
  target_weight_kg      REAL,
  target_bodyfat_pct    REAL,
  visual_goal_text      TEXT,
  photo_angles_required TEXT NOT NULL DEFAULT '["front","side","back"]',  -- JSON
  created_at            TEXT NOT NULL,
  updated_at            TEXT NOT NULL,
  UNIQUE(goal_id, week_number)
);
```

```sql
-- progress entries ------------------------------------------------------
CREATE TABLE progress_entries (
  id           INTEGER PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  goal_id      INTEGER REFERENCES goals(id),   -- [ADDED] nullable for pre-goal entries
  date         TEXT    NOT NULL,
  weight_kg    REAL,
  bodyfat_pct  REAL,
  waist_cm     REAL,
  chest_cm     REAL,
  notes        TEXT,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  UNIQUE(user_id, date)
);
```

**[CORRECTION] `week_number` is not stored.** The handover has it as a column. It is a pure function of `goal.start_date` and `entry.date`; storing it means every stored value silently goes stale the moment someone corrects their start date, and nothing in the app would notice. Compute on read:

```python
week_number = (entry.date - goal.start_date).days // 7   # 0-indexed; week 0 = first week
```

`checkpoints.week_number` **is** stored, correctly — there it is the definition, not a derivation.

```sql
-- photos ----------------------------------------------------------------
CREATE TABLE photos (
  id                INTEGER PRIMARY KEY,
  progress_entry_id INTEGER NOT NULL REFERENCES progress_entries(id) ON DELETE CASCADE,
  angle             TEXT    NOT NULL,   -- front|side|back|<custom for major cps>
  file_path         TEXT    NOT NULL,   -- relative to PHOTO_ROOT
  width             INTEGER,
  height            INTEGER,
  bytes             INTEGER,
  created_at        TEXT NOT NULL,
  UNIQUE(progress_entry_id, angle)
);
```

```sql
-- daily logs ------------------------------------------------------------
CREATE TABLE daily_logs (
  id              INTEGER PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date            TEXT    NOT NULL,          -- LOCAL calendar date, see §5.1
  weight_kg       REAL,
  calories        REAL,
  weight_source   TEXT,                      -- ingest|manual|import
  calories_source TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  UNIQUE(user_id, date)
);
CREATE INDEX ix_daily_user_date ON daily_logs(user_id, date);
```

```sql
-- ingest observability --------------------------------------------------
CREATE TABLE ingest_events (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- null if token invalid
  received_at    TEXT    NOT NULL,
  status         TEXT    NOT NULL,      -- ok|parse_error|auth_error|validation_error
  http_status    INTEGER NOT NULL,
  payload_bytes  INTEGER,
  raw_payload    TEXT,                  -- retained per §5.2 retention rule
  parse_error    TEXT,
  dates_written  TEXT                   -- JSON array of dates touched
);
CREATE INDEX ix_ingest_user_time ON ingest_events(user_id, received_at DESC);
```

**[ADDED] This table does not exist in the handover and is the single most valuable addition in this spec.** Health Auto Export fires and forgets. Without a record of what arrived, a silent ingest failure — expired token, changed metric name after an iOS update, phone left on airplane mode — is invisible for weeks, and the TDEE numbers rot quietly rather than failing loudly. See §5.3 for the staleness banner this feeds.

### 2.1 SQLite configuration

Set on every connection:

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=5000;
PRAGMA foreign_keys=ON;
```

`foreign_keys=ON` is per-connection in SQLite and off by default — without it the `ON DELETE CASCADE` clauses above are decorative.

---

## 3. Core computations

All of these live in `services/` as pure functions over plain data, with unit tests. No database access inside them.

### 3.1 Weight trend

Daily scale weight is noise. Everything user-facing uses the trend, never a single reading.

```
trend(d) = mean(weight readings in [d-6, d])   requires >= 3 readings in the window
```

Trailing 7-day simple mean. If fewer than 3 readings fall in the window, the trend is undefined for that day and the chart breaks the line rather than interpolating across the gap.

### 3.2 Weekly buckets

```python
iso_year, iso_week, _ = local_date.isocalendar()
bucket_key = (iso_year, iso_week)
```

**[CORRECTION] Use `isocalendar()[0]`, never `date.year`.** This plan runs 2026-09-14 → 2027-07-05 and therefore crosses the boundary where they disagree: 2026-12-28 through 2026-12-31 are ISO week 53 of ISO year **2026**, while 2027-01-01 through 2027-01-03 are *also* ISO week 53 of ISO year 2026. Bucketing by calendar year splits that single week in two and sorts December after January. Sort buckets by the `(iso_year, iso_week)` tuple, not by a formatted string.

Per bucket compute:

| Field | Definition |
|---|---|
| `days_with_weight` | count of days with non-null weight |
| `days_with_calories` | count of days with non-null calories |
| `n_complete` | count of days with **both** |
| `avg_weight_kg` | mean over days with weight |
| `avg_calories` | mean over days with calories |
| `midpoint_date` | mean of the dates that contributed to `avg_weight_kg` |
| `confidence` | see below |

```
n_complete >= 5  -> "good"
n_complete == 4  -> "fair"
n_complete <  4  -> "low"     (excluded from all TDEE computation)
```

`midpoint_date` is the mean of contributing weight dates, not the Monday of the week. A week where you only weighed in Fri/Sat/Sun has its weight centred on Saturday, and treating it as centred on Wednesday introduces a systematic error into the delta.

### 3.3 Weekly TDEE

```python
def weekly_tdee(current, previous, kcal_per_kg=7700.0):
    """Both args are 'good' or 'fair' buckets. Returns None if not computable."""
    days = (current.midpoint_date - previous.midpoint_date).days
    if days <= 0 or days > 14:
        return None
    delta_kg = current.avg_weight_kg - previous.avg_weight_kg
    return current.avg_calories - (delta_kg * kcal_per_kg / days)
```

**[CORRECTION] Divide by actual elapsed days, not a hardcoded 7.** The handover's formula (`Δkg × 7700 ÷ 7`) is only correct when the two weeks are adjacent and evenly sampled. Both assumptions fail routinely:

- `previous` is the previous **non-excluded** bucket, which may be two or three weeks back if you were travelling or ill. Dividing a three-week weight change by 7 triples the apparent deficit and reports a TDEE several hundred kcal too high.
- Even for adjacent weeks, uneven sampling shifts the midpoints, so the real interval is rarely exactly 7 days.

The `days > 14` guard exists because beyond a fortnight the linear kcal↔kg assumption stops being defensible; the week is simply skipped rather than producing a confidently wrong number.

Sign check, do not "simplify" this away: losing weight makes `delta_kg` negative, so subtracting it *raises* TDEE above intake. That is correct.

### 3.4 Headline TDEE

```python
good = [w for w in weekly_tdees if w.confidence == "good" and w.tdee is not None]
if len(good) < goal.tdee_rolling_weeks:
    return {"value": None, "reason": "insufficient_data",
            "have": len(good), "need": goal.tdee_rolling_weeks}
return {"value": mean(t.tdee for t in good[-goal.tdee_rolling_weeks:])}
```

**[CORRECTION] The disclaimer gates on the count of good weeks, not on calendar age.** Handover §7a-2 says to show the disclaimer while "`daily_logs` history is under 6 weeks old." That is the wrong test: ten calendar weeks containing three good weeks passes the age check and would display a rolling average computed from three noisy points as though it were reliable — exactly the failure the disclaimer exists to prevent. Handover §5's own framing ("needs a full rolling window of good weeks") is the correct one; §7a-2 is the drafting error.

While `value` is null the TDEE screen shows the collected-so-far weeks with an explicit "not enough data yet — *n* of 6 good weeks" line and no headline number.

**[CORRECTION — supersedes §3.3 and §3.4 above] The estimate is a span-based fit, and no week is ever excluded.**

Both sections above were written around week-over-week deltas between buckets that pass a completeness gate. Two things are wrong with that, one of them serious.

**`n_complete` gates weight and calorie data together, but they do different jobs.** Weigh-ins determine the rate of change; food logs determine intake. A day carrying a weigh-in and no food log is perfectly good slope data, and discarding it because the food log is missing throws away a whole week — three good weigh-ins lost to a rule about food logging. There was never a reason to couple them.

**Nothing appears for six weeks.** The gate cannot distinguish "no data" from "data that has not yet earned confidence", so it withholds rather than qualifies.

Both are replaced by:

```
TDEE = mean_intake − slope_kg_per_day × kcal_per_kg
```

- `slope` — **Theil–Sen** (median of pairwise slopes) over every weigh-in in a trailing window. Robust: one bad reading has enormous leverage in a least-squares fit and can move TDEE by hundreds of kcal, while the median barely notices. Identical to least squares at two points.
- `mean_intake` — over complete, plausible, non-excluded days: date strictly before today (today is still being eaten), calories within `WARN_CALORIES_LOW`–`WARN_CALORIES_HIGH`.
- `margin` — `sqrt((σ/√Sxx × kcal_per_kg)² + se_intake²) × inflation`, with σ from the MAD of residuals (floored at 0.1 kg — a scale quantises, so residuals below that are rounding, not precision) and `inflation = √((1+ρ)/(1−ρ))` from the lag-1 autocorrelation of consecutive-day residuals. Weigh-ins are **not** independent — water retention persists for days — so without the inflation the margin reads too tight and the trust bar fills about a week early.
- `value` — the measurement blended with a **seed** of `bodyweight × 28.66 kcal/kg` (13 kcal/lb) at prior SD 400, weighted by precision. Early on the seed carries the number; within weeks the measurement takes over, with no discontinuity.

`goal.tdee_rolling_weeks` changes meaning: it is now the **window length** (default 8), not a count of qualifying weeks. Eight sits near the minimum of noise-plus-lag — shorter is jumpier, longer lags because TDEE genuinely falls as weight comes off.

`confidence` survives on the weekly buckets as a **descriptive** coverage label. It gates nothing, and the weekly figures are diagnostic only.

**Provenance.** The physics matches `TDEE variant with bf 3.06.xlsx`, the spreadsheet this replaces, including its 3500 kcal/lb constant and its bodyweight × 13 seed. What that sheet does and we deliberately do not: it fills missing days by **carrying the last reading forward** (`AM:AR`), so one weigh-in becomes seven identical readings wearing the precision of seven measurements, and its author's own guidance is to hand-impute the weekly average into skipped days. It has no completeness gate of any kind — confirming ours was never in the source design. A gap here is simply a gap, and the margin reflects it.

**Opening water loss.** A drastic diet change sheds water first, and counted as fat that implies an enormous TDEE — the most-reported failure of the source spreadsheet, whose users all fixed it by deleting their first week by hand. Weigh-ins within 14 days of the start of logging implying more than 1%/week loss are marked suspect with a one-tap exclude. Flagged and surfaced, never auto-excluded. The anchor is the *start of logging*, not `goal.start_date`: a goal set to begin next Monday does not stop the scale moving this week.

**[CORRECTION — supersedes the water rule above] The suspicion mark hunts bad data, and its thresholds are absolute, not proportional.** The 1%/week rate test marked 95.8 → 95.6 overnight, because at 95kg a 200g dip already exceeds it. That is not a defect in the arithmetic; it is the wrong question. A rate test asks "is this faster than fat loss can be", and the answer overnight is always yes — water moves further than fat ever does in a day. What the mark is *for* is finding a different scale, clothes on, or a mistyped digit, so the test has to ask "could this body have done that at all". Two regimes, both in kilos because that is the unit on screen:

- **Inside the settling fortnight**, a flat `SETTLING_JUMP_KG_PER_DAY = 1.5` per day and nothing else. There is no measured pace to compare against yet, and an early kilo is the glycogen going — which is the window's whole premise, not an error in it.
- **After it**, the user's own measured pace (Theil-Sen over post-settling weigh-ins, never the plan's rate — the question is what this body does, and only its history knows) plus a water allowance: `pace × days + 1.5 × √days`. The root scaling is deliberate — water wanders rather than accumulating, so three days apart tolerates ~2.6kg, not 4.5kg. Overnight that lands at ~1.5kg, which is the product's own line: a kilo is a sharp but ordinary swing, two kilos is worth a look.

The residual test survives with a `RESIDUAL_FLOOR_KG = 2.0` floor beneath the 3σ one. Without it a tight run of readings drives σ to a few hundred grams and the app starts marking ordinary wobble — the same failure as the rate rule, arrived at from the other direction. Everything marked still counts; the mark says where to look.

**[CORRECTION] The opening fortnight is disclosed, and it offers a start weight.** Marking a weigh-in and leaving it at that reads as arbitrary from the outside, because the rule tests a **rate**: at 95 kg a 0.2 kg overnight dip is already ~1.5%/week and earns the same mark as a 0.9 kg drop over three days. Two things follow, both on the Data tab. First, the window's own bounds, its weigh-in count and its spread are shown alongside the rule in the user's own numbers — a rule the person can check is a rule they can disagree with. Second, `opening_window()` (services/tdee.py, surfaced as `TdeeOut.opening`) reports the fortnight's mean weight and, when there are at least 4 readings and it differs from the typed figure by ≥0.2 kg, offers it as the plan's start weight. The reasoning is symmetric and worth keeping straight: a start weight is one morning's reading typed from memory, and one morning inside a settling fortnight is as likely to be the trough as the peak — so the suggestion moves the plan in whichever direction the data actually sits, and is never a synonym for "you weigh less than you thought". Manually excluded weigh-ins stay out of that average; the user has already ruled on those.

### 3.5 Goal line — piecewise geometric through checkpoints

Anchors, sorted by week:

1. `(week 0, goal.start_weight_kg)`
2. every checkpoint with a non-null `target_weight_kg`, at its `week_number`
3. `(week_of(goal.target_date), goal.target_weight_kg)` — appended only if no checkpoint already sits at that week

Between consecutive anchors *i* and *i+1*:

```
rate_i    = (w_{i+1} / w_i) ** (1 / (week_{i+1} - week_i)) - 1
target(n) = w_i * (1 + rate_i) ** (n - week_i)          for week_i <= n <= week_{i+1}
```

Past the final anchor the line is flat (maintenance). Before week 0 it does not exist.

If a goal has no intermediate checkpoints, this degenerates to a single geometric segment from start to target — which is exactly the handover's original formula, so nothing is lost for a simpler goal.

**[CORRECTION] The weekly rate is an output of the checkpoints, not an input.** Handover §7a-3 specifies a stored rate of "around 0.45-0.5%/week, tapering slightly." Applied to the seed data it does not reproduce the seed checkpoints:

| Model | Week 14 | Week 28 | Week 42 |
|---|---|---|---|
| Seed targets (handover §2.5, midpoints) | 88.5 | 83.5 | **80.5** |
| Flat 0.50%/week from 94kg | 87.6 | 81.7 | **76.2** |
| Flat 0.45%/week from 94kg | 88.2 | 82.7 | **77.8** |

A 4kg divergence at the finish, in the direction that makes the chart tell you you are behind when you are exactly on plan — for a chart whose entire purpose is encouragement, that is the worst possible failure mode. It also feeds "pace vs. plan" in §4, so one wrong constant poisons the metric too.

The checkpoints themselves already encode the intended taper. Derived from the seed data:

| Segment | Implied rate |
|---|---|
| week 0 → 14 | −0.430 %/week |
| week 14 → 28 | −0.415 %/week |
| week 28 → 42 | −0.261 %/week |

Deriving the line from the anchors makes the chart consistent with the user's own stated targets by construction, and it generalises to user 2's goal without anyone having to pick a rate for her.

Store no per-week series. Compute on read; it is a few dozen floating-point operations.

### 3.6 Encouraging metrics

Per handover §4, with one correction.

- **Logging streak** — consecutive days ending today (or yesterday; today does not break the streak until it ends) where `calories IS NOT NULL`.

  **[CORRECTION] Streak keys on calories, not on row existence.** Handover §4 defines it as "consecutive days with a daily log present." Once ingestion is automated (§7a-2), weight arrives from the scale by itself and a row exists whether or not the user did anything — the metric would then measure whether the phone had signal. Calories require a human to log food in Yazio, so calories are the thing actually under the user's control, which is the metric's own stated rationale.

- **Trend direction, plain language** — from `trend(today) − trend(today−7)`. Bands: `< −0.15 kg` → "down Xkg this week"; `−0.15…+0.15` → "holding steady"; `> +0.15` → "up Xkg this week". Never from a day-to-day delta.
- **Progress toward goal** — `(start − trend_now) / (start − target)`, clamped to 0–100%, trend-based.
- **New personal low** — badge when `trend_now` crosses below `min(trend)` over all prior days. Trend, not raw. Requires ≥14 days of trend history so it does not fire on day two.
- **Pace vs. plan** — `trend_now − goalline(current_week)`. Ahead / on pace (within ±0.5 kg) / behind. Copy stays positive when behind: "trend's still pointed the right way" when the 4-week trend slope is favourable; "worth a look at the last few weeks" when it is not. No red, no "off track".
- **Consistency** — days with any log ÷ days elapsed since `goal.start_date`. Supporting figure, never the headline.
- **Notes timeline** — all non-empty `progress_entries.notes`, reverse chronological, on the Goal screen.

Bodyfat appears in none of these. Per handover §5 it is a low-confidence rough trend, and it must never be the basis of a "win."

---

## 4. Authentication and Traefik

### 4.1 Threat model in one line

The FastAPI process trusts an HTTP header to decide who you are. Everything below exists to guarantee that only Authentik can set it.

### 4.2 Required Traefik properties

**Read §0.1.2 first.** The stack already has middleware chains covering security headers and rate limiting; the expectation is that (a) and most of the surrounding hardening are already solved by an existing chain and this app simply references it. What follows is the set of properties that must hold once the router is in place, expressed as YAML only so the requirement is unambiguous. Reuse beats redefine every time.

Three things, all of which are load-bearing:

**(a) Strip client-supplied identity headers before forward-auth runs.**

```yaml
strip-authentik-headers:
  headers:
    customRequestHeaders:
      X-authentik-username: ""
      X-authentik-email: ""
      X-authentik-groups: ""
      X-authentik-uid: ""
```

In Traefik, setting a custom request header to the empty string removes it. The forward-auth middleware then re-adds these from the outpost response via `authResponseHeaders`. **Chain order matters: strip first, then forward-auth.** Without the strip, a client can send `X-authentik-username` on the original request, and whether it survives depends on outpost configuration details you should not be betting your wife's data on.

If the existing Authentik middleware chain already strips these — check it, this is the least commonly handled of the three — reference that chain and add nothing. If it does not, prefer adding the strip *into* the existing chain over bolting a second middleware onto this one router, so every future Authentik-protected service inherits the fix.

**(b) Explicit router priorities.** Two routers match the same host. Traefik's default priority is rule length, which is not something to leave to chance when the failure mode is "the entire UI is exposed unauthenticated."

```yaml
# ingest — no forward-auth, higher priority
- "traefik.http.routers.voortgang-ingest.rule=Host(`health.draak.org`) && PathPrefix(`/api/ingest`)"
- "traefik.http.routers.voortgang-ingest.priority=100"
- "traefik.http.routers.voortgang-ingest.middlewares=<EXISTING_BASE_CHAIN>"

# PWA shell assets — no auth, so Add to Home Screen works
- "traefik.http.routers.voortgang-public.rule=Host(`health.draak.org`) && (Path(`/manifest.webmanifest`) || PathPrefix(`/icons/`))"
- "traefik.http.routers.voortgang-public.priority=90"
- "traefik.http.routers.voortgang-public.middlewares=<EXISTING_BASE_CHAIN>"

# everything else — authenticated
- "traefik.http.routers.voortgang-ui.rule=Host(`health.draak.org`)"
- "traefik.http.routers.voortgang-ui.priority=1"
- "traefik.http.routers.voortgang-ui.middlewares=<EXISTING_AUTHENTIK_CHAIN>"
```

`<EXISTING_BASE_CHAIN>` and `<EXISTING_AUTHENTIK_CHAIN>` are placeholders to be filled from the Phase 0 inventory with the stack's actual chain names — most likely a security-headers-plus-rate-limit chain and an Authentik-forward-auth chain that already includes the base. Entrypoint, TLS and cert-resolver labels are omitted here on purpose: copy them verbatim from a neighbouring service so this one is configured identically to everything else on `draak.org`.

**(c) No published port on the app container.** Only Traefik reaches it, over a shared Docker network. Handover §2.3 is right about this; it is restated here because it is one of the two halves of (a) and neither half is sufficient alone.

### 4.3 Rate limiting

`/api/ingest` is the one publicly reachable route. Health Auto Export pushes on a schedule measured in hours, so almost any existing limit is generous enough.

**Use the stack's existing rate-limit middleware.** It already exists and already protects the other public surfaces on `draak.org`; a second, parallel limiter on one route is noise. Only if the ingest router would otherwise carry no limit at all should you define one, in which case:

```yaml
voortgang-ratelimit:
  rateLimit:
    average: 10
    period: 1m
    burst: 20
```

The only reason to override an existing limit here is if it is *tighter* than roughly 5 requests/minute — Health Auto Export can retry, and a token that gets 429'd fails silently on the phone.

### 4.4 Token verification

Tokens are 32 bytes from `secrets.token_urlsafe(32)`. Stored as SHA-256 hex.

```python
digest = hashlib.sha256(raw_token.encode()).hexdigest()
row = await fetch_token_by_hash(digest)      # indexed lookup
if row is None or row.revoked_at:
    raise HTTPException(401)
```

A plain SHA-256 is correct here and bcrypt/argon2 would be wrong: the token is 256 bits of CSPRNG output, so there is no dictionary to attack, and a slow KDF on every ingest request buys nothing while making the endpoint trivially DoS-able. The indexed-hash lookup is constant-time enough at this threat level; if you prefer belt and braces, fetch all active hashes and compare with `hmac.compare_digest`.

Show the raw token exactly once, at creation, in the settings page. Never again.

### 4.5 Session expiry in a PWA — the 302 trap

When the Authentik session expires, an in-app `fetch()` receives a 302 to the login page, follows it, and resolves with **status 200 and an HTML body**. The app then tries `JSON.parse("<!DOCTYPE html>...")` and shows either a blank screen or a nonsense error. On a home-screen PWA the user has no address bar and no obvious way to recover.

Every request goes through one wrapper:

```ts
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, credentials: "include" });
  const ct = res.headers.get("content-type") ?? "";
  if (res.redirected || !ct.includes("application/json")) {
    window.location.href = window.location.href;   // full reload -> Authentik login
    throw new SessionExpired();
  }
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => ({})));
  return res.json();
}
```

Authentik must be on the same parent domain as the app — `<authentik-host>.draak.org` and `health.draak.org` — so the login redirect stays inside the standalone PWA context instead of bouncing the user out to Safari and losing the session. Confirm the Authentik hostname in Phase 0; if it sits on a different apex domain, this needs solving before Phase 6, because the symptom (login works in Safari, silently fails from the home-screen icon) is miserable to diagnose later.

---

**[CORRECTION] A redirect means signed out; an error is an error.** Testing the content type alone also caught every plain-text 500, and the reload it triggered hit the same 500 again, for ever. Requests now use `redirect: "manual"`: an opaque redirect (or a 200 that is not JSON) reloads the page, at most once a minute, and anything else is reported on the page with a retry.

**[CORRECTION] The app sets its own security headers.** `security.py` adds the content security policy, `nosniff`, framing and referrer rules and the cache rules, and refuses writes that a browser says come from another site (forward-auth sends the session cookie with those too). `/api/ingest` is exempt: it answers to its token. `/docs` and `/openapi.json` exist only in development.

## 5. Ingest

### 5.1 Dates are local, always

Health Auto Export sends timestamps with an offset, e.g. `2026-09-14 07:12:00 +0200`. The container runs UTC.

**Take the date component from the timestamp as sent. Never convert to UTC first.**

A 00:30 CEST entry — a late dinner logged in Yazio before bed — is `22:30` on the *previous* day in UTC. Convert, and that meal's calories land on the wrong day, one weekly bucket gets short-changed while its neighbour gets a bonus, and the TDEE for both weeks is wrong in a way nothing surfaces. The Netherlands changes offset on 2026-10-25 and 2027-03-28, so this is not hypothetical.

```python
dt = datetime.fromisoformat(raw)          # offset-aware
local_date = dt.date()                    # correct: the date the human experienced
# NOT: dt.astimezone(timezone.utc).date()
```

For morning weights specifically, also guard: if the timestamp's local time is before 04:00, attribute it to the previous day. A 01:00 weigh-in is the end of the previous day, not the start of this one. Make this a named constant `DAY_ROLLOVER_HOUR = 4`.

### 5.2 Parser strategy — log first, parse second

Handover §7a-1 is right and this spec keeps it. Build the endpoint in two stages.

**Stage 1 (ship first):** `POST /api/ingest` authenticates the token, writes the full raw body to `ingest_events.raw_payload`, returns `200 {"status":"received"}`, writes nothing to `daily_logs`. Deploy. Trigger one manual export from each phone. Read the rows. **Treat the first real payload as the spec.**

**Stage 2:** write `services/healthexport.py` against what actually arrived.

Expected shape, for orientation only — do not build against this:

```json
{"data": {"metrics": [
  {"name": "weight_body_mass", "units": "kg",
   "data": [{"date": "2026-09-14 07:12:00 +0200", "qty": 93.8}]},
  {"name": "dietary_energy", "units": "kJ",
   "data": [{"date": "2026-09-14 23:59:00 +0200", "qty": 8912}]}
]}}
```

Raw payload retention: keep the last 20 payloads per user plus every payload whose `status != 'ok'`. Prune the rest nightly. Enough to debug a regression, not an unbounded log of health data.

### 5.3 Unit normalisation and sanity bounds

**Read the `units` field. Do not assume kcal.** Dutch Apple Health installations frequently report `dietary_energy` in **kJ**. 8912 kJ is 2130 kcal; interpreted as kcal it is a 4.184× error that produces a TDEE around 8000 and a goal line that looks fine because nothing checks it.

```python
ENERGY_TO_KCAL = {"kcal": 1.0, "kJ": 0.239006, "kj": 0.239006, "cal": 0.001}
MASS_TO_KG     = {"kg": 1.0, "lb": 0.453592, "g": 0.001}
```

Reject-and-log bounds (`status='validation_error'`, day skipped, rest of payload still processed):

| Field | Accept | Warn |
|---|---|---|
| `weight_kg` | 30 – 300 | Δ > 3 kg from previous reading |
| `calories` | 300 – 10000 | outside 800 – 6000 |
| `date` | within [goal.start_date − 365d, today + 1d] | — |

An unknown `units` string is a hard reject, never a silent pass-through with an assumed unit.

### 5.4 Upsert semantics

```sql
INSERT INTO daily_logs (user_id, date, weight_kg, calories, weight_source,
                        calories_source, created_at, updated_at)
VALUES (:uid, :date, :w, :c, :ws, :cs, :now, :now)
ON CONFLICT(user_id, date) DO UPDATE SET
  weight_kg       = COALESCE(excluded.weight_kg, daily_logs.weight_kg),
  calories        = COALESCE(excluded.calories,  daily_logs.calories),
  weight_source   = CASE WHEN excluded.weight_kg IS NOT NULL
                         THEN excluded.weight_source ELSE daily_logs.weight_source END,
  calories_source = CASE WHEN excluded.calories IS NOT NULL
                         THEN excluded.calories_source ELSE daily_logs.calories_source END,
  updated_at      = excluded.updated_at;
```

**The `COALESCE` is mandatory, not stylistic.** Health Auto Export sends partial payloads routinely — an export triggered at 14:00 has the morning weight but only half the day's calories, and a weight-only export happens whenever the scale syncs and Yazio has not. A naive `SET weight_kg = excluded.weight_kg, calories = excluded.calories` writes NULL over yesterday's complete calorie figure, and the day silently drops out of `n_complete`, which silently drops the week to "low" confidence, which silently removes it from the TDEE average.

One exception: a manual edit from the UI must be able to clear a field. Manual writes use a separate code path with explicit `SET`, and manual values are never overwritten by a later ingest for the same field — check `*_source = 'manual'` before applying an ingest value.

### 5.5 Staleness surfacing

`GET /api/me/ingest-status` returns per-token `last_used_at` and the most recent `ingest_events` row. If no successful ingest in **48 hours**, the app shows a dismissible banner on the TDEE screen: "No data from your phone since Tuesday. Check Health Auto Export." Dismissal lasts 24 hours.

---

## 6. Photos

### 6.1 Pipeline

**Client:** canvas resize to max 1600px on the long edge, `toBlob('image/jpeg', 0.82)`, upload as multipart. This runs first because Safari's canvas decodes HEIC natively, so client-side conversion sidesteps the format problem and cuts a 4MB cellular upload to ~250KB.

**Server:** re-decode with Pillow (`pillow-heif` registered, because a Shortcut or a desktop upload can still deliver HEIC), enforce max 1600px and quality 82, save without an `exif` argument.

```python
from PIL import Image
import pillow_heif; pillow_heif.register_heif_opener()

img = Image.open(upload.file)
img = ImageOps.exif_transpose(img)          # honour rotation before discarding EXIF
img.thumbnail((1600, 1600), Image.LANCZOS)
img.convert("RGB").save(dest, "JPEG", quality=82, optimize=True)   # no exif= -> stripped
```

**EXIF is stripped deliberately.** iPhone photos carry GPS coordinates. These are shirtless progress photos taken at home; the home address should not be embedded in them. `exif_transpose` must run before the strip or portrait photos come out sideways.

Path: `PHOTO_ROOT/<user_id>/<entry_id>/<angle>.jpg`.

### 6.2 Serving — never StaticFiles

```python
@router.get("/api/photos/{photo_id}")
async def get_photo(photo_id: int, user = Depends(current_user), db = ...):
    row = await db.scalar(
        select(Photo).join(ProgressEntry)
                     .where(Photo.id == photo_id,
                            ProgressEntry.user_id == user.id))   # ownership in the query
    if row is None:
        raise HTTPException(404)     # 404, not 403 — don't confirm the id exists
    return FileResponse(PHOTO_ROOT / row.file_path,
                        headers={"Cache-Control": "private, max-age=86400"})
```

**Do not `app.mount("/photos", StaticFiles(directory=PHOTO_ROOT))`.** The directory layout is `<user_id>/<entry_id>/<angle>.jpg`; mounting it makes every photo readable by any authenticated user who can guess or increment two integers. The ownership check must be part of the query, not a separate `if` that a later refactor can drop.

Deletion of a `progress_entry` cascades in the DB and must also unlink the files — do it in the same request, and tolerate missing files.

**[CORRECTION] The angle set is `front` / `side` / `back`, and one photo per angle per entry.** The spec names an `angle` field without saying what may go in it. Three fixed values, validated at the boundary, is what makes the compare view possible at all: "the front photo from week 4" has to name exactly one image, so re-uploading an angle replaces it rather than adding a second row. A free-text angle would leave the compare view guessing.

**[CORRECTION] `POST /api/progress` upserts on the date rather than returning 409.** `uq_progress_entries_user_id` allows one entry per day and the add form is the same form as the editor — the same reasoning as bulk checkpoint creation. Someone who photographs the front angle in the morning and the side angle that evening is filling in one entry, not colliding with it. `PATCH` still 409s on a date move onto an occupied day, because that one really is a collision.

**[CORRECTION] An entry is created as soon as the first photo is chosen, not on save.** Photos need an entry id to hang from. Rather than making people save an empty entry first and come back, the form POSTs the measurements it has when the first photo is picked, and the later save PATCHes the same row — which works precisely because the POST above upserts.

---

## 7. API surface

All UI routes are under `/api` and resolve identity from the Authentik header. None accepts a `user_id` parameter.

```
GET    /api/me                          identity, prefs, active goal summary
PATCH  /api/me                          theme_pref, show_bodyfat, display_name
GET    /api/me/tokens                   list (never returns raw tokens)
POST   /api/me/tokens                   create -> returns raw token ONCE
DELETE /api/me/tokens/{id}              revoke
GET    /api/me/ingest-status            last successful ingest, recent events

GET    /api/goals                       all goals, active first
POST   /api/goals                       create (deactivates previous)
PATCH  /api/goals/{id}
GET    /api/goals/{id}/checkpoints
POST   /api/goals/{id}/checkpoints      bulk create at goal setup
PATCH  /api/checkpoints/{id}
DELETE /api/checkpoints/{id}

GET    /api/daily?from=&to=             daily_logs
POST   /api/daily                       manual upsert (explicit SET, can clear)
DELETE /api/daily/{date}
POST   /api/daily/import                paste import, text/plain body

GET    /api/progress                    entries + photo metadata
POST   /api/progress
PATCH  /api/progress/{id}
DELETE /api/progress/{id}
POST   /api/progress/{id}/photos        multipart, field `angle`
DELETE /api/photos/{id}
GET    /api/photos/{id}                 authenticated binary

GET    /api/metrics/tdee                weekly series, rolling avg, confidence
GET    /api/metrics/trend               daily trend + goal line, aligned
GET    /api/metrics/summary             encouraging metrics (§3.6)

POST   /api/ingest                      bearer token, NOT header auth
GET    /healthz                         no auth, no data
```

`GET /api/metrics/trend` returns both series against one date axis so the chart never has to align them client-side:

```json
{"start_date":"2026-09-14","points":[
  {"date":"2026-09-14","raw":94.0,"trend":null,"goal":94.0,"week":0},
  {"date":"2026-09-15","raw":93.8,"trend":null,"goal":93.94,"week":0}
]}
```

---

## 8. Frontend

### 8.1 Design direction

The handover pins this in §6 and the brief wins: iOS-native conventions, system font stack, bottom tab bar, `prefers-color-scheme`. Build inside that, not around it.

**Tokens** (`styles/tokens.css`, both schemes via `@media (prefers-color-scheme: dark)`, overridable by `data-theme` on `<html>` for the explicit user preference):

```
--bg            #F2F2F7 / #000000
--surface       #FFFFFF / #1C1C1E
--surface-2     #F2F2F7 / #2C2C2E
--separator     rgba(60,60,67,.29) / rgba(84,84,88,.6)
--text          #000000 / #FFFFFF
--text-2        #3C3C4399 / #EBEBF599
--accent        #30B0A0        (teal — deliberately not iOS default blue)
--positive      #34C759
--caution       #FF9F0A        (used for "worth a look", never red)
```

The accent is teal rather than system blue so the app has one thing that is its own; the discipline is that it is the *only* saturated colour in the interface. No red anywhere — a weight-tracking app has no business rendering anything about a person's body in the colour of an error.

Type: `-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif`. Scale 34/28/22/17/15/13, weights 400/590/700. Numerals in `font-variant-numeric: tabular-nums` everywhere a figure can change, so the layout does not jitter as values update.

**Signature element:** the trend-versus-goal-line chart. It is the one place to spend effort — the actual trend as a solid 2px accent line, the goal line as a 1px dashed `--text-2`, the gap between them filled at 8% opacity in `--positive` when ahead and `--caution` when behind. That filled gap is the whole product in one glance. Everything else stays a quiet grouped-list interface.

**[CORRECTION] The look follows the owner's design guide; the tokens above are superseded by `styles/tokens.css`.** iOS conventions gave way to one set of rules shared by all of the owner's apps: one neutral family with one accent (petrol, for controls only), space instead of cards and hairlines, a fixed row of buttons at the bottom right, body text at 16px on touch and 13px with a mouse, and light and dark that both reach 4.5:1. The trend is drawn in ink rather than in the accent, because the accent now means "this responds". The fill between trend and plan stays, at 16%. Destructive buttons are no longer red: they ask first or can be undone, which protects better than a colour. `DESIGN.md` lists every departure from the guide with its reason.

### 8.2 Structure

Bottom tab bar, three tabs: **Progress** / **TDEE** / **Goal**. Settings via a gear in the Goal screen's nav bar, not a fourth tab.

**[CORRECTION] Four tabs: Progress / TDEE / Goal / Data.** Settings stays behind the gear. The Data tab exists because the estimate reads whatever is logged, so a night out where the food log was abandoned lands as a genuinely low-intake day and drags TDEE down with no visible symptom. No heuristic fixes that — only the person who was there can say "that one is not a measurement". Every value is a toggle, **per value rather than per day**: a bad food log does not make that morning's weigh-in bad. Cells read as counted / counted-but-suspect / not counted, and suspect data still counts.

- **Progress** — trend+goal chart, encouraging-metrics summary, entry timeline, compare view entry point.

**[CORRECTION] Progress reads: chart, recent days, plan, consistency, check-ins.** Recent days sits directly under the chart because it is the same question asked twice — what happened lately — and it caps at seven with a toggle for the rest; a fortnight of rows pushed everything else off the screen. "Entries" is **Check-ins**, showing only the latest two, each with its date, weight, waist, chest, biceps, body fat and a photo *count*. The photo strip is gone from this screen: a body on a screen you did not ask to look at is the fastest way to make someone stop opening an app, so the images live behind a deliberate tap into the compare view. `progress_entries.biceps_cm` is added for this (migration `0004`); the Goal screen gains a `PlanChart` drawing the same server-computed goal line the Progress chart uses, with a dot on every anchor.
- **TDEE** — headline coloured by trust with its ± beneath, a trust bar and a plain-language hint, the convergence chart (estimate over time with its margin as a band), weekly coverage table with confidence dots, paste-import behind a "Add past data" disclosure. *(Supersedes the "n of 6 good weeks" state and the raw-vs-rolling chart named in the original text.)*
- **Data** — every day, every value, each one a toggle. See the §8.2 correction.
- **Goal** — active goal, checkpoint list with progress against each, notes timeline.

**[CORRECTION] Paste-import lives on Data, not TDEE.** It is a data-repair tool, and it sits with the other one. It also carries the reason it should stay untouched: Health is the source of truth, the phone pushes the last seven days on every run and corrects anything typed here, so needing it at all means something upstream has stopped. On the TDEE screen that caveat had nowhere to sit without reading as an apology for the estimate.

**[CORRECTION] The plan's anchors are mandatory check-ins, and the explanations live behind an ⓘ.** A progress entry was an optional thing someone might remember to make, which is how you reach week 20 with no photograph of week 14 — and that photograph cannot be taken late. So `services/checkins.py` derives a check-in for the start, every checkpoint and the target, each carrying its own status (`done` / `due` / `overdue` / `upcoming`), and both Progress and Goal lead with an urgent banner while one is owed. Nothing about a check-in is stored: an entry satisfies an anchor by falling within `CHECKIN_WINDOW_DAYS = 3` of it, so correcting a start date reschedules the lot — the same reasoning that keeps `week_number` off `ProgressEntry`. Each entry claims at most one anchor. The weight is filled from the trend rather than typed, because a checkpoint is a statement about a body and not about one morning's water, and a check-in reports on **the period since the previous anchor** — never "how the week went", which at a 14-week checkpoint is describing the wrong thing entirely. Urgency is `--caution`, never `--danger`: §8.1 reserves red for data quality and destructive actions, and a missed measurement is neither.

The rules behind any mark now sit behind a small circular ⓘ (`InfoButton`, a `<details>` rather than a hover tooltip — this is a phone first, and a phone has no hover). They are worth a great deal the first time someone meets a mark and nothing every time after, which is exactly what a disclosure is for.

**[CORRECTION] The Goal screen is one ladder, and a goal has a name.** Start / checkpoints / target were three separate blocks in two sections, which asked the reader to work out that they were rungs on the same line. They are now one card, in week order: the name it was given, `Start` with its date and weight, every checkpoint, then the target drawn exactly like a checkpoint — because that is what it is. The implied per-leg rates follow underneath, said in full ("the share of your bodyweight each leg gives up") rather than left as a bare percentage chain. `goals.name` is nullable text, asked for first in the form and editable forever after; a goal without one still works everywhere and is described by its dates.

Charts are hand-written SVG components with a `viewBox` and no fixed pixel width. Three are needed: `TrendChart` (dual line + fill), `TdeeChart` (raw thin + rolling bold), `Sparkline`. Roughly 150 lines each; a chart library is 100KB+ gzipped to draw four polylines and would fight the type and colour system on every axis label.

**[CORRECTION] Every page has an address, and a check-in is a page.** The tab, Settings, both forms and the photo comparison live in the part of the address after `#`, so Back, refresh and opening in a new tab work. Before, Back left the app. The main button on Progress is the check-in: the owed one by name, otherwise "Add check-in". It is not the "Add weight" button `BACKLOG.md` rules out.

### 8.3 iOS requirements

Non-negotiable, per handover §6:

- `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">`
- `env(safe-area-inset-bottom)` padding on the tab bar, `env(safe-area-inset-top)` on the nav bar
- `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style=black-translucent`, `apple-touch-icon` 180×180
- `manifest.webmanifest` with 192/512 icons, `"display": "standalone"` — **served unauthenticated** (§4.2b), or Add to Home Screen picks up a generic icon and title
- 44×44pt minimum tap targets, including photo slots and table row actions
- No `:hover`-only affordances; `:active` states instead
- `-webkit-tap-highlight-color: transparent` plus explicit pressed states
- `overscroll-behavior-y: contain` on scroll containers
- `prefers-reduced-motion` respected

### 8.4 Service worker

Minimal: precache the app shell (HTML, JS, CSS, icons) with a cache-first strategy. **Never cache `/api/*`.** Without a service worker, launching the PWA with no connection gives a Safari error page inside a chrome-less window, which looks like the app is broken.

Do not attempt offline writes in v1. An offline queue that replays into an idempotent upsert is a real feature with real conflict semantics, and it is not worth it for a tool used on home wifi.

---

**[CORRECTION] The shell is the page and the files it names, replaced together.** Caching `/` alone meant that an offline launch loaded a page whose script and stylesheet were missing: a blank screen, the very thing this section exists to prevent. `/api/*` is still never cached.

## 9. Docker

```dockerfile
FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
      libheif1 sqlite3 && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev
COPY backend/ ./
COPY --from=frontend /build/dist ./static
RUN useradd -u 10001 -m app && mkdir -p /data && chown -R app /data /app
USER app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["sh","-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

`sqlite3` is installed for the backup script's `.backup` command. `libheif1` backs `pillow-heif`.

Compose service: **no `ports:` block**, joined to the Traefik network (name from Phase 0), one named volume at `/data`, `TZ=Europe/Amsterdam` unless the stack already sets it globally (it affects logs and `date` in the backup script; the ingest logic must not depend on it — see §5.1).

Follow the existing compose conventions found in Phase 0 — file layout, volume naming, restart policy, log driver, whether images are built on the host or pulled from a registry. This service should be visually indistinguishable from its neighbours in the compose file.

Environment: `DATABASE_URL=sqlite+aiosqlite:////data/app.db`, `PHOTO_ROOT=/data/photos`, `AUTHENTIK_USERNAME_HEADER=X-authentik-username`, `AUTHENTIK_EMAIL_HEADER=X-authentik-email`, `TRUST_AUTH_HEADERS=true`.

`TRUST_AUTH_HEADERS` defaults to **false**, and with it false the app refuses to start unless a dev-mode fake user is configured. This makes "someone ran it with `docker run -p 8000:8000` to test something" fail loudly instead of silently exposing both users' data.

---

## 10. Backup

Handover §7.6 flags this as open. Decision: nightly, on the host, before anything else exists to lose.

**First check Phase 0's finding on the existing backup job.** If the host already backs up Docker volumes, adding this app's volume to that job is the right answer and the script below is unnecessary — with one caveat that must be verified rather than assumed: a generic file-level volume backup will copy a live WAL-mode SQLite file, which is the corruption case described below. Either confirm the existing job quiesces the database, or run just the `sqlite3 .backup` line as a pre-hook and let the existing job handle the rest.

Standalone version, if nothing suitable exists:

```bash
#!/usr/bin/env bash
set -euo pipefail
STAMP=$(date +%F)
DEST=/backup/voortgang
mkdir -p "$DEST"
sqlite3 /var/lib/docker/volumes/voortgang_data/_data/app.db ".backup '$DEST/app-$STAMP.db'"
tar -C /var/lib/docker/volumes/voortgang_data/_data -czf "$DEST/photos-$STAMP.tar.gz" photos
find "$DEST" -name '*.db' -mtime +30 -delete
find "$DEST" -name '*.tar.gz' -mtime +30 -delete
```

`.backup` rather than `cp`, because copying a WAL-mode database under a live writer yields a corrupt file often enough to matter.

Off-site: `restic` to whatever remote you already use, with a repository password. This is body-composition data and nude-adjacent progress photos of two identifiable people — if any copy leaves the house it is encrypted at rest, and the restore path gets tested once, now, rather than discovered during an actual loss.

**[CORRECTION] No standalone backup script; a pre-backup hook on the existing job instead.** Phase 0 found `daily_home_backup.sh` already backing up all of `$USERDIR` to Proton Drive through restic, which the bind mount at `~/Docker/health/data` puts this service inside for free. The only genuine gap was the WAL quiesce this section warns about, so what Phase 10 added is `scripts/quiesce.sh` — invoked through a new `PRE_BACKUP_HOOKS` array in that job, before it stops any containers, writing `data/backup/app.db` via the container's own `sqlite3 .backup`. The hook is best effort: a failure logs and the rest of the night's snapshot still runs, because losing every other service's backup over one database would be the worse outcome.

**Restore reads `data/backup/app.db`, never the live `data/app.db` beside it** — the live file is in the snapshot too, but copied under a running writer. `scripts/restore-rehearsal.sh` is the rehearsal this section asks for: newest snapshot into a scratch directory, `PRAGMA integrity_check`, row counts, and an assertion that every `photos` row has a file behind it.

---

## 11. Build sequence

Each phase ends with a stated, checkable acceptance test. Do not start the next phase until the current one passes.

**Phase 0 — Reconnaissance (do this first, write no code)**
Work through the §0.1.1 inventory against the live system. Read the actual Traefik config, the actual compose files, the actual Authentik provider and outpost definitions. Look at how two or three existing protected services on `draak.org` are wired and copy that pattern.
✅ `README.md` has a "Target system as found" section naming: Traefik config style and version, the exact middleware chain names to reuse for base and for Authentik, whether that Authentik chain strips inbound `X-authentik-*`, the exact header names the outpost injects, the Authentik hostname, the Traefik network name, the entrypoint and cert-resolver labels, the compose file layout, the volume naming convention, the existing backup job's coverage, and both users' Authentik usernames.
✅ Every `<EXISTING_*>` placeholder in §4.2 and every open item in §12 items 1–2 is resolved with a real value.
✅ For each of §4.2(a), §4.2(b), §4.3 and §10, the README records one of: *covered by `<chain>`*, *partially covered, adding X*, or *not covered, defining new*.

Phases 1–4 do not depend on any of this and can proceed in parallel if you prefer — they are pure application code. Phase 5 hard-depends on Phase 0.

**Phase 1 — Skeleton and schema**
Alembic migration for all tables in §2. Pragmas from §2.1. `/healthz`. `/docs` reachable locally.
✅ `pytest` passes an empty suite; `alembic upgrade head` then `downgrade base` then `upgrade head` runs clean.

**Phase 2 — Pure computation, no HTTP**
`services/tdee.py`, `trend.py`, `goalline.py`, `metrics.py` with unit tests. Test against the seed data.
✅ The goal line through user 1's checkpoints returns 88.5 / 83.5 / 80.5 at weeks 14 / 28 / 42 to within 0.05kg, and the implied segment rates match −0.430% / −0.415% / −0.261% to three decimals.
✅ A synthetic series with week 11 excluded computes week 12's TDEE against week 10's midpoint using the real day count, and a 21-day gap returns `None`.
✅ A series spanning 2026-12-20 → 2027-01-10 produces monotonically ordered buckets with no duplicate or missing week.

**Phase 3 — Ingest, stage 1**
`POST /api/ingest` with token auth, raw-body logging to `ingest_events`, no parsing. Token creation via a temporary CLI so the endpoint is testable before the UI exists.
✅ `curl` with a valid token → 200 and a row; invalid token → 401 and an `auth_error` row with `user_id` null.
✅ **Deploy, then trigger one real export from each phone and read the payloads.** This is a hard gate — Phase 4 is written against those two payloads, not against §5.2's sketch.

**Phase 4 — Ingest, stage 2**
`services/healthexport.py` written against the captured payloads. Unit normalisation, bounds, COALESCE upsert, `DAY_ROLLOVER_HOUR`.
✅ Replaying a captured payload twice produces identical `daily_logs` rows and no duplicates.
✅ A weight-only payload for a date that already has calories leaves the calories intact. Assert this explicitly — it is the single most likely regression in the whole build.
✅ A kJ-flagged payload converts; an unknown unit is rejected and logged.
✅ A `23:30 +0200` calorie entry lands on that local date, not the next UTC one.

**Phase 5 — Auth boundary**
Register the app in Authentik following the house pattern. Add the router labels referencing the chains identified in Phase 0. Add only the middleware Phase 0 found genuinely missing. Router priorities, user auto-provisioning.
✅ Browser hits `https://health.draak.org` → Authentik login → identity resolves to the correct `authentik_username`.
✅ `curl -H "X-authentik-username: <the other user>" https://health.draak.org/api/me` from outside the network **does not** return that user's data. Run this test, whatever the config appears to promise. It is the one that matters.
✅ `curl` direct to the container from another container on the Traefik network fails, or the app refuses to serve because `TRUST_AUTH_HEADERS` gating catches it.
✅ `https://health.draak.org/manifest.webmanifest` returns 200 without a session.
✅ No middleware was defined that duplicates an existing chain's behaviour.

**Phase 6 — TDEE screen**
React app, tab bar, API client wrapper with the redirect guard, TDEE screen, `TdeeChart`, paste import.
✅ Real ingested data renders; the headline appears from the first usable pair, coloured red at zero trust and captioned as not yet worth acting on. *(Replaces the original "n of 6 good weeks" gate — see the §3.4 correction.)*
✅ Expiring the Authentik session mid-use triggers a clean reload to login, not a blank screen.

**Phase 7 — Goals, checkpoints, trend chart**
Goal setup form, checkpoint editor, `TrendChart` with the goal line and the divergence fill, encouraging metrics.
✅ Seed user 1's goal via the UI; the chart's goal line passes through all three checkpoints.
✅ Settings page issues an ingest token, shows it once, and the phone works with it. Retire the Phase 3 CLI.

**Phase 8 — Progress entries, photos, compare**
Upload with client resize, server re-encode, authenticated serving, compare slider.
✅ A HEIC upload from a real iPhone stores a correctly-oriented JPEG.
✅ `exiftool` on the stored file shows no GPS tags.
✅ User A requesting user B's `photo_id` gets 404.

**Phase 9 — Second user**
Onboard user 2 with an empty goal form. Collect her real numbers from her.
✅ Both users see only their own data across every screen. This is the definition of done — a multi-tenant app that has only ever run with one tenant is untested.

**Phase 10 — Operations**
Backup script on cron, one full restore rehearsal into a scratch directory, staleness banner verified by revoking a token for 48h (or by faking `last_used_at`).

---

## Appendix A — The system as found

*Phase 0 output, recorded here as §0.1 requires. Reconnaissance performed
2026-09-08 against the live configuration in `~/Docker`. This section exists so
no future session re-discovers it. Anything marked **UNVERIFIED** could not be
established from the filesystem alone and needs a live check.*

### Naming

The spec's §1 layout calls the project `voortgang/`. The directory that exists is
`~/Docker/health/`, and the house convention is that the service name,
directory name, compose filename and router prefix all match. **This build uses
`health` throughout** — service, container, router, compose file. Read
every `voortgang-*` identifier in the spec as `health-*`.

### Traefik

| Property | Value |
|---|---|
| Version | `traefik:3.6.7` |
| Config style | Docker labels for routers/services; file provider (`traefik/rules/cloudserver/`) for middlewares. Follow both. |
| Entrypoints | `web` (:80, permanent redirect to websecure), `websecure` (:443) |
| TLS | Configured **on the entrypoint**, not per-router. `dns-cloudflare` resolver, wildcard `draak.org` + `*.draak.org`. **Routers carry no `certresolver`/`tls` labels** — do not add any. |
| Network Traefik uses | `external` (`--providers.docker.network=external`), subnet `172.39.0.0/24`, Traefik static at `.8` |
| Docker provider | via `socket-proxy` (`tcp://socket-proxy:2375`), `exposedByDefault=false` |
| Router priority | **Not used anywhere in the stack.** No service sets `priority`. Multi-router services (nextcloud) rely on rule-length defaults. |

Reference service — `evtrip` is the closest analogue and the pattern to copy:
single origin, `chain-authentik@file`, no published ports, backend trusts
`X-authentik-username`. See `evtrip/docker-compose.evtrip.yml` labels and
`evtrip/app/src/auth.ts`.

### Middleware chains

Defined in `traefik/rules/cloudserver/middlewares-chains.yml`:

| Chain | Composition |
|---|---|
| `chain-no-auth@file` | rate-limit → secure-headers → crowdsec-bouncer |
| `chain-authentik@file` | rate-limit → crowdsec-bouncer → **authentik forward-auth** → secure-headers → compress |
| `chain-oidc@file` | bouncer → secure-headers → compress (for apps with their own auth) |
| `chain-basic-auth@file` | rate-limit → secure-headers → basic-auth |

**`<EXISTING_BASE_CHAIN>` = `chain-no-auth@file`**
**`<EXISTING_AUTHENTIK_CHAIN>` = `chain-authentik@file`**

`middlewares-rate-limit`: `average: 100`, `burst: 50`, no `period` (so Traefik's
default of 1s). Vastly more generous than the spec's suggested 10/min, and it is
already applied by `chain-no-auth`. Nothing to add.

### Authentik

| Property | Value |
|---|---|
| Host | `authentik.draak.org` — **same parent domain as `health.draak.org`**, so §4.5's PWA redirect requirement is satisfied |
| Pattern | Proxy provider + **embedded outpost** (`http://authentik:9000/outpost.goauthentik.io/auth/traefik`), forward-auth via `middlewares-authentik`. This is the house pattern; follow it. |
| Container | `authentik`, on `external`; own postgres (`authentik_postgresql`) and redis (`authentik_redis`) |
| Its own route | `chain-no-auth@file` |
| Declared `authResponseHeaders` | `X-authentik-username`, `-groups`, `-email`, `-name`, `-uid`, `-jwt`, `-meta-jwks`, `-meta-outpost`, `-meta-provider`, `-meta-app`, `-meta-version` |

`X-authentik-username` and `X-authentik-email` are both present in the declared
list, and `evtrip` consumes exactly those two in production — so the spec's
`AUTHENTIK_USERNAME_HEADER` / `AUTHENTIK_EMAIL_HEADER` defaults are correct.

**UNVERIFIED — confirm against a live request in Phase 1/5:** the declared list
is what the middleware asks for, not proof of what the outpost sends. Log all
inbound headers from the Phase 1 skeleton once, and read them.

**CONFIRMED (2026-09-08):** the outpost returns **302**, not 401, for an
unauthenticated `/api/*` request — redirecting to
`authentik.draak.org/application/o/authorize/...` with the original path carried
in the signed `state`. This is exactly the case §4.5 is written for: an in-app
`fetch()` follows that redirect and resolves with status 200 and an HTML body, so
the client wrapper must reject on content-type rather than on `res.ok`.

**CONFIRMED:** the header strip works. With a live session, a browser `fetch`
sending `X-authentik-username: <other user>` to `/api/me` returned the *caller's*
own identity, so the forged header was discarded before forward-auth.

**UNVERIFIED — blocks Phase 5 and Phase 9:** the two users' exact Authentik
`username` values. `evtrip` uses `stibbz` for user 1 in its own test invocations;
user 2's must come from the Authentik UI. These become `users.authentik_username`
and must match byte-for-byte.

### Docker / host

| Property | Value |
|---|---|
| Layout | Monolithic root `docker-compose.yml` with an `include:` list of `<service>/docker-compose.<service>.yml`. Add one line to that list, alphabetically. |
| Networks | `external` (internet-facing), `internal` (backend), `socket_proxy`. **Never declare `external: true`** for these in a per-service file. |
| Volume convention | **Bind mounts under `${USERDIR}/Docker/<service>/data`, not named volumes.** No service in the stack uses a named volume for app state. |
| TZ | Root `.env` sets `TZ`; services pass `TZ: $TZ`. Do the same. |
| Registry | None — images are built on the host (`build: ./app`, as evtrip does). |
| Monitoring | `uptime-kuma` is deployed; `prometheus` + `node-exporter` + `influxdb` collect host metrics. Container stderr goes to the json-file log driver (`max-size: 50m`, `max-file: 3`) — set the same on this service. |
| Security | Every service sets `security_opt: [no-new-privileges:true]` and a `healthcheck`. |

### DNS / TLS

Cloudflare DNS-01 wildcard for `*.draak.org` is issued on the `websecure`
entrypoint, so `health.draak.org` needs **no certificate work at all**.

**UNVERIFIED:** whether a `health.draak.org` DNS record exists. The sandbox has no
resolver access. Check in the Cloudflare dashboard; other hosts appear to be
proxied A/CNAME records rather than a wildcard, so one likely needs creating.
Ports 80/443 are firewalled to Cloudflare IPs only, so the record must be
**proxied**.

### Backup

`daily-backup.timer` → `daily_backup.sh` → `daily_core_backup.sh` +
`daily_home_backup.sh`, running as root with `HOME=/root`, restic → Proton Drive
through the single `rclone-restic-serve.service` session. `restic-prune.timer`
handles retention. `daily_home_backup.sh` backs up **all of `$USERDIR`** with an
explicit exclude list.

**Consequence: if this service stores its data at
`${USERDIR}/Docker/health/data`, it is backed up off-site, encrypted, with
zero new configuration.** That is the deciding argument for a bind mount over the
spec's named volume, and it also satisfies §10's off-site and
encrypted-at-rest requirements for the progress photos. Do not add the service to
the exclude list.

The one gap is exactly the one §10 warns about: the home job copies files live,
so a WAL-mode SQLite file would be captured mid-write. The script already has the
mechanism for this — `DB_CONTAINERS` (currently `dawarich_db`), stopped before the
snapshot and restarted after. Either add `health` to that array, or run a
`sqlite3 .backup` into the data directory as a pre-hook and let the running copy
be captured as a bonus. The bespoke `scripts/backup.sh` in §10 is **not needed**.

---

## Appendix B — §0.1.2 reconciliation

*Supersedes §12 "Still open", whose six items are all resolved or restated below.*

| Requirement | Finding |
|---|---|
| §4.2(a) header stripping | **NOT COVERED — must define.** No `customRequestHeaders` anywhere in the stack. `middlewares-chains.yml:29` has a commented-out `middlewares-authentik-headers` reference in `chain-authentik`, but that middleware **has never been defined**, and the commented position is *after* `middlewares-authentik`, where it would be useless. Define `middlewares-authentik-strip` in `middlewares.yml` and insert it into `chain-authentik` **as the first entry**, so every Authentik-protected service on the stack inherits the fix. |
| §4.2(b) router priority | **NOT COVERED — define locally.** Nothing in the stack sets `priority`; three routers on one host is a new case here. Set them explicitly per §4.2(b) rather than trusting rule-length defaults. |
| §4.2(c) no published port | **COVERED by convention.** No `ports:` on any Traefik-fronted service. Just don't add one. |
| §4.3 rate limiting | **COVERED by `middlewares-rate-limit`**, already inside both `chain-no-auth` and `chain-authentik` at 100/s burst 50. Define nothing. |
| §10 backup | **COVERED by `daily_home_backup.sh`**, provided data lives under `${USERDIR}/Docker/health/`. Only the SQLite quiesce step is missing. |

### Deviations from the spec body, as built

1. **`health`, not `voortgang`**, for every identifier — matches the
   directory and the stack's naming convention.
2. **Bind mount `${USERDIR}/Docker/health/data:/data`, not a named
   volume** (§9) — house convention, and it is what puts the data inside the
   existing off-site backup.
3. **No `scripts/backup.sh`** (§10) — superseded by the existing restic job.
   What Phase 10 added instead is `scripts/quiesce.sh`, a pre-backup hook for
   that job, plus `scripts/restore-rehearsal.sh`.
4. **No `certresolver` / `tls` router labels** (§4.2b) — TLS is configured on the
   `websecure` entrypoint stack-wide.

### Still open after Phase 0

- ~~Header names, DNS, outpost behaviour.~~ **All confirmed live** — see above.
  `X-authentik-username` and `X-authentik-email` both arrive as declared.
- User 1 is `Stibbz` (auto-provisioned as id 1). **User 2's username is still
  needed** — she gets it by logging in once, which provisions her. *Blocks Phase 9,
  which is deferred until the app is finished.*
- BUILD_SPEC §12 item 3 (bodyfat) and item 5 (theme) are **resolved as spec'd**:
  `show_bodyfat` defaults on, the field is collapsed behind a disclosure in the
  entry form, and it feeds none of the encouraging metrics either way;
  `theme_pref` defaults to `system` with a per-user override in Settings.
- §12 item 4, user 2's goal data, still has to come from her. Do not seed it
  from user 1's.
