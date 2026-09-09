# Body Recomposition Tracker

Self-hosted weight/TDEE/progress tracker for two users, joining the existing
`draak.org` Docker + Traefik + Authentik stack.

Specs: [`BUILD_SPEC.md`](BUILD_SPEC.md) (authoritative), [`HANDOVER.md`](HANDOVER.md)
(requirements background).

---

## Build status

| Phase | State |
|---|---|
| 0 — Reconnaissance | Done (below) |
| 1 — Skeleton and schema | Done — 8 tables, Alembic `0001`, `/healthz`, `/docs` |
| 2 — Pure computation | Done — `tdee` / `trend` / `goalline` / `metrics`, all acceptance gates green |
| 3 — Ingest, token auth | Done — deployed, both phones' payloads captured |
| 4 — Parser and upsert | Done — units, bounds, local dates, non-destructive upsert |
| 5 — Auth boundary | Done — header identity, auto-provisioning, `/api/me`, tokens, ingest status |
| 6 — TDEE screen | Done — React shell, tab bar, session guard, TDEE screen, chart, paste import, PWA |
| 7 — Goals and checkpoints | Done — goal editor, checkpoints, `TrendChart`, encouraging metrics |
| TDEE rework | Done — span-based robust estimate, trust surfacing, Data tab |
| 8 — Progress entries, photos, compare | Done — client resize, server re-encode, EXIF stripped, wipe compare |
| 9 — Second user | Deferred by choice, not blocked by code. Needs her Authentik login and her own numbers |
| 10 — Operations | Done — SQLite quiesce hook in the nightly restic run, restore rehearsal script, staleness window pinned by a test |

### Frontend

React 18 + Vite + TypeScript in `frontend/`, built to static assets and served
by FastAPI at `/`. No chart library: all three charts are hand-written SVG, and
the whole bundle is ~55 KB gzipped.

```bash
cd frontend
npm install
npm run build      # -> dist/, copied into the image by the Dockerfile
npm run dev        # proxies /api to 127.0.0.1:8000
```

For `npm run dev` to have an identity, run the backend with
`TRUST_AUTH_HEADERS=false DEV_USERNAME=<your username>` — there is no Authentik
in front of it locally.

Every derived number is computed server-side and read from `/api/metrics/*`.
The trend, the goal line and the metrics built on them are one set of rules; a
second implementation in the client would drift out of agreement with the first,
so the screens only format what the API sends.

### Goals and the line

A goal is a start anchor, its checkpoints, and a target. `/api/metrics/trend`
returns the weight trend and the goal line on **one date axis**, so the chart's
divergence fill is a per-index comparison — a client-side date join is the one
place that could silently draw the wrong story.

Two consequences worth knowing before changing anything here:

- **The weekly rate is an output, never an input** (§3.5). It is interpolated
  from the checkpoints, which is why no goal field holds a rate and no form asks
  for one. `GET /api/goals` returns the implied `segments` so the UI can show
  the taper without deriving it a second time.
- **The axis spans the whole goal**, past today and out to the target date, so
  the line reads as a plan rather than a record. The trend simply stops where
  the data does, and `TrendChart` windows to the interesting part — otherwise
  four weeks of real data would be a tenth of the width.

Clearing a checkpoint's `target_weight_kg` (an explicit `null` on the PATCH)
makes it visual-only and drops it as an anchor, which is how the line stops
bending through a milestone that is about how clothes fit rather than a number.

### The goal form

Two rules, both in `components/GoalForm.tsx`:

- **Whole weeks, never dates.** A goal is 42 weeks long; checkpoints sit at week
  10, 20, 30. Durations are offered as 14 / 28 / 42 / 52 (42 by default) and the
  checkpoint ladder is generated at an interval you pick. Dates are shown, but
  they are outputs — which is also what §3.5 wants, since the line interpolates
  over week numbers.
