/* How much the TDEE figure is worth yet, and how to say so.
 *
 * The number appears from the first usable pair rather than being withheld for
 * six weeks, so it has to carry its own health warning. Early on it is mostly
 * a bodyweight heuristic and the margin is enormous; within a couple of months
 * it is a measurement. This maps that journey onto a colour and a sentence.
 *
 * The red here is the one place this app uses it, and it describes DATA, never
 * a body. BUILD_SPEC §8.1 rules out red for a weight, a rate or a pace, and
 * that still holds -- "this estimate is not worth acting on" is a statement
 * about the estimator. */

/** Red to amber at 0.35, amber to green at 1, in the theme's own verdict colours. */
export function trustColor(trust: number): string {
  const t = Math.max(0, Math.min(1, trust));
  if (t <= 0.35) {
    return `color-mix(in oklab, var(--caution) ${Math.round((t / 0.35) * 100)}%, var(--danger))`;
  }
  return `color-mix(in oklab, var(--positive) ${Math.round(((t - 0.35) / 0.65) * 100)}%, var(--caution))`;
}

/** The words. Colour alone says nothing to a reader who cannot separate red
 *  from green, and this is the part that admits what the number actually is. */
export function trustHint(trust: number, weighIns: number): string {
  if (weighIns < 2) {
    return "Estimated from your bodyweight alone. Two weigh-ins start the real calculation.";
  }
  if (trust < 0.25) {
    return "This is still mostly an estimate from your bodyweight. Keep weighing in and it becomes yours.";
  }
  if (trust < 0.6) {
    return "There is enough data to see the shape of it, not enough to set your intake by.";
  }
  if (trust < 0.85) {
    return "Worth using as a guide, alongside what your weight is actually doing.";
  }
  return "Change intake slowly and give any change four weeks before judging it.";
}

export function trustLabel(trust: number): string {
  if (trust < 0.25) return "Not trustworthy yet";
  if (trust < 0.6) return "Getting there";
  if (trust < 0.85) return "Reasonably reliable";
  return "Reliable";
}
