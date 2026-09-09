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

const STOPS: [number, [number, number, number]][] = [
  [0.0, [255, 69, 58]], // --danger: don't act on this
  [0.35, [255, 159, 10]], // --caution: getting somewhere
  [0.7, [214, 178, 58]],
  [1.0, [52, 199, 89]], // --positive: this is a measurement now
];

export function trustColor(trust: number): string {
  const t = Math.max(0, Math.min(1, trust));
  const last = STOPS[STOPS.length - 1];
  if (t >= last[0]) return `rgb(${last[1].join(",")})`;

  for (let i = 1; i < STOPS.length; i += 1) {
    const [hi, hiRgb] = STOPS[i];
    if (t > hi) continue;
    const [lo, loRgb] = STOPS[i - 1];
    const k = hi === lo ? 0 : (t - lo) / (hi - lo);
    const mix = loRgb.map((v, n) => Math.round(v + (hiRgb[n] - v) * k));
    return `rgb(${mix.join(",")})`;
  }
  return `rgb(${last[1].join(",")})`;
}

/** The words. Colour alone says nothing to a reader who cannot separate red
 *  from green, and this is the part that admits what the number actually is. */
export function trustHint(trust: number, weighIns: number): string {
  if (weighIns < 2) {
    return "Estimated from your bodyweight alone. Two weigh-ins start the real calculation.";
  }
  if (trust < 0.25) {
    return "Not worth acting on yet — this is still mostly an estimate from your bodyweight. Keep weighing in and it becomes yours.";
  }
  if (trust < 0.6) {
    return "Getting there. Enough data to see the shape of it, not enough to set your intake by.";
  }
  if (trust < 0.85) {
    return "Reasonably reliable. Worth using as a guide, alongside what your weight is actually doing.";
  }
  return "Reliable. Change intake slowly and give any change four weeks before judging it.";
}

export function trustLabel(trust: number): string {
  if (trust < 0.25) return "Not trustworthy yet";
  if (trust < 0.6) return "Getting there";
  if (trust < 0.85) return "Reasonably reliable";
  return "Reliable";
}