- **Suggestions are placeholders.** Every weight field shows a value at
  0.4 %/week the way a search box shows "Search…", and it vanishes on first
  keystroke. **An untouched field commits the suggestion it was displaying**, so
  the form can be submitted with no typing at all and saves exactly the plan it
  was showing. Suggestions cascade from the anchor above, so editing week 20
  re-derives every later suggestion from what you actually typed.

From 95 kg over 42 weeks that yields 89.8 / 84.9 / 80.3 kg — the shape of the
spec's seed goal, shifted for the heavier start.

Beside each target the form reports the rate that target implies against the
anchor above it, coloured on a gradient: grey at 0 %, green across the durable
0.3–0.5 % band, amber by 1 %, and a deeper amber beyond. **No red at any point
on the scale** (§8.1) — an ambitious plan is not an error. The wording carries
the same meaning as the colour for anyone the hues do not reach, and the top
band reads "faster than tends to stick" rather than anything scolding.

### TDEE, and how it differs from the spreadsheet

This replaces `TDEE variant with bf 3.06.xlsx` ([rescue thread][tdee-thread]).
Same physics — `intake − Δweight × kcal/day` — and the same bodyweight × 13
kcal/lb seed. Four deliberate departures:

| | Spreadsheet | Here |
|---|---|---|
| Missing days | carried forward, so one weigh-in becomes seven readings | a gap is a gap; the margin reflects it |
| Rate of change | difference of two weekly averages | Theil–Sen over every weigh-in in the window |
| A bad reading | enters the average, then propagates into the blanks | resisted by the median, flagged for review |
| Uncertainty | none | ± on the number, and a trust score driving the colour |
| Excluding a day | impossible — blanking a cell triggers carry-forward | per-value toggles on the Data tab |

**Do not adopt the sheet's advice to type the weekly average into skipped days.**
It fabricates points that flatten a regression. The estimate here handles gaps
natively; hand-imputed rows would actively make it worse. Anything backfilled
from a sheet that was maintained that way is worth switching off.

**The number appears immediately** and is honest about being worthless at first.
On two weigh-ins a day apart it reads ~2,750 ± 400 at 0% trust, in red, captioned
as not worth acting on. The seed carries it early; the measurement takes over
within weeks. There is no six-week blank.

**Only finished, plausible days count as intake:** date strictly before today
(today is still being eaten) and within 800–6000 kcal. A 400 kcal day is a
part-logged day, not a 400 kcal day.

**Opening water loss is flagged, not silently absorbed.** A drastic diet change
sheds water first, and counted as fat it implies an enormous TDEE — the failure
every user in that thread hit and fixed by deleting their first week. Fast early
drops are marked suspect with a one-tap exclude. The window is anchored to the
start of *logging*, not `goal.start_date`; those routinely differ.

`goal.tdee_rolling_weeks` is the **window length** (default 8), not a count of
qualifying weeks. Eight is near the minimum of noise-plus-lag: shorter is
jumpier, longer lags because TDEE genuinely falls as weight comes off. The sheet
defaults to 12; its ancestor used 4.

[tdee-thread]: https://www.reddit.com/r/Fitness/comments/4mhvpn/adaptive_tdee_tracking_spreadsheet_v3_rescue/

### Progress entries and photos

An entry is a date, whatever was measured that day, and up to one photo per
angle (`front` / `side` / `back`). It is deliberately not a `daily_log`: the
daily rows are a machine feed the phone overwrites nightly, and these are typed
by hand and never touched by ingest. `POST /api/progress` upserts on the date
rather than 409ing, because the add form is the editor — someone who takes the
front photo in the morning and the side one that evening is filling in one
entry, not colliding with it.

The image path runs twice on purpose. The browser resizes to 1600px and encodes
JPEG at 0.82 first, which converts HEIC on iOS (Safari's canvas decodes it
natively) and turns a 4MB cellular upload into ~250KB. The server then re-decodes
whatever actually arrived, because a Shortcut or a desktop drag-and-drop still
delivers the original.

Two properties are load-bearing and both have tests:

