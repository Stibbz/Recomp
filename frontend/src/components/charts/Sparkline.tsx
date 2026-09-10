/* A quiet weight sparkline for the Progress summary. The full trend-versus-goal
 * chart is the signature element and arrives with the goal editor; this is the
 * supporting figure until then. */

import { chartHeight, useChartWidth } from "../../lib/chartsize";

const W_MIN = 320;
const H_MIN = 56;
const H_MAX = 76;
const H_RATIO = 0.13;
const PAD = 4;

export function Sparkline({ values }: { values: (number | null)[] }) {
  const [box, W] = useChartWidth(W_MIN);
  const H = chartHeight(W, H_MIN, H_MAX, H_RATIO);

  const present = values.filter((v): v is number => v !== null);
  // After the hooks, never before them.
  if (present.length < 2) return null;

  const lo = Math.min(...present);
  const hi = Math.max(...present);
  const span = hi - lo || 1;

  const x = (i: number) => PAD + (i / (values.length - 1)) * (W - PAD * 2);
  const y = (v: number) => PAD + (1 - (v - lo) / span) * (H - PAD * 2);

  let d = "";
  let open = false;
  values.forEach((v, i) => {
    if (v === null) {
      open = false;
      return;
    }
    d += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
    open = true;
  });

  const lastIndex = values.reduce<number>(
    (acc, v, i) => (v !== null ? i : acc),
    -1,
  );

  return (
    <div className="chart-box" ref={box}>
      <svg
        className="chart"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Recent weight readings"
      >
        <path
          d={d.trim()}
          fill="none"
          stroke="var(--metric-weight)"
          strokeWidth="2.2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {lastIndex >= 0 ? (
          <circle
            cx={x(lastIndex)}
            cy={y(values[lastIndex] as number)}
            r="3.4"
            fill="var(--metric-weight)"
          />
        ) : null}
      </svg>
    </div>
  );
}
