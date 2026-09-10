import type { TdeePoint } from "../../api/types";
import { chartHeight, useChartWidth } from "../../lib/chartsize";
import { trustColor } from "../../lib/trust";

/* The convergence curve: what the estimate said on each earlier day, with its
 * margin as a band around it.
 *
 * This is the argument for showing a number from the first pair rather than
 * withholding one for six weeks. A single figure cannot show you that it is
 * settling; a narrowing band can. The line is coloured by the trust at each
 * point, so the chart reddens at the left and greens toward the present.
 *
 * Hand-written SVG: a chart library is 100KB+ gzipped to draw a line and a
 * ribbon, and it would fight the type and colour system on every axis label. */

/* See `lib/chartsize.ts`: the viewBox is the card's measured width, so the ink
 * keeps its intended size instead of being magnified on a desktop column. */
const W_MIN = 320;
const H_MIN = 160;
const H_MAX = 240;
const H_RATIO = 0.37;
const PAD = { top: 12, right: 10, bottom: 20, left: 42 };

export function TdeeChart({ points }: { points: TdeePoint[] }) {
  const [box, W] = useChartWidth(W_MIN);
  const H = chartHeight(W, H_MIN, H_MAX, H_RATIO);

  const usable = points.filter(
    (p): p is TdeePoint & { value: number } => p.value !== null,
  );
  // After the hooks, never before them.
  if (usable.length < 2) return null;

  const bounds = usable.flatMap((p) => [
    p.value + (p.margin ?? 0),
    p.value - (p.margin ?? 0),
  ]);
  const lo = Math.min(...bounds);
  const hi = Math.max(...bounds);
  const pad = Math.max(50, (hi - lo) * 0.1);
  const yMin = lo - pad;
  const yMax = hi + pad;

  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (i / (usable.length - 1)) * innerW;
  const y = (v: number) =>
    PAD.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const band = [
    ...usable.map((p, i) => `${x(i).toFixed(1)},${y(p.value + (p.margin ?? 0)).toFixed(1)}`),
    ...usable
      .map((p, i) => `${x(i).toFixed(1)},${y(p.value - (p.margin ?? 0)).toFixed(1)}`)
      .reverse(),
  ];

  const ticks = [yMin + pad, (yMin + yMax) / 2, yMax - pad];
  const last = usable[usable.length - 1];

  return (
    <div className="chart-box" ref={box}>
      <svg
        className="chart"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="TDEE estimate over time, with its margin of error narrowing"
      >
        {ticks.map((t) => (
          <g key={t}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(t)}
              y2={y(t)}
              stroke="var(--grid)"
              strokeWidth="0.5"
            />
            <text
              x={PAD.left - 6}
              y={y(t) + 3.5}
              textAnchor="end"
              fontSize="10"
              fill="var(--text-2)"
              style={{ fontVariantNumeric: "tabular-nums" }}
            >
              {Math.round(t)}
            </text>
          </g>
        ))}

        <path
          d={`M${band.join(" L")} Z`}
          fill="var(--text-2)"
          fillOpacity="0.12"
        />

        {/* One segment per step so the line can carry the trust colour along its
            length -- the whole story is that the left end is not to be believed. */}
        {usable.slice(1).map((p, i) => (
          <line
            key={p.date}
            x1={x(i)}
            y1={y(usable[i].value)}
            x2={x(i + 1)}
            y2={y(p.value)}
            stroke={trustColor(p.trust)}
            strokeWidth="2.2"
            strokeLinecap="round"
          />
        ))}

        <circle
          cx={x(usable.length - 1)}
          cy={y(last.value)}
          r="3.4"
          fill={trustColor(last.trust)}
        />

        {[0, usable.length - 1].map((i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 6}
            textAnchor={i === 0 ? "start" : "end"}
            fontSize="10"
            fill="var(--text-2)"
          >
            {new Date(usable[i].date + "T00:00:00").toLocaleDateString(
              undefined,
              { day: "numeric", month: "short" },
            )}
          </text>
        ))}
      </svg>
    </div>
  );
}
