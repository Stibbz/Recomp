# Handover: Body Recomposition Tracker — Prototype → Dockerized Multi-User App

**Status:** Planning handover for implementation (target audience: Claude Code / a future dev session)
**Author context:** Written after a design conversation; no code for the target architecture has been written yet. A throwaway HTML prototype exists (see below) but **must not constrain any architecture decision** in the real build.

---

## 0. Read this first: prototype vs. target

There are two artifacts in play and they are not peers:

- **The prototype** is a single-file HTML/JS page using browser-local `window.storage` for persistence. It was built fast, in-chat, to let the user shape *requirements* (what fields matter, what the compare view should feel like, how TDEE should be derived). It has no backend, no auth, no multi-user support, and its storage mechanism is a dead end — it will not run in the Docker target.
- **The target** is a self-hosted Docker service behind the user's existing Traefik + Authentik stack, supporting two users with independent goals and independent Apple Health-derived data streams.

**Rule for whoever builds this next: the prototype is a requirements sketch, not a spec to port.** Where the prototype's structure (data shapes, UI flow, calculation logic) is genuinely reusable, reuse it. Where it conflicts with what the target architecture needs (e.g. single-blob storage, no user scoping, no auth boundary), rebuild it properly rather than adapting the shortcut. Concretely: don't let "the prototype stored one JSON array per entry" talk you into a schema that doesn't scope cleanly by `user_id`. Design the target's data model and API first from the requirements below, then treat the prototype purely as a UI/UX and formula reference.

---

## 1. What the prototype currently does

File: a single self-contained `.html` artifact (vanilla JS, no build step, no framework). Two tabs:

### Tab 1 — Progress & photos
- Configurable plan start date; all "week N" labels are computed relative to it.
- Per-entry log (intended cadence: every 4 weeks) with: date, weight (kg), bodyfat % (explicitly flagged low-confidence in the UI — see §5), waist (cm), chest/shoulders (cm, optional), free-text notes, and up to 3 photos (front/side/back).
- Photos are compressed client-side (canvas resize to ~800px, JPEG ~0.72 quality) before storage, to stay under storage size limits.
- Timeline view of all entries, editable/deletable.
- Compare view: pick two logged moments that share a photo angle, get a drag-slider before/after comparison plus a delta readout (weight, bodyfat, waist, days between).
- Storage: browser-local key-value store, one key for lightweight metadata (`entries-meta`), one key per entry for its photos (`photos:<id>`), split specifically to avoid rewriting photo blobs on every metadata edit.

### Tab 2 — TDEE calculator
- Rationale (confirmed with the user): they used to derive their real TDEE by logging daily weight (every morning, post-wake, post-bathroom) and daily calorie intake, then reading the trend. This is the same method, rebuilt.
- Daily log: date, morning weight (kg), calories eaten that day.
- Bulk paste-import: lines of `date, weight, calories` (comma/semicolon/tab tolerant, flexible date format), because there's no live integration with Yazio/VitaDock+ available to the prototype (browser sandbox, no API access — see §3 for why the real version *can* do better).
- Weekly aggregation (ISO week buckets): average weight, average calories, and a derived weekly TDEE:

  ```
  weekly_TDEE = avg_calories_that_week − (Δ avg_weight_kg vs previous week × kcal_per_kg ÷ 7)
  ```

  Default `kcal_per_kg = 7700`, both this constant and the rolling-average window (default 6 weeks) are user-adjustable. Weeks with fewer than 4 logged days are flagged low-confidence and excluded from the headline number; 5+ days is "good" confidence.
- Headline metric: rolling average of the last N weekly TDEE values (not the raw weekly number, which is noisy).
- Trend chart: raw weekly TDEE (thin grey line) vs. rolling average (bold accent line), plain inline SVG.

### Known prototype limitations (all expected — this is why we're rebuilding)
- No auth, no multi-user — everything is one anonymous browser's local storage.
- No real data ingestion — the user manually copy-pastes exported numbers.
- No persistence across devices/browsers.
- Checkpoints (week 14/28/42) and goal numbers were hardcoded for one specific person's plan — not a reusable goals model.
- Dark-mode-only visual design, not yet using iOS-native conventions (see §6).

---

## 2. Target architecture

