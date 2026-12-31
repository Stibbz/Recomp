# recomp

Body-recomposition tracker (weight / TDEE / goals) for two users, at
`recomp.draak.org`. FastAPI + SQLite backend, React 18 + Vite PWA served by
FastAPI at `/`, behind Traefik + Authentik forward-auth.

Renamed from `health` on 14 Dec 2026, when `health-hub` took `health.draak.org`
to serve Apple Health data. Everything moved: hostname `health.draak.org` ->
`recomp.draak.org`, directory `health/` -> `recomp/`, compose file and service
key, `container_name`, the bind mount `${USERDIR}/Docker/recomp/data`, the
Traefik routers (`recomp-public` / `recomp-ui`, service
`recomp-svc`), the Access app `Recomp`, and the GitHub repo `Stibbz/Recomp`.
The database is `data/app.db` and was never renamed. Re-add the PWA to the Home
Screen at the new address; nothing is cached locally (`sw.js` refuses to cache
`/api/*`), so no data moves. `BUILD_SPEC.md` still says `health` throughout --
it is the historical spec and was deliberately left alone.

Nothing posts to `/api/ingest` any more. The phone pushes to the hub, and the
hub -> `daily_logs` puller does not exist yet, so until it ships this app's
weight and calorie data only changes by hand. Since 19 Dec 2026 the endpoint is
also unreachable from outside: the `recomp-ingest` router and its Access bypass
are gone, so `/api/ingest` falls to `recomp-ui` (Access + Authentik). The route
and its tokens still exist in the app; the puller should call it, or the DB,
over `internal` rather than reopening the public path.

Specs: `BUILD_SPEC.md` is **authoritative** (appendices A and B hold the Phase 0
recon of the live stack and the reconciliation); `README.md` carries the deploy
runbook and build status; `BACKLOG.md` lists API/UI gaps, inconsistencies and
designs still needed; `DESIGN.md` is how it looks and behaves.

## Commands

```bash
cd backend
uv sync
export DATABASE_URL="sqlite+aiosqlite:///./dev.db"
export PHOTO_ROOT=./dev-photos STATIC_ROOT=../frontend/dist
export TRUST_AUTH_HEADERS=false DEV_USERNAME=Stibbz
uv run alembic upgrade head
uv run pytest                      # full suite, ~7s
uv run alembic check               # models vs migrations, after any model edit
uv run uvicorn app.main:app --reload

cd frontend
npm run build                      # tsc -b && vite build -> dist/
npm run typecheck
```

`sudo docker compose up -d --build recomp` from `~/Docker/` to deploy.

## Gotchas

- **`PHOTO_ROOT` and `STATIC_ROOT` default to container paths.** Without them
  set, local startup dies on a read-only `/data`. Not obvious from the error.
- **The Authentik username is `Stibbz`, capital S.** `current_user` does an
  exact-match lookup and **auto-provisions on miss**, so `DEV_USERNAME=stibbz`
  silently creates a second, empty user instead of failing. If local data looks
  mysteriously absent, check the casing first.
- **The database runs in WAL mode.** `cp data/app.db` leaves uncheckpointed
  rows behind and looks empty-ish; use `sqlite3 data/app.db ".backup target"`
  for any snapshot. Never point a dev server at `data/app.db` in place.
- **Pydantic request-schema defaults beat column defaults.** `model_dump()`
  always includes a defaulted field, so a literal in `GoalIn` is written on
  every create regardless of the column's `server_default`. Source such values
  from the service constant (`DEFAULT_ROLLING_WEEKS`) rather than restating them.
- **Exclusion flags are user state; ingest must never write them.**
  `upsert_daily_log` touches value and source columns only, so a phone re-push
  cannot resurrect a day switched off by hand. There is a test pinning this.
- **Migrations apply on container start** (`alembic upgrade head` is in `CMD`),
  so a schema change is live only after the next deploy. `0002` adds the
  exclusion columns and moves `tdee_rolling_weeks` 6 → 8.
- **`frontend/.design-sync/ds-entry.ts` is a hand-maintained barrel**, and its
  `import "../src/styles/tokens.css"` looks unused but is load-bearing — it is
  how the custom properties reach the synced bundle. A new shared component does
  not reach the design system until it is added there *and* to
  `componentSrcMap`. Re-sync with `/design-sync`; see
  `frontend/.design-sync/NOTES.md` for the rest.
- **A Pydantic model with a field called `date` shadows the type in its own class
  body.** `date: date | None = None` fails at import with "unsupported operand
  for |: NoneType and NoneType", because the annotation resolves against the
  default that was just assigned. `schemas.OptionalDate` exists for this; a bare
  `date: date` (no default) is fine, which is why it only bites the patch models.
- **`exif_transpose` must run before the EXIF-free save** in
  `services/photostore.py`. It bakes the rotation into the pixels; reverse the
  two and every portrait photo is stored sideways with the tag that said so
  discarded. Never pass `exif=` to `Image.save` here — that restores the GPS.
- **The test dataset is a second user row, not a flag on the rows.** With
  `SANDBOX_ENABLED=true`, `deps.current_user` serves a shadow user
  (`<name>#sandbox`, `sandbox_of_user_id` set) whenever the real row's
  `sandbox_active` is on. Every router is untouched by this and must stay that
  way — the isolation is the `user_id` scoping that already separates two
  people, so no query can forget to filter. A row-level `is_test` flag cannot
  work here at all: `UniqueConstraint(user_id, date)` would collide a test day
  with the real day of the same date. Ingest and the token routes deliberately
  depend on `real_user` instead: the phone writes real days whatever the toggle
  says. `POST /api/me/sandbox` is the entire API — the dataset itself was
  seeded once by `scripts/seed-test-data.sql` and there is no endpoint that
  builds or destroys it. Photos were not copied, so check-in photos are the one
  flow the test set cannot exercise.
