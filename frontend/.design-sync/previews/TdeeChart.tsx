import { Card, TdeeChart } from "health-frontend";

/* The convergence curve: what the estimate said on each earlier day, with its
 * margin as a band around it. The line is coloured by trust at each point, so
 * it reddens at the left and greens toward the present -- that reddening is
 * about the estimator, never about the body (§8.1).
 *
 * Fixed values: a preview that redraws differently each build churns its grade. */

type Point = { date: string; value: number | null; margin: number | null; trust: number };

const START = Date.UTC(2025, 5, 2); // 2025-06-02

/** A settling estimate: a wide, jumpy band early that narrows onto ~2,540 kcal
 *  as the weigh-ins accumulate. */
const HISTORY: Point[] = [
  [2180, 780, 0.05], [2320, 720, 0.09], [2760, 690, 0.13], [2410, 640, 0.18],
  [2880, 600, 0.22], [2520, 560, 0.27], [2300, 520, 0.32], [2690, 480, 0.37],
  [2440, 440, 0.42], [2620, 400, 0.47], [2500, 360, 0.52], [2590, 330, 0.57],
  [2470, 300, 0.62], [2560, 270, 0.66], [2510, 245, 0.70], [2575, 220, 0.74],
  [2530, 200, 0.78], [2555, 180, 0.81], [2520, 165, 0.84], [2548, 150, 0.87],
  [2535, 138, 0.89], [2552, 128, 0.91], [2538, 120, 0.93], [2545, 112, 0.94],
  [2540, 105, 0.95], [2543, 100, 0.96], [2539, 96, 0.97], [2541, 92, 0.98],
].map(([value, margin, trust], i) => ({
  date: new Date(START + i * 7 * 86400000).toISOString().slice(0, 10),
  value,
  margin,
  trust,
}));

export const Converging = () => (
  <Card>
    <div className="headline">
      <div className="value num">
        2,541
        <span className="unit">kcal</span>
      </div>
      <div className="caption">± 92 · Reliable</div>
    </div>
    <TdeeChart points={HISTORY} />
  </Card>
);

/** Early on there is a number, but the band is enormous and the line is red.
 *  Showing it anyway is deliberate -- a single figure cannot show you that it
 *  is settling, but a narrowing band can. */
export const EarlyAndUntrusted = () => (
  <Card>
    <TdeeChart points={HISTORY.slice(0, 6)} />
  </Card>
);

/* A "with gaps" cell is deliberately omitted. TdeeChart filters null points out
 * and draws a continuous line through what remains rather than breaking the
 * path, so a gapped series is visually indistinguishable from a complete one --
 * the cell would just duplicate Converging. (Sparkline DOES break its path, so
 * it has a WithGaps cell that earns its place.) */
