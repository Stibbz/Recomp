import { chartHeight, useChartWidth } from "../../lib/chartsize";
import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { showDay, showSpan } from "../../lib/dates";
import type { TrendPoint } from "../../api/types";

/* The signature element (BUILD_SPEC §8.1): weight trend against the goal line,
 * with the gap between them filled — green when ahead, amber when behind. That
 * filled gap is the whole product in one glance, so it is the one chart worth
 * the effort of drawing by hand.
 *
 * Both series arrive on one date axis from /api/metrics/trend, so every
 * comparison here is a per-index one; there is no date join to get wrong. */

/** The narrow-phone width, used for the first paint until the card is measured
 *  (`lib/chartsize.ts`). The padding is in real pixels at every width, so the
 *  left gutter stays exactly wide enough for a "95.4" axis label. */
const W_MIN = 320;
const H_MIN = 172;
const H_MAX = 260;
const H_RATIO = 0.4;
const PAD = { top: 12, right: 10, bottom: 20, left: 40 };

/** How far past the last reading the goal line keeps running. The API returns
 *  the whole goal, often a year of it — drawn end to end, four weeks of real
 *  data would be a tenth of the width and the fill would vanish. A little
 *  lookahead keeps the chart about the journey while still showing where the
 *  line is heading. */
const LOOKAHEAD_MIN_DAYS = 14;
const LOOKAHEAD_SHARE = 0.25;

function windowPoints(points: TrendPoint[]): TrendPoint[] {
  const lastKnown = points.reduce(
    (acc, p, i) => (p.trend !== null || p.raw !== null ? i : acc),
    -1,
  );
  if (lastKnown < 0) return points;

  const lookahead = Math.max(
    LOOKAHEAD_MIN_DAYS,
    Math.round((lastKnown + 1) * LOOKAHEAD_SHARE),
  );
  return points.slice(0, Math.min(points.length, lastKnown + 1 + lookahead));
}

interface Run {
  from: number;
  to: number;
  ahead: boolean;
}

/** Contiguous stretches where trend and goal both exist, split wherever the
 *  trend crosses the line — so one polygon is never half green and half amber. */
function fillRuns(points: TrendPoint[], losing: boolean): Run[] {
  const side = (p: TrendPoint) =>
    p.trend === null || p.goal === null
      ? null
      : losing
        ? p.trend <= p.goal
        : p.trend >= p.goal;

  const runs: Run[] = [];

  points.forEach((p, i) => {
    const ahead = side(p);
    if (ahead === null) return;

    const last = runs.length > 0 ? runs[runs.length - 1] : null;
    const adjoins = last !== null && last.to === i - 1;
    if (adjoins && last.ahead === ahead) {
      last.to = i;
      return;
    }
    // A run that follows straight on from the previous one starts at its last
    // index, so the two polygons meet at the crossing instead of leaving a
    // one-day gap in the fill.
    runs.push({ from: adjoins ? i - 1 : i, to: i, ahead });
  });

  return runs.filter((r) => r.to > r.from);
}

