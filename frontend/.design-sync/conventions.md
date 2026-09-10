# Building with health-frontend

A body-recomposition tracker's UI kit: iOS-native conventions, system font
stack, dark by default. Fourteen components — eight layout/content primitives,
three hand-written SVG charts, three full-screen compounds.

## Setup

**No provider, no theme wrapper.** There is no React context in this system;
every component takes plain props. Import and render.

Two things the stylesheet expects:

- Wrap a screen in `<div className="app">` — a flex column, `min-height: 100%`.
- `NavBar` is `position: sticky; top: 0`, so it must be a direct child of that
  scrolling column, not nested inside a `Section`.

Light and dark both come free, but note the direction: **dark is the fallback**.
`tokens.css` declares the dark palette on bare `:root` and overrides it for
light under both `@media (prefers-color-scheme: light)` and
`:root[data-theme="light"]`. Never hard-code a hex that needs to flip — use a
token and both themes work. In particular, never pair a `--interactive`
background with a literal `#fff`: use `--interactive-ink`, which inverts with
the theme.

## Styling idiom: CSS custom properties + a fixed class vocabulary

Components carry their own classes internally. For **your** layout glue, use
these tokens and classes — do not invent new class names, and do not reach for a
utility framework. There is none here.

**Tokens** (all of `tokens.css`): surfaces `--bg`, `--surface`, `--surface-2`,
`--separator`; text `--text`, `--text-2`; interactive `--interactive`,
`--interactive-ink`; measures `--metric-dietary`, `--metric-dietary-fill`,
`--metric-weight`, `--metric-weight-fill`, `--metric-energy`; habits
`--habit-weight`, `--habit-food`, `--habit-missed`, `--habit-partial-alpha`;
status `--positive`, `--caution`, `--danger`, `--danger-soft`; chart ink
`--grid`, `--fill-ahead`, `--fill-behind`; metrics `--font`, `--r-md`,
`--r-lg`, `--nav-h`, `--tab-h`; layout `--content-max`, `--gutter`,
`--rail-w`; hover `--surface-hover`.

`--surface-hover` is one step past `--surface-2`, for hovering something that
already sits on it. Elements with no background of their own hover to
`--surface-2` instead.

**The colour rule has two halves.** `--metric-*` says *what* is being measured
— dietary energy, weight, energy balance — and never how good it is. Interactive
chrome is deliberately neutral ink (`--interactive`), so no control competes
with a measure for attention. Do not use a metric hue for a button, or
`--interactive` for a data series.

**Classes worth knowing**: `.app`, `.section`, `.section-title`, `.card`,
`.card-title`, `.row`, `.row-label`, `.row-sub`, `.row-value`, `.row-tappable`,
`.headline`,
`.value`, `.unit`, `.caption`, `.num` (tabular figures — put it on any number),
`.pad`, `.btn`, `.btn-quiet`, `.btn-danger`, `.btn-row`, `.nav-action`,
`.chip`, `.chip-row`, `.tabs`, `.tab`, `.link`, `.empty`, `.banner`,
`.chart`, `.chart-legend`, `.swatch`, `.swatch-trend`, `.swatch-goal`.

## Responsive: the kit handles it — do not re-implement it

This is a mobile-first kit that adapts itself. **Do not add your own max-width
wrapper, media queries, or desktop navigation** — you will fight the stylesheet
and end up with two competing layouts.

What happens on its own, given the composition in "Idiomatic composition":

- `Section` centres itself, capping its content at `--content-max` (680px) with
  `--gutter` either side. `NavBar` spans the viewport but aligns its contents to
  that same column.
- At **≥900px** the `.tabs` bottom bar becomes a left rail `--rail-w` wide, and
  `.app` is offset by it. **`.tabs` must be a direct child of `.app`** — the
  offset is on `.app` and is taken back off by `.app:not(:has(> .tabs))` (for
  the screens that render no tab bar), so nesting the tab bar in a wrapper puts
  the content under the rail on desktop while leaving mobile fine.
- On **pointer devices** (`hover: hover` and `pointer: fine`) rows and controls
  tighten from 44px to 38px, body type drops 17px → 16px, `.btn` stops filling
  its column, and everything gains a hover state.

Those are two independent axes on purpose: a tablet gets the rail and keeps
touch-sized targets; a small desktop window keeps the bottom bar and gets hover.
If you need a breakpoint of your own, match these two — `min-width: 900px` for
structure, `(hover: hover) and (pointer: fine)` for density.

## The one hard rule: red is almost never allowed

`--danger` may be used for exactly two things: **the quality of an estimate**,
and **a destructive action**. Never for a weight, a rate, a pace, or a
checkpoint. A person's progress is never rendered in the colour of an error —
the rate gradient stops at amber (`--caution`) on purpose. This is the system's
defining constraint; breaking it makes a design wrong for this product no matter
how good it looks.

## Where the truth lives

- `_ds/<folder>/styles.css` and its `@import` closure — the whole cascade:
  tokens first, then component CSS.
- `components/<group>/<Name>/<Name>.d.ts` — the real prop contract.
- `components/<group>/<Name>/<Name>.prompt.md` — per-component usage.

Read the stylesheet before styling anything. It is 26 KB and it is
authoritative — the responsive rules above all live in its final section.

## Idiomatic composition

```jsx
<div className="app">
  <NavBar title="Progress" action={<button className="nav-action">Add entry</button>} />

  <Section title="Against the plan">
    <Card>
      <div className="headline">
        <div className="value num">85.2<span className="unit">kg trend</span></div>
        <div className="caption">Down 0.4 kg over the last week</div>
      </div>
      <Row label="Pace" sub="0.3 kg ahead of the line" value="+0.3 kg" />
      <div className="pad"><Meter have={38} need={100} /></div>
    </Card>
  </Section>
</div>
```

`Section` provides the horizontal padding and vertical rhythm; `Card` is the
grouped surface; `Row` is the label/value line inside it. That nesting —
`Section > Card > Row` — is the backbone of every screen in this app.

`.section-title` is the small-caps category label *above* a card;
`.card-title` is a name *inside* one, at the head of the rows that belong to
it. Reach for the second when the list has an identity a person chose (a named
plan, a saved filter), the first when it is a category.

## Notes on specific parts

- **Charts render nothing below two usable points.** `Sparkline`, `TrendChart`
  and `TdeeChart` each return `null` rather than an empty axis. Pair them with
  an `Empty` for the sparse case. They also **measure their container** and draw
  at its real pixel width, so a wider card gets a wider, flatter chart at the
  same label and stroke size — never a magnified one. Give them room; don't set
  a width on the chart itself.
- **`Meter` takes an optional `color`.** Without it you get `--metric-weight`
  (its default use is progress toward a weight target); with it, a value's
  position along a scale, as the TDEE trust bar does.
- **`Compare`, `EntryForm` and `GoalForm` are whole screens**, each bringing its
  own `NavBar`. Route to them; don't embed them in a `Card`.
