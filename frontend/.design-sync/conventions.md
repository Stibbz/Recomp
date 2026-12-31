# Building with health-frontend

A body-recomposition tracker's UI kit: quiet neutral surfaces, one petrol accent,
system font, light and dark. The reasoning and the exceptions are in `DESIGN.md`.

## Setup

Import and render: no theme wrapper. `ToastProvider` is needed only for messages
with Undo; without it they are simply not shown. `Actions` moves to the bottom of
the window inside the app and stays where it is written everywhere else.

Wrap a screen in `<div className="app">`, with the page in `<main>` and
`<div className="page">` (or `page page-form` for a form) inside that.

**Dark is the fallback**: `tokens.css` declares it on bare `:root` and overrides it
for light under `prefers-color-scheme` and `data-theme="light"`. Never hard-code a
hex. Text on `--accent` is `--accent-ink`, never white.

## Styling idiom: CSS custom properties and a fixed class vocabulary

Use these tokens and classes for layout glue; there is no utility framework.

**Tokens**: surfaces `--bg`, `--surface`, `--surface-2`, `--surface-hover`,
`--separator`, `--outline`; text `--text`, `--text-2`; accent `--accent`,
`--accent-ink`, `--accent-tint`; data `--metric-weight`, `--plan`, `--grid`,
`--fill-ahead`, `--fill-behind`; verdicts `--positive`, `--caution`, `--danger`;
space `--s-half` `--s-1` `--s-2` `--s-3` `--s-4` (4, 8, 16, 24, 48); size
`--control`, `--table-row`, `--r-control`, `--r-popup`; widths `--w-form`,
`--w-read`, `--w-wide`; time `--t-press`, `--t-state`, `--t-enter`, `--ease`.

**Colour**: the accent marks what responds and never a data series. Verdict colours
are text, a thin edge or a mark, never a button.

**Classes worth knowing**: `.page`, `.columns` (two panes when there is room),
`.section`, `.section-title`, `.card-title`, `.row`, `.row-sub`, `.row-tappable`,
`.headline`, `.value`, `.unit`, `.num` (put it on any figure that changes), `.pad`,
`.note`, `.chip`, `.chip-row`, `.field-pair`, `.table`, `.mark`, `.chart-legend`.

## Responsive: the kit handles it

Do not add your own max-width wrapper, media queries or navigation. From 900px the
bottom tabs become a left rail, and `.columns` splits when its own space allows. A
mouse gets 32px controls and 13px text, a finger 44px and 16px.

## The one hard rule: red is almost never allowed

`--danger` may be used for exactly two things: **the quality of data**,
and **a field that needs fixing**. Never for a weight, a rate, a pace, or a
checkpoint. A person's progress is never rendered in the colour of an error —
the rate gradient stops at amber (`--caution`) on purpose. This is the system's
defining constraint; breaking it makes a design wrong for this product no matter
how good it looks.

## Idiomatic composition

```jsx
<div className="app">
  <main>
    <div className="page">
      <NavBar title="Progress" onSettings={openSettings} />
      <Section title="Against the plan">
        <Row label="Pace" sub="ahead of plan" value="-0.3 kg" />
        <Meter label="Progress toward target" have={38} need={100} />
      </Section>
      <Actions><Button onClick={add}>Add check-in</Button></Actions>
    </div>
  </main>
</div>
```

`.section-title` names a category above its rows; `.card-title` is a name a person
chose, at the head of the rows that belong to it.

## Notes on specific parts

- **Charts render nothing below two usable points.** Pair them with an `Empty`.
  They measure their container and draw at its real pixel width, so never set a
  width on the chart itself.
- **`NumberField` holds text, not a number**, so that a comma survives. Read it with
  `parseNum`.
- **`Confirm` is for what cannot be undone.** Everything else gets an Undo.
- **`Compare`, `EntryForm` and `GoalForm` are whole screens**, each with its own
  `NavBar`. Route to them; don't embed them.