- **`exif_transpose` runs before the EXIF-free save.** Reverse them and every
  portrait photo is stored sideways, permanently, with no way back.
- **The stored file has no EXIF at all**, which is what keeps the home address
  out of a set of shirtless photos taken in it.

Photos are served by `GET /api/photos/{id}`, never `StaticFiles`: the layout is
`<user_id>/<entry_id>/<angle>.jpg`, so a mount would make every photo readable by
anyone who can increment two integers. Ownership is a join in the query, not a
separate `if` a later refactor can drop, and a miss is 404 rather than 403 so the
id is never confirmed to exist.

The compare view overlays the two photos and wipes between them rather than
placing them side by side. Two thumbnails of the same person months apart just
look like two pictures of the same person; the difference only reads when the
same shoulder sits in the same place.

### Backup and restore

Covered by the existing `daily_home_backup.sh` restic job — the data lives at
`~/Docker/health/data`, inside `$USERDIR`, so it goes off-site encrypted with no
new configuration. Do not add it to that script's exclude list.

The one gap §10 warns about is closed by a pre-backup hook. The job now runs
`PRE_BACKUP_HOOKS` before it stops any containers, and
`scripts/quiesce.sh` uses the container's own `sqlite3` to write a consistent
`data/backup/app.db` through SQLite's `.backup`. It is best effort by design: a
failure logs and the night's backup of everything else still runs.

**Restore reads `data/backup/app.db`, not the live `data/app.db` beside it.**
The live file is captured too, but it is copied under a running writer in WAL
mode, so it is only trustworthy if the container happened to be stopped.

Rehearse it — the point is to know the answer before a real loss:

```bash
sudo /home/stibbz/Docker/health/scripts/restore-rehearsal.sh
```

It restores the newest snapshot into a scratch directory, runs
`PRAGMA integrity_check`, counts the rows, and asserts every `photos` row has a
file behind it. Nothing live is touched.

### Running the backend locally

```bash
cd backend
uv sync                       # container targets Python 3.12
export DATABASE_URL="sqlite+aiosqlite:///./dev.db"
export PHOTO_ROOT=./dev-photos STATIC_ROOT=../frontend/dist
export TRUST_AUTH_HEADERS=false DEV_USERNAME=stibbz
uv run alembic upgrade head
uv run pytest
uv run uvicorn app.main:app --reload
```

`PHOTO_ROOT` and `STATIC_ROOT` default to the container's paths, so without them
startup dies on a read-only `/data`.

`uv run alembic check` asserts the models and the migration still agree; run it
after any model change.

---

## Deploy runbook (Phase 3)

Claude Code's sandbox has no `sudo` and no Docker socket, so every step here is
yours to run. Steps 1 and 2 are prerequisites; nothing works without them.

### 1. DNS

Create `health.draak.org` in Cloudflare as a **proxied** record, matching how
`evtrip.draak.org` is set up. Ports 80/443 are firewalled to Cloudflare ranges,
so an unproxied record is unreachable. No certificate work is needed — the
`websecure` entrypoint already carries the `*.draak.org` wildcard.

### 2. Authentik

Register a new application + proxy provider following the pattern used for
evtrip, forward-auth mode, external host `https://health.draak.org`. Then note
**both users' exact `username` values** — they become `users.authentik_username`
and must match byte-for-byte.

### 3. Traefik middleware (already edited, needs a reload)

`middlewares-authentik-strip` has been added to
`traefik/rules/cloudserver/middlewares.yml` and inserted as the **first** entry
of `chain-authentik`. This affects every Authentik-protected service, which is
the point — it closes the forged-header gap stack-wide. Traefik's file provider
watches `/rules`, so it should pick this up live; confirm with:

```bash
sudo docker compose logs traefik --since 2m | grep -i error
```

### 4. Bring it up

```bash
cd ~/Docker
sudo docker compose up -d --build health
sudo docker compose logs -f health
```

Expect `alembic upgrade head` to run once, then uvicorn to bind. The container
runs as `${PUID}:${PGID}` so it can write `health/data/`.

