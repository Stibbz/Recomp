import type { WeeklyTdee } from "../../api/types";

/* Raw weekly TDEE (thin) against the rolling average (bold accent).
 *
 * Hand-written SVG on purpose: a chart library is 100KB+ gzipped to draw two
 * polylines, and it would fight the type and colour system on every axis label.
 * One scale places the marks, the ticks and the labels, and every label names a
 * value the chart actually reaches. */

const W = 320;
const H = 150;
const PAD = { top: 12, right: 10, bottom: 20, left: 40 };

export interface TdeePoint {
  label: string;
  raw: number | null;
  rolling: number | null;
}

/** Rolling mean over the trailing `window` GOOD weeks, drawn only where a full
 *  window exists -- the same rule the headline uses, so the chart cannot imply
 *  more confidence than the number does. */
export function toPoints(weeks: WeeklyTdee[], window: number): TdeePoint[] {
  const good: number[] = [];
  return weeks.map((w) => {
    const usable = w.confidence === "good" && w.tdee !== null;
    if (usable) good.push(w.tdee as number);
    const rolling =
      good.length >= window
        ? good.slice(-window).reduce((a, b) => a + b, 0) / window
        : null;
    return {
      label: `w${w.iso_week}`,
      raw: w.tdee,
      rolling: usable ? rolling : null,
    };
  });
}

function segments(values: (number | null)[]): number[][] {
  const runs: number[][] = [];
  let run: number[] = [];
  values.forEach((v, i) => {
    if (v === null) {
      if (run.length) runs.push(run);
      run = [];
    } else {
      run.push(i);
    }
  });
  if (run.length) runs.push(run);
  return runs;
}

export function TdeeChart({ points }: { points: TdeePoint[] }) {
  const all = points
    .flatMap((p) => [p.raw, p.rolling])
    .filter((v): v is number => v !== null);

  if (all.length < 2) return null;

  const lo = Math.min(...all);
  const hi = Math.max(...all);
  // A flat series would collapse to a zero-height scale.
  const pad = Math.max(60, (hi - lo) * 0.15);
  const yMin = lo - pad;
  const yMax = hi + pad;

  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) =>
    PAD.left + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const y = (v: number) =>
    PAD.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const path = (values: (number | null)[]) =>
    segments(values)
      .map((run) =>
        run
          .map((i, n) => `${n === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(values[i] as number).toFixed(1)}`)
          .join(" "),
      )
      .join(" ");

  const ticks = [yMin + (yMax - yMin) * 0.5, yMax - pad, yMin + pad].filter(
    (v, i, a) => a.indexOf(v) === i,
  );

  const lastRolling = [...points].reverse().find((p) => p.rolling !== null);
  const lastIndex = lastRolling ? points.lastIndexOf(lastRolling) : -1;

  return (
    <svg
      className="chart"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label="Weekly TDEE against its rolling average"
    >
      {ticks.map((t) => (
        <g key={t}>
          <line
            x1={PAD.left}
            x2={W - PAD.right}
            y1={y(t)}
            y2={y(t)}
            stroke="var(--separator)"
            strokeWidth="0.5"
          />
          <text
            x={PAD.left - 6}
            y={y(t) + 3.5}
            textAnchor="end"
            fontSize="9"
            fill="var(--text-2)"
            style={{ fontVariantNumeric: "tabular-nums" }}
          >
            {Math.round(t)}
          </text>
        </g>
      ))}

      <path
        d={path(points.map((p) => p.raw))}
        fill="none"
        stroke="var(--text-2)"
        strokeWidth="1"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <path
        d={path(points.map((p) => p.rolling))}
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      {lastIndex >= 0 && lastRolling?.rolling !== null ? (
        <circle
          cx={x(lastIndex)}
          cy={y(lastRolling!.rolling as number)}
          r="3"
          fill="var(--accent)"
        />
      ) : null}

      {points.map((p, i) =>
        i === 0 || i === points.length - 1 ? (
          <text
            key={p.label + i}
            x={x(i)}
            y={H - 6}
            textAnchor={i === 0 ? "start" : "end"}
            fontSize="9"
            fill="var(--text-2)"
          >
            {p.label}
          </text>
        ) : null,
      )}
    </svg>
  );
}
