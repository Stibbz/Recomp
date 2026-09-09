import type { DailyLog, Goal, Summary, Trend } from "../api/types";
import { Sparkline } from "../components/charts/Sparkline";
import { TrendChart } from "../components/charts/TrendChart";
import { Card, Empty, Meter, NavBar, Row, Section, fmt } from "../components/ui";

/* Every number on this screen comes from the server (§3.6). The trend, the goal
 * line and the metrics derived from them are one set of rules, and a second
 * implementation here would eventually disagree with the first. */

export function ProgressScreen({
  goal,
  days,
  summary,
  trend,
}: {
  goal: Goal | null;
  days: DailyLog[];
  summary: Summary | null;
  trend: Trend | null;
}) {
  const points = trend?.points ?? [];
  const hasGoalLine = points.some((p) => p.goal !== null);
  const losing = goal ? goal.target_weight_kg < goal.start_weight_kg : true;
  const withWeight = days.filter((d) => d.weight_kg !== null).length;
  const trendNow = summary?.trend_now ?? null;

  return (
    <>
      <NavBar title="Progress" />

      <Section>
        <Card>
          {trendNow === null ? (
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
                  {trendNow.toFixed(1)}
                  <span className="unit">kg trend</span>
                </div>
                <div className="caption">
                  {summary?.direction_text}
                  {summary?.personal_best ? " · a new low" : ""}
                </div>
              </div>
              {hasGoalLine ? (
                <>
                  <TrendChart points={points} losing={losing} />
                  <div className="chart-legend">
                    <span>
                      <i className="swatch swatch-trend" /> trend
                    </span>
                    <span>
                      <i className="swatch swatch-goal" /> goal line
                    </span>
                  </div>
                </>
              ) : (
                <Sparkline values={points.map((p) => p.trend)} />
              )}
            </>
          )}
        </Card>
      </Section>

      {summary && goal ? (
        <Section title="Against the plan">
          <Card>
            <Row
              label="Pace"
              sub={summary.pace_text}
              value={
                summary.pace_delta_kg === null
                  ? "—"
                  : `${summary.pace_delta_kg > 0 ? "+" : ""}${summary.pace_delta_kg.toFixed(1)} kg`
              }
            />
            {summary.progress_pct !== null ? (
              <div className="row">
                <div className="row-label">
                  Progress toward target
                  <span className="row-sub">
                    {fmt.kg(goal.start_weight_kg)} → {fmt.kg(goal.target_weight_kg)}
                  </span>
                </div>
                <div className="row-value num">
                  {Math.round(summary.progress_pct)}%
                </div>
              </div>
            ) : null}
            {summary.progress_pct !== null ? (
              <div className="pad">
                <Meter have={summary.progress_pct} need={100} />
              </div>
            ) : null}
          </Card>
        </Section>
      ) : null}

      <Section title="Consistency">
        <Card>
          <Row
            label="Logging streak"
            sub="Consecutive days with calories logged"
            value={`${summary?.logging_streak ?? 0} ${
              summary?.logging_streak === 1 ? "day" : "days"
            }`}
          />
          {summary?.consistency != null ? (
            <Row
              label="Days logged since starting"
              value={`${Math.round(summary.consistency * 100)}%`}
            />
          ) : null}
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

      {goal === null ? (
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
