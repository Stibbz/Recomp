import { useEffect, useState, type ReactNode } from "react";
import type {
  Checkin,
  DailyLog,
  Goal,
  ProgressEntry,
  Summary,
  Trend,
} from "../api/types";
import { Sparkline } from "../components/charts/Sparkline";
import { TrendChart } from "../components/charts/TrendChart";
import { Compare } from "../components/Compare";
import { EntryForm } from "../components/EntryForm";
import { nextAction, periodText, whenText } from "../lib/checkin";
import {
  Banner,
  Card,
  Empty,
  Meter,
  NavBar,
  Row,
  Section,
  fmt,
} from "../components/ui";

/* Every number on this screen comes from the server (§3.6). The trend, the goal
 * line and the metrics derived from them are one set of rules, and a second
 * implementation here would eventually disagree with the first. */

/** Recent days is a glance, not a ledger — a week fits on a phone screen, and
 *  the rest is one tap away for anyone who wants it. */
const RECENT_DAYS = 7;

export function ProgressScreen({
  goal,
  days,
  summary,
  trend,
  entries,
  showBodyfat,
  leading,
  openCheckin = null,
  onCheckinOpened,
  onReload,
}: {
  goal: Goal | null;
  days: DailyLog[];
  summary: Summary | null;
  trend: Trend | null;
  entries: ProgressEntry[];
  showBodyfat: boolean;
  leading?: ReactNode;
  /** A check-in started from the Goal tab: open its form straight away. */
  openCheckin?: Checkin | null;
  onCheckinOpened?: () => void;
  onReload: () => void;
}) {
  const [editing, setEditing] = useState<ProgressEntry | null | "new">(null);
  const [comparing, setComparing] = useState(false);
  const [allDays, setAllDays] = useState(false);
  const [prefill, setPrefill] = useState<Checkin | null>(null);

  /* The hand-off is consumed once, on arrival, so backing out of the form lands
   * on Progress rather than bouncing straight back into it. An effect rather
   * than a render-time branch: clearing it writes to the parent, and that is a
   * side effect however tidy it looks inline. */
  useEffect(() => {
    if (openCheckin === null) return;
    setPrefill(openCheckin);
    setEditing("new");
    onCheckinOpened?.();
  }, [openCheckin, onCheckinOpened]);

  if (editing !== null) {
    return (
      <EntryForm
        entry={editing === "new" ? null : editing}
        checkin={editing === "new" ? prefill : null}
        showBodyfat={showBodyfat}
        onCancel={() => {
          setEditing(null);
          setPrefill(null);
        }}
        onReload={onReload}
        onDone={() => {
          setEditing(null);
          setPrefill(null);
          onReload();
        }}
      />
    );
  }

  if (comparing) {
    return <Compare entries={entries} onClose={() => setComparing(false)} />;
  }

  const points = trend?.points ?? [];
  const hasGoalLine = points.some((p) => p.goal !== null);
  const losing = goal ? goal.target_weight_kg < goal.start_weight_kg : true;
  const withWeight = days.filter((d) => d.weight_kg !== null).length;
  const trendNow = summary?.trend_now ?? null;
  const withPhotos = entries.filter((e) => e.photos.length > 0);

  const rows = [...days].reverse();
  const shown = allDays ? rows : rows.slice(0, RECENT_DAYS);

  const owed = nextAction(summary?.checkins ?? []);

  /** The two most recent check-ins: what the body reads now, and what it read
   *  last time. Everything else is history the compare view is for. */
  const recentEntries = [...entries]
    .sort((a, b) => b.date.localeCompare(a.date))
    .slice(0, 2);

  function startCheckin(c: Checkin | null) {
    setPrefill(c);
    setEditing("new");
  }

  return (
    <>
      <NavBar title="Progress" leading={leading} />

      {owed !== null ? (
        <Banner urgent>
          <strong>
            {owed.label} check-in {whenText(owed)}.
          </strong>{" "}
          Weigh in, measure, and take the three photos — this one is about{" "}
          {periodText(owed)}, and {fmt.date(owed.date)} only comes round once.{" "}
          <button
            type="button"
            className="link"
            onClick={() => startCheckin(owed)}
          >
            Do it now
          </button>
        </Banner>
      ) : null}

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

      <Section title="Recent days">
        <Card>
          {rows.length === 0 ? (
            <Empty title="Nothing yet">
              Your phone pushes the last seven days on every run.
            </Empty>
          ) : (
            shown.map((d) => (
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
        {rows.length > RECENT_DAYS ? (
          <div className="btn-row">
            <button
              className="btn btn-quiet"
              type="button"
              onClick={() => setAllDays((v) => !v)}
            >
              {allDays
                ? `Show ${RECENT_DAYS} days`
                : `Show all ${rows.length} days`}
            </button>
          </div>
        ) : null}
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

      {/* The last two check-ins, side by side in time. Photos are counted, never
          shown: a body on a screen you did not ask to look at is the fastest way
          to make someone stop opening an app. The compare view is where they
          live, and it takes a deliberate tap to get there. */}
      <Section title="Check-ins">
        <Card>
          {recentEntries.length === 0 ? (
            <Empty title="No check-ins yet">
              A check-in is a date, whatever you measured, and up to three
              photos. Your plan asks for one at the start, at every checkpoint
              and at the target — those are the ones that show progress.
            </Empty>
          ) : (
            recentEntries.map((e, i) => (
              <button
                key={e.id}
                type="button"
                className="row row-tappable"
                onClick={() => setEditing(e)}
              >
                <span className="row-label">
                  {i === 0 ? "Latest" : "Previous"}
                  <span className="row-sub">
                    {fmt.date(e.date)}
                    {" · "}
                    {e.photos.length === 0
                      ? "no photos"
                      : `${e.photos.length} ${e.photos.length === 1 ? "photo" : "photos"}`}
                  </span>
                  <span className="row-sub num">
                    <Measures entry={e} showBodyfat={showBodyfat} />
                  </span>
                </span>
                <span className="row-value num">{fmt.kg(e.weight_kg)}</span>
              </button>
            ))
          )}

          {/* Anchored to the bottom of the panel it belongs to: adding a
              check-in is the thing you do after reading the last two. */}
          <div className="pad">
            <button
              className="btn btn-quiet on-card"
              type="button"
              onClick={() => startCheckin(null)}
            >
              Add optional check-in
            </button>
          </div>
        </Card>

        {withPhotos.length >= 2 ? (
          <div className="btn-row">
            <button
              className="btn btn-quiet"
              type="button"
              onClick={() => setComparing(true)}
            >
              Compare photos
            </button>
          </div>
        ) : null}
        <p className="note">
          Photos stay out of sight until you open the comparison.
        </p>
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

/** The tape and the calipers, under the date. Weight is not here — it is the
 *  row's value. A field never filled simply does not appear: a check-in is
 *  allowed to be partial, and a row of dashes reads like a failure. */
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
  if (entry.biceps_cm !== null)
    parts.push(`biceps ${entry.biceps_cm.toFixed(1)}`);
  if (showBodyfat && entry.bodyfat_pct !== null)
    parts.push(`${entry.bodyfat_pct.toFixed(1)}% fat`);

  return <>{parts.length === 0 ? "nothing measured" : parts.join(" · ")}</>;
}