### Ingest contract

**[CORRECTION to BUILD_SPEC §5.2/§5.3.]** The spec assumed Health Auto Export,
whose payload schema had to be discovered from a live capture. That app's REST
automations are behind a ~€30 tier, so the phones post from a free **iOS
Shortcut** instead — which means the payload shape is *ours*, defined here, and
there is nothing to reverse-engineer. `parse_payload` in
`services/healthexport.py` is written against this contract, not a sketch.

**The primary shape is raw samples over a trailing week**, bucketed into local
days server-side. Building per-day totals inside Shortcuts would need a repeat
loop with per-day date filters; sending the samples keeps the phone side to a
flat list of actions, and puts the local-date and rollover rules in one tested
place.

```
POST https://health.draak.org/api/ingest
Authorization: Bearer <that phone's token>
Content-Type: application/json

{
  "weight_values": [93.8, 93.6],
  "weight_dates":  ["2026-09-14 07:12:00", "2026-09-15 07:04:00"],
  "energy_values": [600, 700, 830, 2100],
  "energy_dates":  ["2026-09-14 08:30:00", "2026-09-14 13:10:00",
                    "2026-09-14 19:40:00", "2026-09-15 19:00:00"],
  "energy_unit": "kJ"
}
```

Timestamps are **local wall-clock, no offset** — the phone has already resolved
its own timezone, so nothing here converts. Value and date arrays must be the
same length. Weight takes the **earliest** reading of each day (the morning
weigh-in); energy is **summed** per day. Bounds apply to the day's total, never
to a single meal.

Because Apple Health is the source of truth, re-sending the week is how
retroactive edits propagate: add a forgotten meal to a day two days back in Yazio
and the next push corrects that day. Values written by hand in the UI are the one
exception — they are never overwritten by ingest.

A simpler per-day shape is also accepted, which is what to use for a `curl` test
or the paste-import backfill:

```json
{"date": "2026-09-14", "weight": 93.8, "energy": 2130}
```

| Field | Notes |
|---|---|
| `date` | `YYYY-MM-DD`, or a timestamp. **Local, never UTC** — see §5.1. A time before 04:00 belongs to the previous day. |
| `weight` | kg by default. Alias `weight_kg`. |
| `weight_unit` | `kg`, `lb`, `g`. Unknown units are a hard reject. |
| `energy` | kcal by default. Aliases `calories`, `dietary_energy`. |
| `energy_unit` | `kcal`, `kJ`, `cal`. Read, never assumed — a kJ figure taken as kcal is a 4.184x error. |

That shape may be one object, a bare array, or `{"days": [...]}`. Either value
may be omitted; a day needs at least one.

Behaviour common to both shapes:

- **Idempotent** on `(user_id, date)`, so a Shortcut that fires twice, or a week
  window that overlaps yesterday's, is harmless.
- **Non-destructive.** A weight-only push never blanks an existing calorie total.
- **A bad field costs only that field**, and a bad day only that day. The morning
  push has a real weight and no food logged yet; rejecting the day outright would
  throw the weigh-in away daily.
- **An energy total below 300 kcal is treated as absence, not a fault** —
  incomplete logging rather than a bad reading. Above 10000 is a fault. Flagging
  the low end would mark nearly every push as failed once a whole week is in
  scope, drowning the signal that ingestion has genuinely broken.
- **A push that finds nothing new still records `status = 'ok'`**, so the
  staleness banner (§5.5) can tell silence from breakage.

Known limitation: deleting *every* food entry for a day in Yazio leaves that day's
stored calories unchanged, because a zero total is indistinguishable from "Health
has not synced yet". Clear it by hand in the UI; a manual edit then also pins it
against future ingests.

Health Auto Export's nested `{"data":{"metrics":[...]}}` shape is **not**
supported. Adding it later is roughly an hour's work if the app is ever bought.

### 5. Issue a token per phone

