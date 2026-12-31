# design-sync notes — health-frontend

Repo-specific gotchas for future syncs. Read this before re-running.

## Shape: this is an app, not a library

`health-frontend` is a private Vite SPA. There is **no library build** — `npm run
build` emits a hashed app bundle in `dist/` with no named exports, and
`package.json` has no `main`/`module`/`exports`. Consequences:

- The converter is pointed at a **curated barrel**, `.design-sync/ds-entry.ts`,
  via `--entry`. That file is the export surface: 14 components, deliberately
  excluding the five `*Screen` compositions and the `fmt` / `windowPoints`
  utilities. **Add a new shared component to the barrel or it will not sync.**
- `--entry` is also load-bearing for a second reason: without it the converter
  resolves `PKG_DIR` to `node_modules/health-frontend`, which does not exist
  (npm won't self-install), and the build dies with an ENOENT on that path.
- Prop contracts come from ts-morph reading the inline TS annotations rather
  than shipped `.d.ts` files. All 14 parsed cleanly, but this is weaker than a
  real library build would give.

## Tokens reach designs through the JS module graph, not `tokensGlob`

`src/styles/tokens.css` and `src/styles/app.css` are siblings — neither
`@import`s the other; `main.tsx` imports both. That breaks the obvious config:

- `cfg.tokensGlob` **only works relative to a `cfg.tokensPkg` inside
  `node_modules`** (`copyTokens` returns early when `tokensPkg` is unset). Set
  on its own it silently copies nothing and `tokens/` comes out empty — with no
  warning. Every component then renders with undefined `--bg` / `--accent`.
- A local `tokens-pkg` shim with a **symlink** to the real `tokens.css` also
  fails: the collector uses `readdirSync(withFileTypes)`, whose `isFile()` is
  `lstat`-based and false for symlinks.

The working arrangement: `.design-sync/ds-entry.ts` does
`import "../src/styles/tokens.css";`, so esbuild emits the tokens into
`_ds_bundle.css` **first**; `cfg.cssEntry` (`app.css`) is then *appended* after
them by the converter. Cascade order is correct and nothing is copied, so the
tokens always track source. Verify after any build: validate should report
tokens `defined >= referenced` (currently 19 defined / 16 referenced).

## No providers

There is no React context anywhere in `src/` — pure prop drilling. `cfg.provider`
is intentionally unset. If a preview ever renders blank, context is not the cause.

## `.gitignore` is ignore-by-default

`health/.gitignore` starts with `*` and carves exceptions back in. Two effects:

- `.ds-sync/` and `ds-bundle/` need **no** ignore rules — they are already
  excluded. Do not "helpfully" add them.
- The durable `.design-sync/` set is invisible to git until negations are added
  (see the `frontend/.design-sync/` block in that file).

## Environment

- Claude's sandbox blocks `cdn.playwright.dev`, so `npx playwright install`
  fails inside it with a network-allowlist 403. The browser must be installed
  by the user from their own terminal, or via `pacman -S chromium`. Both
  `package-validate.mjs` and `package-capture.mjs` honour `DS_CHROMIUM_PATH`.
- **The full chromium binary cannot launch in Claude's sandbox** — it opens a
  unix socket for its process singleton and dies on
  `process_singleton_posix.cc: socket() failed: Operation not permitted`
  (SIGABRT, before any page loads). The **headless shell** has no singleton and
  works. Always export:
  ```
  DS_CHROMIUM_PATH=~/.cache/ms-playwright/chromium_headless_shell-<rev>/chrome-headless-shell-linux64/chrome-headless-shell
  ```
  Without it, playwright picks `chromium-<rev>/chrome-linux64/chrome` and every
  render gate fails with a stack trace that looks like a browser-install problem
  but is not. `.ds-sync/node_modules` carries playwright 1.63.0, which pins
  chromium revision 1243 — matching the cache; check `browsers.json` if that
  ever drifts.
- **Shell interpreters are blocked by the managed policy** (`node -e`,
  `python3 -`, `bash -c` reading from stdin). Inspect `.render-check.json` and
  other build JSON with the Read tool or `grep`, not a `node -e` one-liner —
  the call is denied outright, which reads like a tooling failure if you are
  not expecting it.
- `npm` 12 blocks esbuild's postinstall, which is harmless: the
  `@esbuild/linux-x64` package ships the binary and it runs fine.
- Node 26 / npm 12 at time of writing.

## Preview decisions

- Data in previews is **fixed, never generated** — no `Math.random`, no
  `new Date()` in the data itself. A preview that renders differently per build
  churns its own grade on every re-sync.
- `TrendChart`, `Sparkline` and `TdeeChart` all return `null` below two usable
  points. A thin preview there is a blank card, not an error.
- `Compare`'s photo wipe reads `/api/photos/<id>`, which no preview can serve.
  The `NoPhotos` cell is the truthful render; `TwoAngles` shows the real chrome
  (angle chips, wipe slider, Then/Now pickers) with the images falling back to
  their alt text.
- `Compare` / `EntryForm` / `GoalForm` are full screens with their own `NavBar`,
  not parts — they are wide and tall by nature. Only `GoalForm` actually tripped
  `[GRID_OVERFLOW]`; it carries `cfg.overrides.GoalForm.cardMode = "column"`.
- **The preview harness paints the page white** (`body{background:#fff}` in the
  generated HTML), which overrides the DS's own `body{background:var(--bg)}`.
  `Card` is `--surface` (white), so it rendered white-on-white and its radius
  and grouping were invisible. `Card.tsx` and `Section.tsx` therefore wrap their
  cells in a small `<Page>` div that restores `var(--bg)`. Only those two need
  it — everywhere else the card is a container, not the subject.
- **Two cells were deliberately cut during grading**, both because the component
  cannot show the thing honestly in a static preview:
  - `Compare.TwoAngles` — both `<img>`s hit `/api/photos/<id>`; unloadable, they
    overlap their alt text into an unreadable smear that reads as a broken card.
  - `TdeeChart.WithGaps` — `TdeeChart` filters nulls and draws a continuous line
    rather than breaking the path, so a gapped series is indistinguishable from
    a complete one. (`Sparkline` *does* break its path, so its `WithGaps` stays.)

## Known render warns

None. The final validate exits 0 with zero warnings. **Any warn on a future
re-sync is new** — investigate it rather than assuming it was always there.

## The theme is dark-first, and the harness only ever renders light

`tokens.css` declares the **dark** palette on bare `:root`; light is the
override, under both `@media (prefers-color-scheme: light)` and
`:root[data-theme="light"]`. Consequences a future sync must know:

- **`package-validate.mjs` and `package-capture.mjs` render with headless
  chromium's default, which is LIGHT.** Every screenshot, contact sheet and
  grade therefore describes the *secondary* palette. The primary one is never
  exercised by the normal gates.
- `.ds-sync/dark-check.mjs` exists for this: it opens chosen cards with
  playwright's `colorScheme: 'dark'` and screenshots them. It lives in the
  staged (gitignored, regenerated) directory, so **re-create it after any
  `cp -r` restage** — or move it into `.design-sync/` and add the
  `node_modules` symlink if it earns permanence. Run it after any token change:
  `node .ds-sync/dark-check.mjs "general/Card,general/GoalForm" `
- The bug this caught in review, before it shipped: `.btn` and
  `.chip[aria-pressed]` hardcoded `color: #fff` on what became a near-white
  `--interactive` background — invisible in dark. **Never pair `--interactive`
  with a literal colour; use `--interactive-ink`,** which inverts with the theme.

## Two deliberate deviations from the design's token proposal

The `templates/nutrition-dashboard/tokens-proposal.md` in the Claude Design
project is the source for this palette. Two things were **not** applied:

- **No macro tokens yet.** `--macro-protein/fat/carb` have no consumer until
  food logging exists, and adding `--macro-carb` (reddish) would have meant
  amending the documented red rule for a feature that does not exist. The habit
  grid's green is `--habit-weight` instead of borrowing `--macro-protein`. Add
  the macro trio *with* the feature, and amend the rule then.
- **`TdeeChart` keeps its trust gradient.** The proposal lists the TDEE chart
  under `--metric-dietary`, but that would destroy the deliberate red→green
  colouring by `trustColor()`, which is the whole argument for showing a number
  from the first pair. `--metric-dietary` is reserved for dietary-energy series.

Also dropped from the proposal's font stack: an explicit `"SF Pro Text"`. It
made validate emit `[FONT_MISSING]` (a named family with no shipped
`@font-face`), and it is redundant — `-apple-system` and `BlinkMacSystemFont`
already resolve to SF on Apple platforms.

## Legibility to keep an eye on

`--text-2` is `rgba(246,243,241,.5)` in dark, down from the app's previous
`0.6`. It clears WCAG AA (~4.96:1 on `--bg`), but `.section-title` is 13px
uppercase with letter-spacing, and at that weight it reads as very faint —
`.note` and `.rate-label` too. If it ever looks too dim in use, the one-line
fix is raising the dark `--text-2` to `0.6`; nothing else depends on the value.

## Corrections worth keeping

- `ConfidenceDot level="low"` is **`--separator` (grey), not red.** An early
  draft of the preview comment claimed it was one of the sanctioned uses of red;
  it is not. A weekly bucket's confidence is descriptive and gates nothing, so
  it never earns an error colour. The two real uses of `--danger` are the TDEE
  *trust bar* and destructive actions.
- `EntryForm showBodyfat={false}` omits the **collapsed `<details>` disclosure**,
  not a plain field. With it on, body fat ships collapsed by design (§12.3).

## The responsive layer (added Sep 2026)

`app.css` gained a desktop layer: `.section`/`.nav-inner`/`.banner` centre on
`--content-max`, `.tabs` becomes a left rail at `min-width: 900px`, and
`(hover: hover) and (pointer: fine)` tightens targets and adds hover states.
Two consequences for a sync:

- **The rail offset is `.app:not(:has(> .tabs))`.** `Compare`/`EntryForm`/
  `GoalForm` render no tab bar, so `:has` is what stops them getting a 232px
  empty gutter. If a future converter change wraps cards in an extra div
  between `.app` and `.tabs`, the desktop offset silently breaks.
- **Charts measure their own container** (`lib/chartsize.ts` +
  `.chart-box`) and draw at its real pixel width instead of scaling a fixed
  320-unit viewBox. So chart height now depends on cell width. In
  `_screenshots/review/<Name>.png` the per-cell rows have a **fixed** height,
  so the shorter charts leave large blank areas below them — that is the review
  sheet's layout, not a broken card. Grade from `_screenshots/<group>__<Name>.png`
  (the real grid card) when the review sheet looks suspiciously empty.

## Re-sync risks

- **Changing a component's *implementation* does not invalidate its grade.**
  `sourceKeys` track the authored preview `.tsx` and preview-affecting config,
  so a rewrite of `TrendChart.tsx` lands as `bundle`/`styling` churn: the driver
  reports every component `unchanged`, `pendingGrade: []`, and capture
  `skipped: empty_worklist`, while `upload.any` is still true. That is correct
  behaviour, not a bug — but it means **the machinery will not ask you to look
  at a component whose rendering you just rewrote.** After any edit to a
  component's own source, spot-check it deliberately:
  ```
  node .ds-sync/package-capture.mjs --out ./ds-bundle \
    --components A,B --spot-check-components A,B
  ```
  The Sep 2026 responsive run did exactly this for the three charts; all nine
  cells still graded `good`.
- **The barrel drifts.** `.design-sync/ds-entry.ts` is hand-maintained. A
  component added to `src/components/` will not appear in the design system
  until it is added there *and* to `cfg.componentSrcMap`. Diff the barrel
  against `src/components/` on every re-sync.
- **Screen exclusions are by name.** `cfg.componentSrcMap` nulls exactly the
  five current `*Screen` exports. A newly added screen will be picked up
  automatically unless it is nulled too.
- **The token mechanism is subtle.** If someone "tidies" the `tokens.css` import
  out of `ds-entry.ts` because it looks unused, tokens silently vanish from the
  bundle and every design renders unstyled. The import is load-bearing.
- **`EntryForm.New` and `GoalForm.New` embed today's date** (`iso(new Date())`
  when `entry`/`goal` is null), so their screenshots differ from day to day.
  Grades follow *sources*, not screenshots, so this does not churn grades — but
  do not be alarmed by a date-only diff in a spot-check sheet.
- Previews were graded against the current prop shapes in `src/api/types.ts`.
  A change to `TrendPoint`, `TdeePoint`, `Goal` or `ProgressEntry` will not
  break the build (previews declare their own local types) but can make a
  preview misrepresent the real API — regrade after any type change.

## 31 Dec 2026: new palette, not re-synced yet

The tokens, the class names and several props changed with the redesign in
`DESIGN.md`: `--interactive`, the `--metric-*` hues, the habit tokens, `.btn-danger`
and `.nav-action` are gone. Anything above that names them describes the palette
before that date. The previews compile against the new props, but nothing has been
uploaded or regraded: run `/design-sync` once the redesign is merged.
