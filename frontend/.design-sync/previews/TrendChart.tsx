import { Card, TrendChart } from "health-frontend";

/* The signature element: trend against the goal line, with the gap between
 * them filled -- green while ahead, amber while behind.
 *
 * Both series arrive on one date axis from /api/metrics/trend, so these are
 * per-index pairs. Values are fixed rather than generated: a preview that
 * renders differently on each build churns its own grade. */

type Point = {
  date: string;
  raw: number | null;
  trend: number | null;
  goal: number | null;
  week: number;
};

const START = Date.UTC(2025, 6, 7); // 2025-07-07, a Monday

function series(
  trend: (number | null)[],
  goal: (i: number) => number | null,
): Point[] {
  return trend.map((t, i) => ({
    date: new Date(START + i * 86400000).toISOString().slice(0, 10),
    raw: t === null ? null : Math.round((t + (i % 3 === 0 ? 0.4 : -0.3)) * 10) / 10,
    trend: t,
    goal: goal(i),
    week: Math.floor(i / 7) + 1,
  }));
}

/** Ahead of plan: the trend sits below the goal line, so the fill is green. */
const AHEAD = series(
  [
    88.4, 88.3, 88.1, 88.0, 87.8, 87.6, 87.4, 87.3, 87.1, 86.9, 86.7, 86.6,
    86.4, 86.2, 86.1, 85.9, 85.7, 85.6, 85.4, 85.2, 85.1, 84.9, 84.7, 84.6,
    84.4, 84.2, 84.1, 83.9,
  ],
  (i) => Math.round((88.4 - i * 0.09) * 100) / 100,
);

/** Behind plan: the same goal line, a trend that stalls -- the fill turns amber. */
const BEHIND = series(
  [
    88.4, 88.4, 88.3, 88.3, 88.2, 88.2, 88.1, 88.1, 88.0, 88.0, 87.9, 87.9,
    87.9, 87.8, 87.8, 87.8, 87.7, 87.7, 87.7, 87.6, 87.6, 87.6, 87.5, 87.5,
    87.5, 87.4, 87.4, 87.4,
  ],
  (i) => Math.round((88.4 - i * 0.09) * 100) / 100,
);

/** A cut that starts behind and crosses to ahead -- both fills in one chart,
 *  meeting at the crossing rather than leaving a one-day gap. */
const CROSSING = series(
  [
    // A fortnight of water retention holding the trend flat above the line...
    88.4, 88.4, 88.4, 88.3, 88.3, 88.3, 88.2, 88.2, 88.2, 88.1, 88.1, 88.0,
    // ...then it breaks and runs well under it.
    87.7, 87.3, 86.9, 86.5, 86.1, 85.7, 85.3, 84.9, 84.5, 84.2, 83.9, 83.6,
    83.3, 83.0, 82.8, 82.6,
  ],
  (i) => Math.round((88.4 - i * 0.09) * 100) / 100,
);

export const Ahead = () => (
  <Card>
    <TrendChart points={AHEAD} losing />
    <div className="chart-legend">
      <span>
        <i className="swatch swatch-trend" /> trend
      </span>
      <span>
        <i className="swatch swatch-goal" /> goal line
      </span>
    </div>
  </Card>
);

export const Behind = () => (
  <Card>
    <TrendChart points={BEHIND} losing />
  </Card>
);

export const Crossing = () => (
  <Card>
    <TrendChart points={CROSSING} losing />
  </Card>
);

/** No goal line yet -- the goal series is all null, so only the trend draws. */
export const TrendOnly = () => (
  <Card>
    <TrendChart points={series(AHEAD.map((p) => p.trend), () => null)} losing />
  </Card>
);