Settings → **Phone sync** → *Create a token*, signed in as the user that phone
belongs to. The raw token is shown **once**; it goes into that phone's Shortcut
as an `Authorization: Bearer <token>` header. Repeat for the second phone from
her own session — the two must never share one, and issuing a token for someone
else is not possible by design.

The same screen lists and revokes tokens, and shows when each was last used. The
Phase 3 `app.cli` helper that predated it was retired in Phase 7.

### 6. Verify the boundary before trusting it

> `/api/me` arrived with Phase 5 — rebuild the image before running these, or
> they 404 regardless of what headers you send and prove nothing. Until the
> frontend lands, `/` serves a placeholder that fetches `/api/me` and shows which
> user the server thinks you are; that page is the quickest confirmation that SSO
> is wired correctly.

```bash
# Unauthenticated UI request -> Authentik, never the app
curl -sSI https://health.draak.org/api/me

# THE ONE THAT MATTERS: a forged identity header must not be honoured.
curl -sS -H "X-authentik-username: <the other user>" https://health.draak.org/api/me

# Ingest with a bad token -> 401, and an auth_error row with a null user_id
curl -sS -X POST https://health.draak.org/api/ingest \
  -H "Authorization: Bearer nonsense" -d '{}'
```

### 7. Build the Shortcut and run it once

Each phone gets a Shortcut that reads today's weight and dietary energy from
Health and POSTs the contract above. Run it by hand once, then check what landed:

```bash
sudo docker compose exec health sqlite3 /data/app.db \
  "SELECT id, user_id, received_at, status, payload_bytes FROM ingest_events ORDER BY id DESC LIMIT 10;"

sudo docker compose exec health sqlite3 /data/app.db \
  "SELECT raw_payload FROM ingest_events WHERE status='ok' ORDER BY id DESC LIMIT 1;"
```

Two rows with `status = 'ok'` and two different `user_id` values means the whole
path works: DNS, TLS, Traefik routing, token auth, parsing and per-user scoping.

Since the payload contract is ours, this is a verification rather than a
discovery gate — but still do it before relying on the daily schedule. The
failure mode it catches is a Shortcut whose date or unit formatting differs from
what was intended, which the `ingest_events` row makes obvious.

**Local venv caveat:** this machine could not fetch a standalone Python 3.12
(blocked host), so the working `.venv` here is the system 3.14. Every test passes
on it and `uv.lock` is resolved universally across `requires-python >=3.12`, but
the authoritative run is the container's 3.12.

---

## Target system as found

Phase 0 reconnaissance, performed 2026-09-08 against the live configuration in
`~/Docker`. This section exists so no future session re-discovers it. Anything
marked **UNVERIFIED** could not be established from the filesystem alone and
needs a live check.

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

## §0.1.2 reconciliation

| Requirement | Finding |
|---|---|
| §4.2(a) header stripping | **NOT COVERED — must define.** No `customRequestHeaders` anywhere in the stack. `middlewares-chains.yml:29` has a commented-out `middlewares-authentik-headers` reference in `chain-authentik`, but that middleware **has never been defined**, and the commented position is *after* `middlewares-authentik`, where it would be useless. Define `middlewares-authentik-strip` in `middlewares.yml` and insert it into `chain-authentik` **as the first entry**, so every Authentik-protected service on the stack inherits the fix. |
| §4.2(b) router priority | **NOT COVERED — define locally.** Nothing in the stack sets `priority`; three routers on one host is a new case here. Set them explicitly per §4.2(b) rather than trusting rule-length defaults. |
| §4.2(c) no published port | **COVERED by convention.** No `ports:` on any Traefik-fronted service. Just don't add one. |
| §4.3 rate limiting | **COVERED by `middlewares-rate-limit`**, already inside both `chain-no-auth` and `chain-authentik` at 100/s burst 50. Define nothing. |
| §10 backup | **COVERED by `daily_home_backup.sh`**, provided data lives under `${USERDIR}/Docker/health/`. Only the SQLite quiesce step is missing. |

### Deviations from BUILD_SPEC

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
