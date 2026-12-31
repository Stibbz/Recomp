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

/** Grey for no change, green through the durable 0.3-0.5% band, amber above it.
 *  Mixed from the theme's own verdict colours, so it can be read as text in both.
 *
 *  No red at the top end, per §8.1: an ambitious plan is not an error, and this
 *  app renders nothing about a person's body in the colour of one. */
export function rateColor(rate: number | null): string {
  if (rate === null) return "var(--text-2)";
  const pct = Math.abs(rate) * 100;
  if (pct <= 0.5) {
    const green = Math.round(Math.min(1, pct / 0.3) * 100);
    return `color-mix(in oklab, var(--positive) ${green}%, var(--text-2))`;
  }
  const amber = Math.round(Math.min(1, (pct - 0.5) / 0.5) * 100);
  return `color-mix(in oklab, var(--caution) ${amber}%, var(--positive))`;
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
  return `${rate > 0 ? "+" : ""}${(rate * 100).toFixed(2)}% a week`;
}
