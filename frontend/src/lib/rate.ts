/* Weekly rate as a share of bodyweight, and how to render one.
 *
 * The premise, from the user: slow change is durable change. A plan drawn at
 * 0.3–0.4%/week is worth more than one drawn at 1%, so the form has to make
 * that visible while the numbers are being typed rather than after the fact.
 * The colour is a nudge, never a verdict — every rate here is a legitimate
 * thing to want, and the copy stays neutral even at the top of the scale. */

/** What the form pre-fills with. Deliberately inside the durable band rather
 *  than at its edge. */
export const SUGGESTED_RATE = 0.004;

/** Fractional weekly rate from `from` to `to` across `weeks`, geometric — the
 *  same shape as the goal line itself (§3.5), so a rate shown here is the rate
 *  the chart will draw. */
export function weeklyRate(
  from: number,
  to: number,
  weeks: number,
): number | null {
  if (weeks <= 0 || from <= 0 || to <= 0) return null;
  return (to / from) ** (1 / weeks) - 1;
}

/** Weight after `weeks` at a constant rate, in the direction of travel. */
export function project(
  from: number,
  weeks: number,
  rate = SUGGESTED_RATE,
  losing = true,
): number {
  return from * (1 + (losing ? -rate : rate)) ** weeks;
}

/* Stops in |percent per week| -> RGB. The values duplicate --positive and
 * --caution from tokens.css because interpolation needs numbers, not CSS
 * variables; if those tokens move, move these with them.
 *
 * There is no red at the top end, per §8.1 — an ambitious plan is not an error,
 * and this app renders nothing about a person's body in the colour of one. It
 * deepens to amber and stops. */
const STOPS: [number, [number, number, number]][] = [
  [0.0, [142, 142, 147]], // grey: no change
  [0.15, [108, 178, 130]],
  [0.3, [52, 199, 89]], // --positive, and the plateau starts here
  [0.5, [52, 199, 89]], // ...and ends here: 0.3-0.5 is the target band
  [0.75, [214, 178, 58]],
  [1.0, [255, 159, 10]], // --caution
  [1.4, [232, 115, 10]], // beyond ambitious, still not an error
];

export function rateColor(rate: number | null): string {
  if (rate === null) return "var(--text-2)";
  const pct = Math.abs(rate) * 100;

  const last = STOPS[STOPS.length - 1];
  if (pct >= last[0]) return `rgb(${last[1].join(",")})`;

  for (let i = 1; i < STOPS.length; i += 1) {
    const [hi, hiRgb] = STOPS[i];
    if (pct > hi) continue;
    const [lo, loRgb] = STOPS[i - 1];
    const t = hi === lo ? 0 : (pct - lo) / (hi - lo);
    const mix = loRgb.map((v, n) => Math.round(v + (hiRgb[n] - v) * t));
    return `rgb(${mix.join(",")})`;
  }
  return "var(--text-2)";
}

/** The words that carry the meaning. Colour alone would fail anyone who cannot
 *  distinguish these hues, and this is the part a screen reader gets. */
export function rateLabel(rate: number | null): string {
  if (rate === null) return "";
  const pct = Math.abs(rate) * 100;
  if (pct < 0.05) return "no real change";
  if (pct < 0.15) return "very gradual";
  if (pct < 0.3) return "gentle";
  if (pct <= 0.5) return "the durable range";
  if (pct <= 0.8) return "brisk";
  if (pct <= 1.0) return "fast";
  return "faster than tends to stick";
}

export function formatRate(rate: number | null): string {
  if (rate === null) return "—";
  return `${rate > 0 ? "+" : ""}${(rate * 100).toFixed(2)}%/wk`;
}
