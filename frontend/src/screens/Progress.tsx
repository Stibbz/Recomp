import { useState } from "react";
import type { DailyLog, Goal, ProgressEntry, Summary, Trend } from "../api/types";
import { Sparkline } from "../components/charts/Sparkline";
import { TrendChart } from "../components/charts/TrendChart";
import {
  Actions,
  Banner,
  Button,
  Card,
  Disclosure,
  Empty,
  Meter,
  NavBar,
  Row,
  Section,
  fmt,
  plural,
} from "../components/ui";
import { nextAction, periodText, planKey, whenText } from "../lib/checkin";
import { navigate } from "../lib/route";

/* Every number on this screen comes from the server (§3.6). The trend, the goal
 * line and the metrics derived from them are one set of rules, and a second
 * implementation here would eventually disagree with the first. */

/** Recent days is a glance, not a ledger: a week, and the rest one tap away. */
const RECENT_DAYS = 7;

export function ProgressScreen({
  goal,
  days,
  summary,
  trend,
  entries,
  showBodyfat,
  onSettings,
}: {
  goal: Goal | null;
  days: DailyLog[];
  summary: Summary;
  trend: Trend;
  entries: ProgressEntry[];
  showBodyfat: boolean;
  onSettings: () => void;
}) {
  const [allDays, setAllDays] = useState(false);

  const { points } = trend;
  const hasGoalLine = points.some((p) => p.goal !== null);
  const losing = goal ? goal.target_weight_kg < goal.start_weight_kg : true;
  const withWeight = days.filter((d) => d.weight_kg !== null).length;
  const trendNow = summary.trend_now;
  const canCompare = (["front", "side", "back"] as const).some(
    (a) => entries.filter((e) => e.photos.some((p) => p.angle === a)).length >= 2,
  );

  const rows = [...days].reverse();
  const shown = allDays ? rows : rows.slice(0, RECENT_DAYS);
  const owed = nextAction(summary.checkins);

  /** What the body reads now, and what it read last time. */
  const recentEntries = [...entries]
    .sort((a, b) => b.date.localeCompare(a.date))
    .slice(0, 2);

  return (
    <div className="page">
      <NavBar title="Progress" onSettings={onSettings} />

      <div className="columns">
        <div>
          {owed !== null ? (
            <Banner urgent>
              <strong>
                {owed.label} check-in {whenText(owed)}.
              </strong>{" "}
              Weigh in, measure and take the three photos. It is about{" "}
              {periodText(owed)}.
            </Banner>
          ) : null}

          <Section>
            {trendNow === null ? (
              <Empty title="Building your trend">
                {withWeight === 0
                  ? "No weigh-ins yet."
                  : `${plural(withWeight, "reading")} so far.`}{" "}
                The trend needs three within seven days before it means anything:
                daily scale weight on its own is mostly water.
              </Empty>
            ) : (
              <>
                <div className="headline">
                  <div className="value num">
                    {trendNow.toFixed(1)}
                    <span className="unit">kg trend</span>
                  </div>
                  <div className="caption">
                    {summary.direction_text}
                    {summary.personal_best
                      ? losing
                        ? ", and a new low"
                        : ", and a new high"
                      : ""}
                  </div>
                </div>
                {hasGoalLine ? (
                  <>
                    <TrendChart points={points} losing={losing} />
                    <div className="chart-legend">
                      <span>
                        <i className="swatch" /> trend
                      </span>
                      <span>
                        <i className="swatch swatch-goal" /> goal
                      </span>
                      <span>
                        <i className="swatch swatch-ahead" /> ahead of plan
                      </span>
                      <span>
                        <i className="swatch swatch-behind" /> behind plan
                      </span>
                    </div>
                  </>
                ) : (
                  <Sparkline values={points.map((p) => p.trend)} />
                )}
              </>
            )}
          </Section>

          {goal ? (
            <Section title="Against the plan">
              <Card>
                <Row
                  label="Pace"
                  sub={summary.pace_text}
                  value={
                    summary.pace_delta_kg === null
                      ? "—"
                      : `${fmt.signed(summary.pace_delta_kg)} kg`
                  }
                />
                {summary.progress_pct !== null ? (
                  <>
                    <Row
                      label="Progress toward target"
                      sub={`${fmt.kg(goal.start_weight_kg)} to ${fmt.kg(goal.target_weight_kg)}`}
                      value={`${Math.round(summary.progress_pct)}%`}
                    />
                    <Meter
                      label="Progress toward target"
                      have={summary.progress_pct}
                      need={100}
                    />
                  </>
                ) : null}
              </Card>
            </Section>
          ) : (
            <Section title="Against the plan">
              <Empty title="No goal yet">
                Set one and this page shows how your weight compares with your own
                plan.
              </Empty>
              <a className="link link-line" href="#/goal">
                Go to Goal
              </a>
            </Section>
          )}
        </div>

        <div>
          {/* Photos are counted, never shown: a body on a screen you did not ask
              to look at is the fastest way to make someone stop opening an app. */}
          <Section title="Check-ins">
            {recentEntries.length === 0 ? (
              <Empty title="No check-ins yet">
                A check-in is a date, whatever you measured, and up to three
                photos. Your plan asks for one at the start, at every checkpoint
                and at the target.
              </Empty>
            ) : (
              recentEntries.map((e, i) => (
                <button
                  key={e.id}
                  type="button"
                  className="row row-tappable"
                  onClick={() => navigate(`#/check-in/${e.id}`)}
                >
                  <span className="row-label">
                    {i === 0 ? "Latest" : "Previous"}, {fmt.date(e.date)}
                    <span className="row-sub num">
                      <Measures entry={e} showBodyfat={showBodyfat} />
                    </span>
                  </span>
                  <span className="row-value num">{fmt.kg(e.weight_kg)}</span>
                </button>
              ))
            )}
          </Section>

          <Section title="Recent days">
            {rows.length === 0 ? (
              <Empty title="Nothing logged yet">
                Weigh-ins and calories show up here once they arrive. To fill in
                days yourself, use "Add past data" on the Data page.
              </Empty>
            ) : (
              <table className="table num">
                <thead>
                  <tr>
                    <th scope="col">Day</th>
                    <th scope="col" className="right">
                      Weight
                    </th>
                    <th scope="col" className="right">
                      Eaten
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((d) => (
                    <tr key={d.date}>
                      <th scope="row">{fmt.date(d.date)}</th>
                      <td className="right">{fmt.kg(d.weight_kg)}</td>
                      <td className="right">
                        {d.calories === null ? "—" : `${fmt.kcal(d.calories)} kcal`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {rows.length > RECENT_DAYS ? (
              <button
                type="button"
                className="link link-line"
                onClick={() => setAllDays((v) => !v)}
              >
                {allDays ? `Show the last ${RECENT_DAYS} days` : `Show all ${rows.length} days`}
              </button>
            ) : null}
          </Section>

          <Section>
            <Disclosure
              title="Consistency"
              summary={`${plural(summary.logging_streak, "day")} in a row`}
            >
              <Row
                label="Logging streak"
                sub="Days in a row with calories logged"
                value={plural(summary.logging_streak, "day")}
              />
              {summary.consistency !== null ? (
                <Row
                  label="Days logged since starting"
                  value={`${Math.round(summary.consistency * 100)}%`}
                />
              ) : null}
              <Row label="Days with a weigh-in" value={withWeight} />
              <Row label="Days recorded" value={days.length} />
            </Disclosure>
          </Section>
        </div>
      </div>

      <Actions
        extra={
          canCompare ? (
            <Button kind="bare" onClick={() => navigate("#/progress/compare")}>
              Compare photos
            </Button>
          ) : null
        }
      >
        {owed !== null ? (
          <Button onClick={() => navigate(`#/check-in?plan=${planKey(owed)}`)}>
            {`Do ${owed.label.toLowerCase()} check-in`}
          </Button>
        ) : (
          <Button onClick={() => navigate("#/check-in")}>Add check-in</Button>
        )}
      </Actions>
    </div>
  );
}

/** The tape and the calipers, under the date. A field never filled simply does
 *  not appear: a check-in may be partial, and a row of dashes reads as failure. */
function Measures({
  entry,
  showBodyfat,
}: {
  entry: ProgressEntry;
  showBodyfat: boolean;
}) {
  const parts: string[] = [];
  if (entry.waist_cm !== null) parts.push(`waist ${entry.waist_cm.toFixed(1)}`);
  if (entry.chest_cm !== null) parts.push(`chest ${entry.chest_cm.toFixed(1)}`);
  if (entry.biceps_cm !== null) parts.push(`biceps ${entry.biceps_cm.toFixed(1)}`);
  if (showBodyfat && entry.bodyfat_pct !== null)
    parts.push(`${entry.bodyfat_pct.toFixed(1)}% fat`);
  parts.push(entry.photos.length === 0 ? "no photos" : plural(entry.photos.length, "photo"));
  return <>{parts.join(", ")}</>;
}