### 2.1 Stack
- **Backend:** FastAPI (Python). Async, self-documenting (`/docs`), easy to keep small.
- **Database:** SQLite, single file on a mounted volume. This is a 2-user personal tool — no case for Postgres/MySQL here unless a concrete need shows up later.
- **Photo storage:** files on the same volume (e.g. `/data/photos/<user_id>/<entry_id>/<angle>.jpg`), DB stores the relative path only. Do not store image blobs in SQLite.
- **Reverse proxy / auth:** the user's existing Traefik + Authentik stack. This app is a new service joining that stack, not a new auth system.
- **Packaging:** one Dockerfile, one service block added to the existing docker-compose alongside Traefik/Authentik, one named volume for the SQLite file + photos.

### 2.2 Two authentication paths — this is the architecturally important part

There are two fundamentally different callers, and they must use two different auth mechanisms on two different routes. Do not try to unify them.

**A. Interactive web UI (both users, in a browser)**
- Authentik **forward-auth** (via its proxy provider / outpost) in front of the Traefik router for this app's UI routes.
- Authentik handles the entire login/session flow. This app's backend does zero login UI/logic.
- After a successful forward-auth check, Authentik injects headers into the request (e.g. `X-authentik-username`, `X-authentik-email`) — FastAPI reads that header to know which user is asking.
- **Critical:** the FastAPI container must not be reachable except through Traefik with that middleware applied. If it's directly reachable, anyone can forge that header and impersonate either user. Confirm this at the Docker network level (don't publish the app's port directly; only Traefik talks to it).

