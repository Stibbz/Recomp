import type { DailyLog, Me } from "../api/types";
import { Sparkline } from "../components/charts/Sparkline";
import { Card, Empty, NavBar, Row, Section, fmt } from "../components/ui";

/** Trailing simple mean, mirroring services/trend.py: a 7-day window needing at
 *  least 3 readings, so the line breaks over a gap rather than inventing one. */
function trendAt(index: number, weights: (number | null)[]): number | null {
  const window = weights
    .slice(Math.max(0, index - 6), index + 1)
    .filter((v): v is number => v !== null);
  if (window.length < 3) return null;
  return window.reduce((a, b) => a + b, 0) / window.length;
}

export function ProgressScreen({ me, days }: { me: Me; days: DailyLog[] }) {
  const weights = days.map((d) => d.weight_kg);
  const trend = weights.map((_, i) => trendAt(i, weights));

  const latestTrend = [...trend].reverse().find((v) => v !== null) ?? null;
  const weekAgoIndex = trend.length - 8;
  const priorTrend = weekAgoIndex >= 0 ? trend[weekAgoIndex] : null;
  const delta =
    latestTrend !== null && priorTrend !== null ? latestTrend - priorTrend : null;

  const withWeight = days.filter((d) => d.weight_kg !== null).length;
  const streak = countStreak(days);

  return (
    <>
      <NavBar title="Progress" />

      <Section>
        <Card>
          {latestTrend === null ? (
            <Empty title="Building your trend">
              {withWeight === 0
                ? "No weigh-ins yet."
                : `${withWeight} ${withWeight === 1 ? "reading" : "readings"} so far.`}{" "}
              The trend needs three inside a seven-day window before it means
              anything — daily scale weight on its own is mostly water.
            </Empty>
          ) : (
            <>
              <div className="headline">
                <div className="value num">
                  {latestTrend.toFixed(1)}
                  <span className="unit">kg trend</span>
                </div>
                <div className="caption">
                  {delta === null
                    ? "Not enough history for a weekly comparison yet"
                    : describe(delta)}
                </div>
              </div>
              <Sparkline values={trend} />
            </>
          )}
        </Card>
      </Section>

      <Section title="Consistency">
        <Card>
          <Row
            label="Logging streak"
            sub="Consecutive days with calories logged"
            value={`${streak} ${streak === 1 ? "day" : "days"}`}
          />
          <Row label="Days with a weigh-in" value={withWeight} />
          <Row label="Days recorded" value={days.length} />
        </Card>
      </Section>

      <Section title="Recent days">
        <Card>
          {days.length === 0 ? (
            <Empty title="Nothing yet">
              Your phone pushes the last seven days on every run.
            </Empty>
          ) : (
            [...days]
              .reverse()
              .slice(0, 14)
              .map((d) => (
                <Row
                  key={d.date}
                  label={fmt.date(d.date)}
                  sub={d.weight_source ?? undefined}
                  value={
                    <>
                      {fmt.kg(d.weight_kg)}
                      <span className="row-sub">
                        {d.calories === null
                          ? "no food logged"
                          : `${fmt.kcal(d.calories)} kcal`}
                      </span>
                    </>
                  }
                />
              ))
          )}
        </Card>
      </Section>

      {me.active_goal === null ? (
        <Section>
          <Card>
            <Empty title="No goal set">
              Set one on the Goal tab and this screen gains a target line to
              measure against.
            </Empty>
          </Card>
        </Section>
      ) : null}
    </>
  );
}

function describe(delta: number): string {
  if (delta < -0.15) return `Down ${Math.abs(delta).toFixed(1)}kg this week`;
  if (delta > 0.15) return `Up ${delta.toFixed(1)}kg this week`;
  return "Holding steady";
}

/** Consecutive days ending today (or yesterday) that carry calories. Keys on
 *  calories because weight arrives by itself once ingest is automated. */
function countStreak(days: DailyLog[]): number {
  const logged = new Set(
    days.filter((d) => d.calories !== null).map((d) => d.date),
  );
  const cursor = new Date();
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  if (!logged.has(iso(cursor))) cursor.setDate(cursor.getDate() - 1);

  let streak = 0;
  while (logged.has(iso(cursor))) {
    streak += 1;
    cursor.setDate(cursor.getDate() - 1);
  }
  return streak;
}