- **A username containing `#` is refused in `real_user`.** The shadow's identity
  key is the real one plus the suffix, so such a header would resolve a lookup
  straight onto the test dataset, or collide with it on auto-provision.
  Authentik does not issue one and Traefik strips client headers; the check is
  what keeps that a fact rather than two assumptions holding each other up.
- **`.app` needs `height: 100%`, not `min-height`.** `main` is the scroll
  container and only becomes one if its parent has a definite height to divide
  up. With `min-height` it grows to fit instead, `main` never develops overflow,
  and the document scrolls behind it — which looks fine until you use a wheel:
  `main` is still an `overflow-y: auto` box with nothing to scroll, and its
  `overscroll-behavior: contain` stops the event chaining out, so only dragging
  the scrollbar works.
- **A metric ingest reporting `days_written: 0` is a success, not a failure.**
  Only weight and dietary energy have `daily_logs` columns; every other metric
  in `healthexport.METRICS` lands in `daily_metrics` and is counted under
  `metrics_written`. Check that field before debugging a "silent" macro push.
  The table is deliberately unread — macros and steps are collected now so the
  history exists when something needs it, and `raw_payload` could not serve that
  purpose because `prune_raw_payloads` keeps only the last 20 per user.
- **A 204 has no content type**, and `api/client.ts` treats a missing
  `application/json` as an expired session. The status check has to come first or
  every successful DELETE reloads the page.

- **The CSP has no `unsafe-inline`** (`security.py`). An inline `<script>` or
  `<style>` in `index.html` or `404.html` is silently dropped in production and
  works under `npm run dev`. React's `style=` props are fine.
- **Dates in the client go through `lib/dates.ts`.** `new Date(day).toISOString()`
  is yesterday anywhere east of Greenwich; it used to end every goal a day early.
  Numbers go through `lib/number.ts`: `type="number"` drops a Dutch comma, so
  "91,5" was saved as 915.
- **`api/client.ts` does not follow redirects.** A redirect is how a signed-out
  request looks. Do not go back to reading "not JSON" as signed out: one 500 then
  reloads the page for ever.
- **A deleted check-in or photo is still there for five seconds.** `Toast.tsx`
  holds the request until Undo has passed, and `App.tsx` filters it out meanwhile.
  Call `settle()` before writing something the pending delete could hit.

## Architecture

```
backend/app/
  services/          pure functions, no DB access -- all the real logic
    tdee.py            span-based estimate, Theil-Sen slope, cell classification
    trend.py           7-day trailing weight trend (>=3 readings or None)
    goalline.py        piecewise geometric interpolation through checkpoints
    metrics.py         encouraging metrics (§3.6)
    healthexport.py    ingest payload parsing, unit + plausibility bounds
    photostore.py      decode, orient, downscale, strip EXIF; on-disk layout
  security.py        response headers, cache rules, cross-site write check
  clock.py           today() in the local zone, and the earliest plausible date
  routers/           thin: load rows, call a service, shape the response
frontend/src/
  App.tsx            loading, retry, tabs; which page is in the #address
  screens/           Progress / Tdee / Goal / Data (+ Settings behind a gear)
  components/charts/ hand-written SVG; no chart library
  lib/               rate.ts, trust.ts -- score -> colour -> wording
                     photo.ts -- canvas resize before upload
                     route.ts, draft.ts, dates.ts, number.ts, ladder.ts
scripts/             quiesce.sh (backup pre-hook), restore-rehearsal.sh
```

**Every derived number is computed server-side** and read from `/api/metrics/*`.
The trend, the goal line and the metrics built on them are one set of rules; a
second implementation in the client would drift. Screens only format.

## Domain rules that look like bugs but aren't

- **The weekly rate is an output of the checkpoints, never a stored constant**
  (§3.5). No goal field holds a rate and no form asks for one.
- **Losing weight makes the slope negative, so subtracting it raises TDEE above
  intake.** Correct. Do not "simplify" the sign away.
- **No week is ever excluded from TDEE.** The old completeness gate coupled
  weight and calorie data through `n_complete`, which threw away good weigh-ins
  over thin food logging. `confidence` on a weekly bucket is now descriptive
  only and gates nothing.
- **Photos are served by a route, never `StaticFiles`.** The layout is
  `<user_id>/<entry_id>/<angle>.jpg`, so a mount would make every photo readable
  by anyone who can increment two integers. Ownership is a join inside the query
  on purpose; a miss is 404 rather than 403 so the id is never confirmed.
- **Red is allowed only for data quality and for a field that needs fixing**,
  never for a weight, rate, pace or checkpoint (§8.1), and no longer for
  destructive buttons: those ask first or offer Undo instead. The rate gradient stops at amber on
  purpose.
- **Colour has two vocabularies and they don't mix.** `--accent` marks what
  responds (main button, selection, focus, current tab); the data is ink and
  grey. Never the accent on a data series, never a verdict colour on a button.
  `DESIGN.md` has the rest, with every exception to the design guide and why.

## Conventions

- `BUILD_SPEC.md` records deliberate departures as **`[CORRECTION]` blocks**
  rather than silent edits. Follow that pattern — the spec stays authoritative
  and the reasoning stays with it.
- Tests that seed data must seed it **in the past** (only finished days count as
  intake) and **relative to the clock**, not to a literal date that will roll by.
  See `recent_monday()` in `tests/test_daily_metrics.py`.
- Per-module pytest fixtures are the house style here; each API test file
  defines its own `db_file` / `client`.
