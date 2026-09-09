# Building with health-frontend

A body-recomposition tracker's UI kit: iOS-native conventions, system font
stack, one teal accent. Fourteen components — eight layout/content primitives,
three hand-written SVG charts, three full-screen compounds.

## Setup

**No provider, no theme wrapper.** There is no React context in this system;
every component takes plain props. Import and render.

Two things the stylesheet expects:

- Wrap a screen in `<div className="app">` — a flex column, `min-height: 100%`.
- `NavBar` is `position: sticky; top: 0`, so it must be a direct child of that
  scrolling column, not nested inside a `Section`.

Light and dark both come free: `tokens.css` sets `color-scheme: light dark` and
redefines its palette under `prefers-color-scheme: dark`. Never hard-code a hex
that needs to flip — use a token and both themes work.

## Styling idiom: CSS custom properties + a fixed class vocabulary

Components carry their own classes internally. For **your** layout glue, use
these tokens and classes — do not invent new class names, and do not reach for a
utility framework. There is none here.

**Tokens** (all of `tokens.css`): surfaces `--bg`, `--surface`, `--surface-2`,
`--separator`; text `--text`, `--text-2`; brand `--accent`, `--accent-soft`;
status `--positive`, `--caution`, `--danger`, `--danger-soft`; chart fills
`--fill-ahead`, `--fill-behind`; metrics `--font`, `--r-md`, `--r-lg`,
`--nav-h`, `--tab-h`.

**Classes worth knowing**: `.app`, `.section`, `.section-title`, `.card`,
`.row`, `.row-label`, `.row-sub`, `.row-value`, `.row-tappable`, `.headline`,
`.value`, `.unit`, `.caption`, `.num` (tabular figures — put it on any number),
`.pad`, `.btn`, `.btn-quiet`, `.btn-danger`, `.btn-row`, `.nav-action`,
`.chip`, `.chip-row`, `.tabs`, `.tab`, `.link`, `.empty`, `.banner`,
`.chart`, `.chart-legend`, `.swatch`, `.swatch-trend`, `.swatch-goal`.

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

Read the stylesheet before styling anything. It is 18 KB and it is authoritative.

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

## Notes on specific parts

- **Charts render nothing below two usable points.** `Sparkline`, `TrendChart`
  and `TdeeChart` each return `null` rather than an empty axis. Pair them with
  an `Empty` for the sparse case.
- **`Meter` takes an optional `color`.** Without it you get the accent; with it,
  a value's position along a scale (the TDEE trust bar).
- **`Compare`, `EntryForm` and `GoalForm` are whole screens**, each bringing its
  own `NavBar`. Route to them; don't embed them in a `Card`.