export function TrendChart({
  points: all,
  losing = true,
}: {
  points: TrendPoint[];
  losing?: boolean;
}) {
  const [box, W] = useChartWidth(W_MIN);
  /** The day being pointed at; null shows the latest reading. */
  const [picked, setPicked] = useState<number | null>(null);
  const H = chartHeight(W, H_MIN, H_MAX, H_RATIO);

  const points = windowPoints(all);
  const values = points
    .flatMap((p) => [p.trend, p.goal, p.raw])
    .filter((v): v is number => v !== null);

  // After the hooks, never before them.
  if (values.length < 2 || points.length < 2) return null;

  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max(0.5, (hi - lo) * 0.12);
  const yMin = lo - pad;
  const yMax = hi + pad;

  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (i / (points.length - 1)) * innerW;
  const y = (v: number) => PAD.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const line = (pick: (p: TrendPoint) => number | null) => {
    let out = "";
    let open = false;
    points.forEach((p, i) => {
      const v = pick(p);
      if (v === null) {
        open = false;
        return;
      }
      out += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      open = true;
    });
    return out.trim();
  };

  const area = (run: Run) => {
    const top: string[] = [];
    const bottom: string[] = [];
    for (let i = run.from; i <= run.to; i += 1) {
      top.push(`${x(i).toFixed(1)},${y(points[i].trend as number).toFixed(1)}`);
      bottom.push(`${x(i).toFixed(1)},${y(points[i].goal as number).toFixed(1)}`);
    }
    return `M${top.join(" L")} L${bottom.reverse().join(" L")} Z`;
  };

  const ticks = [yMin + pad, (yMin + yMax) / 2, yMax - pad];
  const lastTrend = points.reduce(
    (acc, p, i) => (p.trend !== null ? i : acc),
    -1,
  );

  const ends = showSpan(points[0].date, points[points.length - 1].date);

  const at = Math.min(picked ?? Math.max(0, lastTrend), points.length - 1);
  const kg = (v: number | null) => (v === null ? null : `${v.toFixed(1)} kg`);
  const readout = [
    ["trend", kg(points[at].trend)],
    ["goal", kg(points[at].goal)],
    ["scale", kg(points[at].raw)],
  ]
    .filter(([, v]) => v !== null)
    .map(([name, v]) => `${name} ${v}`)
    .join(", ");
  const spoken = `${showDay(points[at].date)}: ${readout}`;

  function point(e: PointerEvent<SVGSVGElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    const share = (((e.clientX - r.left) / r.width) * W - PAD.left) / innerW;
    const i = Math.round(share * (points.length - 1));
    setPicked(Math.max(0, Math.min(points.length - 1, i)));
  }

  function key(e: KeyboardEvent) {
    const to = {
      ArrowLeft: at - 1,
      ArrowRight: at + 1,
      PageUp: at + 7,
      PageDown: at - 7,
      Home: 0,
      End: points.length - 1,
    }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    setPicked(Math.max(0, Math.min(points.length - 1, to)));
  }

  return (
    <div className="chart-box" ref={box}>
      <p className="note num">{spoken}</p>
      <svg
        className="chart"
        viewBox={`0 0 ${W} ${H}`}
        style={{ touchAction: "pan-y" }}
        role="slider"
        tabIndex={0}
        aria-label="Weight trend against the goal line, by day"
        aria-valuemin={0}
        aria-valuemax={points.length - 1}
        aria-valuenow={at}
        aria-valuetext={spoken}
        onKeyDown={key}
        onPointerDown={point}
        onPointerMove={point}
        onPointerLeave={() => setPicked(null)}
        onBlur={() => setPicked(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(t)}
              y2={y(t)}
              stroke="var(--grid)"
              strokeWidth="1"
            />
            <text
              x={PAD.left - 6}
              y={y(t) + 3.5}
              textAnchor="end"
            >
              {t.toFixed(1)}
            </text>
          </g>
        ))}

        {fillRuns(points, losing).map((run) => (
          <path
            key={`${run.from}-${run.to}`}
            d={area(run)}
            fill={run.ahead ? "var(--fill-ahead)" : "var(--fill-behind)"}
            stroke="none"
          />
        ))}

        <path
          d={line((p) => p.goal)}
          fill="none"
          stroke="var(--plan)"
          strokeWidth="1.5"
          strokeDasharray="3.5 3.5"
        />
        <path
          d={line((p) => p.trend)}
          fill="none"
          stroke="var(--metric-weight)"
          strokeWidth="2.2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {lastTrend >= 0 ? (
          <circle
            cx={x(lastTrend)}
            cy={y(points[lastTrend].trend as number)}
            r="3.4"
            fill="var(--metric-weight)"
          />
        ) : null}

        {picked !== null ? (
          <line
            x1={x(at)}
            x2={x(at)}
            y1={PAD.top}
            y2={PAD.top + innerH}
            stroke="var(--accent)"
            strokeWidth="1.5"
          />
        ) : null}

        {[0, points.length - 1].map((i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 6}
            textAnchor={i === 0 ? "start" : "end"}
          >
            {ends[i === 0 ? 0 : 1]}
          </text>
        ))}
      </svg>
    </div>
  );
}
