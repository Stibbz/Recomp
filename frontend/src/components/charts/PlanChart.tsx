import { chartHeight, useChartWidth } from "../../lib/chartsize";
import type { Checkin, TrendPoint } from "../../api/types";

/* The plan's own shape: one line from the start weight through every checkpoint
 * to the target, with a dot on each anchor.
 *
 * Deliberately the same drawing as the Progress chart's goal line — same dash,
 * same ink, same geometry — because it IS that line, read off the same
 * server-computed series. A second interpolation here would eventually disagree
 * with the one the app measures you against, which is the exact bug §3.5 exists
 * to prevent.
 *
 * What it adds is the anchors. On Progress the goal line is background; here it
 * is the subject, and the whole question is where the bends are. */

const W_MIN = 320;
const H_MIN = 150;
const H_MAX = 230;
const H_RATIO = 0.36;
const PAD = { top: 14, right: 12, bottom: 22, left: 40 };

export function PlanChart({
  points,
  checkins = [],
}: {
  points: TrendPoint[];
  /** Anchor markers. They carry the dates, so a dot lands on the same x the
   *  line does without this file knowing anything about weeks. */
  checkins?: Checkin[];
}) {
  const [box, W] = useChartWidth(W_MIN);
  const H = chartHeight(W, H_MIN, H_MAX, H_RATIO);

  const planned = points.filter((p) => p.goal !== null);
  const values = planned.map((p) => p.goal as number);

  // After the hooks, never before them.
  if (values.length < 2) return null;

  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max(0.5, (hi - lo) * 0.12);
  const yMin = lo - pad;
  const yMax = hi + pad;

  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (i / (planned.length - 1)) * innerW;
  const y = (v: number) =>
    PAD.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const path = planned
    .map(
      (p, i) =>
        `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.goal as number).toFixed(1)}`,
    )
    .join(" ");

  const index = new Map(planned.map((p, i) => [p.date, i]));
  const dots = checkins
    .map((c) => ({ checkin: c, i: index.get(c.date) }))
    .filter(
      (d): d is { checkin: Checkin; i: number } => d.i !== undefined,
    );

  const ticks = [yMin + pad, (yMin + yMax) / 2, yMax - pad];

  return (
    <div className="chart-box" ref={box}>
      <svg
        className="chart"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="The shape of the plan, from start through checkpoints to target"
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
              {t.toFixed(1)}
            </text>
          </g>
        ))}

        <path
          d={path}
          fill="none"
          stroke="var(--text-2)"
          strokeWidth="1.6"
          strokeDasharray="3.5 3.5"
          strokeLinejoin="round"
        />

        {dots.map(({ checkin, i }) => (
          <circle
            key={`${checkin.kind}-${checkin.week}`}
            cx={x(i)}
            cy={y(planned[i].goal as number)}
            r={checkin.kind === "checkpoint" ? 3.2 : 4.2}
            fill={
              checkin.status === "done"
                ? "var(--positive)"
                : "var(--metric-weight)"
            }
          />
        ))}

        {[0, planned.length - 1].map((i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 6}
            textAnchor={i === 0 ? "start" : "end"}
            fontSize="10"
            fill="var(--text-2)"
          >
            {new Date(planned[i].date + "T00:00:00").toLocaleDateString(
              undefined,
              { day: "numeric", month: "short" },
            )}
          </text>
        ))}
      </svg>
    </div>
  );
}