**B. Automated ingest (Health Auto Export / iPhone Shortcut, no browser, can't do OIDC)**
- A separate route, e.g. `POST /api/ingest`, on the **same domain but explicitly excluded from the Authentik middleware** in the Traefik router config.
- Auth here is a long-lived **per-user bearer token**, generated once, stored **hashed** (not plaintext) in the `users` table, checked manually in the FastAPI handler.
- The token in the request determines whose data this is — there is no ambient "logged in" session for this path.
- Generate these tokens via a small admin script or a protected settings page (behind the Authentik-guarded UI) — don't hardcode them.

### 2.3 Data ingestion path (per user, from their own Apple Health)

Both intended methods push to route B above:
- **Health Auto Export** (App Store app, one-time purchase) — has built-in REST API automation with a configurable schedule; each user configures it on their own phone, pointed at the same `/api/ingest` URL but with *their own* bearer token in the header.
- **iPhone Shortcut** as a fallback/alternative — a Personal Automation that runs a "Find Health Samples" step (weight, dietary energy) then does an HTTP POST. Less reliable than the dedicated app (iOS automations can silently skip), so Health Auto Export is the preferred path; keep the Shortcut option documented as a backup, not the primary design target.

Either way: **both users read from their own Apple Health, independently.** There is no shared health data source. The ingest endpoint's only job is: validate token → resolve `user_id` → upsert a `(date, weight, calories)` row scoped to that user. Design the endpoint to be idempotent on `(user_id, date)` (re-sending the same day should update, not duplicate).

### 2.4 Data model (starting point, not final schema)

```
users
  id, email, display_name, ingest_token_hash, created_at

goals            -- one active row per user; historical rows kept for reference
  id, user_id, start_date, start_weight_kg, target_weight_kg,
  target_date, target_bodyfat_pct (nullable), notes,
  kcal_per_kg (default 7700), tdee_rolling_weeks (default 6)

checkpoints       -- decided once at goal creation, editable afterward — not auto-generated per week
  id, user_id, goal_id, week_number, is_major (bool),
  target_weight_kg (nullable), target_bodyfat_pct (nullable),
  visual_goal_text, photo_angles_required (list, defaults to front/side/back;
  major checkpoints can require more)

progress_entries -- the "every N weeks" log with photos
  id, user_id, date, week_number, weight_kg, bodyfat_pct (nullable),
  waist_cm (nullable), chest_cm (nullable), notes

photos
  id, progress_entry_id, angle (front/side/back), file_path

daily_logs       -- from ingest (Health Auto Export/Shortcut) or manual entry
  id, user_id, date UNIQUE(user_id, date), weight_kg, calories
```

Every user-facing query filters by the authenticated `user_id` — resolved from the Authentik header on UI routes, from the bearer token on the ingest route. No endpoint should accept a `user_id` as a client-supplied parameter for anything other than an admin/debug path.

### 2.5 Per-user goals — replacing the hardcoded plan

The prototype's checkpoints (week 14 / 28 / 42, specific kg targets) belonged to one person's specific plan. In the target app, **each user defines their own goal** (start stats, target weight, target date, optional target bodyfat, free-text aesthetic goal like "lose love handles" / whatever the second user's goal is). Checkpoints, the "on track" framing, and the encouraging metrics in §4 must all be computed relative to *that user's own goal row*, never a shared constant.

**Checkpoint defaults (interval only — content is per-user, see below):** a photo entry every 4 weeks (`photo_interval_weeks`, default 4), and a "major checkpoint" every 14 weeks (`major_checkpoint_interval_weeks`, default 14) that includes additional photos beyond the standard front/side/back set. These two interval defaults apply to both users. Store both as fields on the `goals` row so a user can change their own cadence without a code change.

**Everything else about a checkpoint is decided once, at the start of the program, per user — not defaulted across users.** For each major checkpoint: target weight, optional target bodyfat %, and a free-text visual/aesthetic goal (what "success" looks like at that point — e.g. "love handles mostly gone, visible shoulder definition"). These are entered when the goal is created and remain editable afterward if the plan changes, but they are not auto-generated or shared between users. **Do not reuse one user's checkpoint content (weight numbers, bodyfat ranges, or aesthetic framing) as a template for the other** — user 1 is male with a love-handles/definition goal; user 2 is female with different metrics and different goals entirely, and her checkpoint content needs to come from her, not from adapting his.

**Seed data — user 1 (ready now):**
- Start: 183cm, 94kg, ~25% bodyfat (unverified, low-confidence — see §5), start date 2026-09-14. Aesthetic concern: love handles, visible mainly from behind.
- Checkpoint 1 (week 14, ~2026-12-21): target 88-89kg, bodyfat ~21-22%. Visual goal: love handles noticeably reduced, clothing fits looser, no visible ab definition yet.
- Checkpoint 2 (week 28, ~2027-03-29): target 83-84kg, bodyfat ~18-19%. Visual goal: love handles nearly gone, shoulder/arm definition visible, abs not yet defined.
- Checkpoint 3 / major goal (week 42, ~2027-07-05): target 80-81kg, bodyfat ~16-17%. Visual goal: love handles mostly gone, visible muscle definition (stretch/outperform target: love handles fully gone, sharper definition, ~15% bodyfat).

**User 2: values not yet available.** She's female, with different metrics and different goals — do not seed her `goals`/`checkpoints` rows from user 1's numbers even as placeholders. Her actual start stats, target weight/bodyfat, and per-checkpoint visual goals need to be collected from her directly before her goal record can be created. Leave her onboarding flow pointing at an empty goal-setup form, not a copy of user 1's.

---

## 3. What genuinely improves once this is a real backend (not just "more work")

Worth stating explicitly so the rebuild doesn't undersell itself vs. the prototype:
- Real cross-device access (log from any device, not one browser's local storage).
- Automated daily ingestion — the paste-import UI can stay as a manual fallback, but it stops being the primary path.
- Two independent, isolated users on one deployment.
- Photos and history survive browser data clearing, device loss, etc.
- A real audit trail (created/updated timestamps) instead of client-side JSON blobs.

---

## 4. New: encouraging metrics

The user asked for these explicitly. Add them without turning the app into a source of pressure — frame around consistency and trend, not just raw scale movement, and keep body-fat% (already flagged as low-confidence in the prototype) out of anything that's supposed to feel like a "win."

Suggested set:
- **Logging streak** — consecutive days with a daily log present. This rewards consistency (the thing actually under the user's control) rather than the number on the scale.
- **Trend direction in plain language** — "down 0.4kg this week, on pace" / "holding steady" — derived from the rolling weight trend, not a single day-to-day delta (day-to-day weight is noise; don't build a metric on it).
- **Progress toward goal** — % of the way from `start_weight_kg` to `target_weight_kg`, based on the trend line, not the latest single weigh-in.
- **New personal low/high** (whichever direction is "good" for that user's goal) on the rolling trend, not the raw daily number — a badge when the trend crosses a new best point.
- **Pace vs. plan** — comparing the actual `daily_logs` trend against the goal line computed at plan creation (see §2.5/§7a-3), framed positively even when behind ("trend's still pointed the right way") rather than as a red "off track" flag. This is the same goal-line chart that renders on the progress tab, restated here as the language for the encouraging-metrics summary.
- **Non-scale wins surfaced from notes** — pull the free-text notes field into a lightweight timeline view, so "jeans fit looser" from six weeks ago resurfaces instead of being buried.
- **Consistency score** — days logged ÷ days elapsed since goal start, as a supporting number, not the headline.

Deliberate omission: don't build anything that rewards *daily* weight loss specifically, or that would encourage checking the scale multiple times a day, or that frames a single bad day as a failure. The streak metric above should be about *logging*, not about the scale moving in the right direction every single day.

---

## 5. Carry over from the prototype as-is (validated logic, don't redo the thinking)

- **TDEE formula and confidence thresholds** — see §1, Tab 2. This was deliberately modeled on the user's own historical method (daily weigh-in + calorie log → trend → real TDEE), confirmed correct with them. Keep the formula, the 4-day/5-day confidence thresholds, and the "rolling average, not raw weekly number" framing. **Additionally required in the target app:** show an explicit low-confidence disclaimer on the TDEE view whenever a user's `daily_logs` history is under 6 weeks old (the default rolling window) — the rolling average isn't meaningful yet at that point, and the UI shouldn't present it as if it were.
- **Bodyfat% is always secondary/low-confidence** — this was an explicit, repeated point from the user (home bodyfat measurement is unreliable; only useful as a rough trend, never as an absolute number). Keep that framing in the UI copy wherever bodyfat is shown — don't present it with the same confidence as weight.
- **Photo compression approach** (client-side resize + JPEG quality reduction before upload) — still relevant server-side or client-side in the real build to keep the SQLite/volume size sane; consider doing it server-side instead now that there's a real backend, so the client doesn't need to carry that logic.
- **Compare-view UX** (pick two dated entries sharing a photo angle → slider compare + delta readout) — this UX was well-received; keep the interaction pattern.

---

## 6. iOS-friendly design requirements

This will be used as a "add to home screen" web app on iPhone, so it should behave like one, not like a desktop site shrunk down.

**PWA basics**
- `manifest.json` with name, icons (at least 192px and 512px), `"display": "standalone"`, theme color.
- `<meta name="apple-mobile-web-app-capable" content="yes">`, `apple-touch-icon` link tags (180×180), `apple-mobile-web-app-status-bar-style`.
- `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">` and use `env(safe-area-inset-*)` in CSS so content isn't clipped behind the notch/home indicator.

**Layout & interaction**
- Bottom tab bar for primary navigation (Progress / TDEE / Goals, roughly), not top tabs — thumb reach matters more than it did in the prototype's simple two-tab-at-top layout.
- Minimum 44×44pt tap targets throughout (photo slots, buttons, table row actions).
- No hover-dependent affordances — everything the prototype did with `:hover` needs a touch-visible equivalent (active/pressed states instead).
- System font stack (`-apple-system, BlinkMacSystemFont, ...`) rather than the prototype's imported Google Fonts, for native feel and to avoid a font-loading flash on a home-screen launch.
- Respect `prefers-color-scheme` for light/dark rather than the prototype's fixed dark theme — decide with the user whether both users want dark-only or system-following; don't assume.
- Keep transitions between views simple (fade/slide), avoid anything that reads as "web page navigating" rather than "app switching screens."

---

## 7. Open questions for the next session (don't guess — ask or decide explicitly and document the decision)

1. Exact Authentik header names/claims this deployment's outpost actually injects (varies by outpost config) — verify against the user's live Authentik instance rather than assuming defaults.
2. Domain/subdomain and path structure for this service within the existing Traefik setup (e.g. `tracker.example.com` vs. a subpath).
3. Token generation/rotation UX for the ingest bearer tokens — a settings page behind the Authentik-guarded UI, or a CLI/admin script run on the host? Either is fine; pick one and document it.
4. Whether the two users want light/dark to follow system or stay fixed (§6).
5. Whether bodyfat tracking should be exposed at all in the UI given how explicitly the user distrusts it, or kept as an optional/collapsed field.
6. Backup strategy for the SQLite file + photo volume (this is health/personal data with no cloud copy by default — worth deciding early, not as an afterthought).

---

## 7a. Gaps in this handover — resolve these, don't guess past them

This document is deliberately thorough on architecture, but the following are genuinely unresolved — not implementation detail, but decisions/investigation a build session needs to do explicitly before or during the relevant step, rather than assuming an answer:

1. **Ingest payload schema is unknown, not just undocumented — resolve via live debugging, not upfront guessing.** §2.3/§2.4 describe the ingest endpoint as if it receives a clean `{date, weight, calories}` body. It will not — Health Auto Export sends a nested payload, roughly `{"data": {"metrics": [{"name": "weight_body_mass", "units": "...", "data": [{"date": "...", "qty": ...}]}, {"name": "dietary_energy", ...}]}}`, and the exact metric names/units depend on the account's region and unit settings. **Decision: don't pre-build a throwaway inspection endpoint — by the time this route is built, the service will be live behind Traefik, so debug against the real thing.** Stand up `/api/ingest` logging the raw request body first, trigger one manual export from each user's actual Health Auto Export app, read the logs, then write the parser against what actually arrived. Treat the first real payload as the spec.

2. ~~Checkpoint generation algorithm is undefined.~~ **Resolved:** interval defaults (4 weeks for photos, 14 weeks for major checkpoints) apply to both users; the actual content of each checkpoint (target weight, target bodyfat, visual goal) is decided per user at goal creation and is never copied between users — see §2.5 for the full spec and user 1's ready-to-use seed data.

   **Also resolved as part of this: daily TDEE data now flows in automatically.** Yazio (calories) and the scale (weight) both sync to Apple Health, and Health Auto Export pushes that to `/api/ingest` daily — so `daily_logs` fills in continuously without manual paste-import once ingestion is live. The manual paste-import UI from the prototype (§1, Tab 2) stays only as a fallback/backfill tool, not the primary path.

   **New requirement: TDEE confidence disclaimer for the first 6 weeks.** The rolling TDEE average (§1/§5) needs a full rolling window of good weeks to mean anything — with the default 6-week rolling window, show an explicit disclaimer ("not enough data yet for a confident estimate") on the TDEE view for any user whose `daily_logs` history is under 6 weeks old, rather than showing a rolling average computed from partial/early data as if it were reliable.

3. ~~No defined relationship between `daily_logs` and the progress-tab trend view.~~ **Resolved:** the progress-tab weight trend follows `daily_logs` (the dense, automated series), not just the sparse `progress_entries` checkpoints — a 3-point chart would waste the automation. **Additionally, plot a goal line alongside it**: at the moment a goal is created (§2.4 `goals` row), compute the planned trajectory as compounding weekly percentage loss/gain (`weight(week_n) = start_weight_kg × (1 − weekly_rate)^n`, the same shape used to plan this user's own targets — around 0.45-0.5%/week, tapering slightly over longer horizons to account for plateaus, rather than a naive straight line), and store the resulting per-week target series (or the rate + formula, computed on read) as the fixed reference line. Show actual trend vs. that goal line on the same chart, so the user can see at a glance whether they're ahead, on pace, or behind — this is also the data source for the "pace vs. plan" encouraging metric in §4. **Note:** the weekly rate and any tapering are per-goal inputs (set when the goal is created), not a hardcoded constant — the second user's goal may reasonably use a different rate.

4. ~~No prototype data to migrate — confirm this assumption before discarding it.~~ **Resolved: not applicable.** Confirmed there is no real logged data in the HTML prototype to migrate. Build the target fresh with no migration step.

---

1. Data model + FastAPI CRUD for `users`, `goals`, `daily_logs` — no UI yet, verify with `/docs`.
2. Ingest endpoint (`/api/ingest`) with bearer-token auth, idempotent upsert — test with a manual `curl` before touching Health Auto Export.
3. TDEE aggregation logic ported from the prototype (§1/§5), unit-tested against the same formula.
4. Web UI behind Authentik forward-auth, iOS-styled (§6), starting with the daily/TDEE view since it's the most-used one once ingestion is automated.
5. Progress entries + photo upload/storage + compare view, ported from the prototype's UX.
6. Encouraging metrics (§4) layered on top once the base data is flowing reliably for both users.
7. Second user's goal setup, to prove the multi-tenant scoping actually holds before calling this done.
