# Design

How this app applies the owner's design guide for apps and websites, and where it
departs from it. `BUILD_SPEC.md` says what the app is; this file says how it looks
and behaves. The values are in `frontend/src/styles/tokens.css`, once, by role.

## What to keep in mind

- **One neutral family, one accent.** The accent (petrol) marks what responds: the
  main button, the selection, focus, the current tab. It never colours a data
  series. The weight line is ink and the plan is grey and dashed.
- **Green, amber and red are verdicts**: text, a thin edge or a status mark, never
  a button. Red is narrower still (see `CLAUDE.md`): the quality of the data only.
- **A verdict is never colour alone.** Status marks differ in shape (filled dot,
  diamond, hollow dot), and the words say the same.
- **Hierarchy is a gap, then a bold label, then a step of background.** No boxes
  around groups, no lines between rows, shadows only on what floats.
- **One main button per page**, bottom right in a row that stays put, with Cancel
  directly left of it and quieter actions bottom left.
- **Undo for what can be undone, a question for what cannot.** Deleting a check-in
  or a photo waits five seconds for "Undo". Resetting a goal and revoking a token
  ask first.
- **Nothing typed is lost.** Forms keep a draft for as long as the tab lives; a
  failed save keeps the text and says why.

## Exceptions to the guide

| The guide says | Here | Why |
|---|---|---|
| One main button per screen | TDEE and Data have none | There is nothing to do on TDEE but read it, and on Data every value is its own control. Weigh-ins arrive by themselves, so there is no "Add weight" (decided in `BACKLOG.md`). |
| No large fills in verdict colours | The gap between trend and plan is filled at 16% | It is the chart's whole message (`BUILD_SPEC.md` §8.1). The legend and the line "ahead of plan" say it in words. |
| Verdict colours for text, edges and marks only | The TDEE number's trust bar and line run from red through green | The colour is the verdict on that number, and the words next to it repeat it. |
| Labels above fields | A label sits beside its switch | A switch reads as one line: what it does, and whether it does it. |
| Two sizes of control, 32 and 44 px | Data values on a desktop are 32 px in a table with 24 px rows elsewhere | Each value is a button, not a line of text. |
| Search above every list | Data has filters and no search | The rows are dates in order; there is nothing to search for. |
| Never fill something in unasked | An empty weight in the goal form saves the grey suggestion it shows | That is how the form is meant to work, and it says so at the top. |
| Say who else changed something | Only check-ins notice a second tab or device | Each other form is one field or one goal, and the last save wins there. |

## The basics checklist

Checked in Chromium on the built app with made-up data, in light and dark.

| Item | Result |
|---|---|
| Keyboard only, visible focus | Yes, including the trend chart (arrow keys read each day) |
| Contrast | Yes. axe reports no WCAG A or AA problem on any page |
| Reduced motion | Yes, everything changes at once |
| Empty, one, hundreds | Yes: no data, 98 days and 1,500 days |
| Bad connection | Says what failed, tries again by itself with a countdown, keeps input |
| Back button | Each page has an address; scroll and filters come back |
| Save is lost, two tabs | "Saved" only after the server confirms; a check-in changed elsewhere is not overwritten |
| Double tap | The button stops listening, and the server refuses the second copy |
| Big text, no sideways scroll | Yes, at 320 px wide (the same as 200% on a phone or 400% on a laptop) |
| Long name, script in a name | Shown as typed, wraps |
| Own 404 page, favicon, page titles | Yes |
| Paying twice, thank-you page | Does not apply: nothing is sold. The confirmation after a save is a short message |
| On an iPhone itself | **Not checked.** The installed app, the photo picker and the notch need a look on a real phone |
