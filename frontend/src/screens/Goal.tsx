import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { Checkin, Goal, Summary, Trend } from "../api/types";
import { PlanChart } from "../components/charts/PlanChart";
import { GoalForm } from "../components/GoalForm";
import { isOwed, nextAction, periodText, whenText } from "../lib/checkin";
import {
  Banner,
  Card,
  Empty,
  InfoButton,
  NavBar,
  Row,
  Section,
  fmt,
} from "../components/ui";

const WEEK_MS = 7 * 86_400_000;

/** The goal's length in whole weeks. Everything about a plan is counted in
 *  weeks from the start date (§3.5), so the target's row is numbered like a
 *  checkpoint's rather than dated like a calendar entry. */
function weeksBetween(start: string, end: string): number {
  return Math.round(
    (Date.parse(end + "T00:00:00") - Date.parse(start + "T00:00:00")) / WEEK_MS,
  );
}

/* Resetting is destructive to the plan and to nothing else, and the panel has
 * to make that difference obvious -- "start over" is frightening precisely
 * because it sounds like it might take the measurements with it. It does not,
 * which is why the same start date rebuilds the same line. */
function ResetConfirm({
  goal,
  busy,
  onCancel,
  onConfirm,
}: {
  goal: Goal;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <>
      <Card>
        <div className="pad">
          <p className="confirm-title">
            Reset {goal.name ? `“${goal.name}”` : "this goal"}?
          </p>

          <p className="confirm-heading">What goes</p>
          <ul className="confirm-list">
            <li>
              The plan itself — started {fmt.date(goal.start_date)} at{" "}
              {fmt.kg(goal.start_weight_kg)}, targeting{" "}
              {fmt.kg(goal.target_weight_kg)} by {fmt.date(goal.target_date)}.
            </li>
            <li>
              {goal.checkpoints.length === 0
                ? "No checkpoints are set."
                : `All ${goal.checkpoints.length} checkpoints and their targets.`}
            </li>
          </ul>

          <p className="confirm-heading">What stays, untouched</p>
          <ul className="confirm-list">
            <li>Every weigh-in and every calorie entry.</li>
            <li>Which values you've switched off on the Data tab.</li>
            <li>Your phone sync tokens and settings.</li>
          </ul>

          <p className="confirm-heading">Afterwards</p>
          <ul className="confirm-list">
            <li>
              This tab returns to a blank slate, ready for a new goal.
            </li>
            <li>
              Progress keeps its weight trend but loses the goal line and the
              pace figures until you set a new goal.
            </li>
            <li>
              TDEE carries on unaffected — it reads your logs, not your plan.
            </li>
            <li>
              Entering {fmt.date(goal.start_date)} and{" "}
              {fmt.kg(goal.start_weight_kg)} again rebuilds exactly the line you
              have now. Nothing it is drawn from was ever stored.
            </li>
          </ul>
        </div>
      </Card>

      <div className="btn-row">
        <button
          className="btn btn-quiet"
          type="button"
          onClick={onCancel}
          disabled={busy}
        >
          Keep it
        </button>
        <button
          className="btn btn-danger"
          type="button"
          onClick={onConfirm}
          disabled={busy}
        >
          {busy ? "Resetting…" : "Reset goal"}
        </button>
      </div>
    </>
  );
}

export function GoalScreen({
  goal,
  summary,
  trend,
  leading,
  onSettings,
  onCheckin,
  onReload,
}: {
  goal: Goal | null;
  summary: Summary | null;
  trend: Trend | null;
  leading?: ReactNode;
  onSettings: () => void;
  /** Opens the check-in form on Progress, prefilled from the anchor. */
  onCheckin: (checkin: Checkin) => void;
  onReload: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  async function reset() {
    if (goal === null) return;
    setBusy(true);
    try {
      await api.delete(`/api/goals/${goal.id}`);
      setConfirming(false);
      onReload();
    } finally {
      setBusy(false);
    }
  }

  if (editing) {
    return (
      <GoalForm
        goal={goal}
        onCancel={() => setEditing(false)}
        onDone={() => {
          setEditing(false);
          onReload();
        }}
      />
    );
  }

  const checkins = summary?.checkins ?? [];
  const owed = nextAction(checkins);
  // The goal line the Progress chart draws, reused rather than re-derived.
  const planPoints = (trend?.points ?? []).filter((p) => p.goal !== null);

  return (
    <>
      <NavBar
        title="Goal"
        leading={leading}
        action={
          <button
            type="button"
            className="nav-action"
            onClick={onSettings}
            aria-label="Settings"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="12" r="3.2" stroke="currentColor" strokeWidth="1.7" />
              <path
                d="M12 2.8v2.4M12 18.8v2.4M21.2 12h-2.4M5.2 12H2.8M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7M18.5 18.5l-1.7-1.7M7.2 7.2 5.5 5.5"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinecap="round"
              />
            </svg>
          </button>
        }
      />

      {goal === null ? (
        <>
          <Section>
            <Card>
              <Empty title="No goal yet">
                A goal is a start weight and date, a target, and the checkpoints
                in between. The chart draws its line through your own
                checkpoints rather than a fixed weekly rate, so the targets you
                set are the ones it holds you to.
              </Empty>
            </Card>
          </Section>
          <Section>
            <button className="btn" type="button" onClick={() => setEditing(true)}>
              Set a goal
            </button>
          </Section>
        </>
      ) : (
        <>
          {owed !== null ? (
            <Banner urgent>
              <strong>
                {owed.label} check-in {whenText(owed)}.
              </strong>{" "}
              Measurements and photos at {fmt.date(owed.date)} are what turn a
              line on a chart into something you can actually see.{" "}
              <button
                type="button"
                className="link"
                onClick={() => onCheckin(owed)}
              >
                Do it now
              </button>
            </Banner>
          ) : null}

          {/* One ladder, read top to bottom: where it started, every rung, then
              where it ends. The target is the last checkpoint in everything but
              name, so it is drawn as one rather than filed under a heading of
              its own.
              Each rung is also a mandatory check-in, so each carries its own
              state — the plan and the evidence for it are the same list. */}
          <Section>
            <Card>
              <p className="card-title">{goal.name ?? "Your plan"}</p>
              {checkins.length > 0 ? (
                checkins.map((c) => (
                  <CheckinRow
                    key={`${c.kind}-${c.week}`}
                    checkin={c}
                    visual={visualFor(c, summary)}
                    onCheckin={onCheckin}
                  />
                ))
              ) : (
                <>
                  <Row
                    label="Start"
                    sub={fmt.date(goal.start_date)}
                    value={fmt.kg(goal.start_weight_kg)}
                  />
                  <Row
                    label={`Week ${weeksBetween(goal.start_date, goal.target_date)}`}
                    sub={`Target · ${fmt.date(goal.target_date)}`}
                    value={fmt.kg(goal.target_weight_kg)}
                  />
                </>
              )}
            </Card>
            {goal.segments.length > 1 ? (
              <p className="note">
                {goal.segments
                  .map((s) => `${(s.weekly_rate * 100).toFixed(2)}%`)
                  .join(" → ")}{" "}
                a week — the share of your bodyweight each leg gives up. It is
                the taper your checkpoints imply, not a rate anyone typed in.
              </p>
            ) : null}
            {goal.checkpoints.length === 0 ? (
              <p className="note">
                No checkpoints yet, so the line runs straight from start to
                target. Add a few and it bends to follow the weights you
                actually set.
              </p>
            ) : null}
          </Section>

          {planPoints.length >= 2 ? (
            <Section
              title="The shape of it"
              action={
                <InfoButton label="About mandatory check-ins">
                  <p>
                    <strong>
                      Every dot is a check-in the plan asks you to make.
                    </strong>{" "}
                    The start, each checkpoint and the target: weigh in, measure,
                    and take the three photos on that date.
                  </p>
                  <p>
                    They are dated rather than optional because a week only
                    happens once. A photo taken six weeks late is a photo of a
                    different body, and the comparison you wanted is gone. The
                    weight is filled in from your weigh-ins — the tape and the
                    camera are the part only you can do.
                  </p>
                  <p>
                    Each one reports on the whole stretch since the last one, not
                    on the week it lands in.
                  </p>
                </InfoButton>
              }
            >
              <Card>
                <PlanChart points={planPoints} checkins={checkins} />
                <p className="note" style={{ paddingBottom: 14 }}>
                  Start, {goal.checkpoints.length}{" "}
                  {goal.checkpoints.length === 1 ? "checkpoint" : "checkpoints"},
                  target. Green dots are check-ins you have already made.
                </p>
              </Card>
            </Section>
          ) : null}

          {summary !== null && summary.current_week !== null ? (
            <Section title="Where you are">
              <Card>
                <Row
                  label={
                    summary.current_week < 0
                      ? "Not started"
                      : `Week ${summary.current_week}`
                  }
                  sub={
                    summary.current_week < 0
                      ? `Starts ${fmt.date(goal.start_date)}`
                      : summary.pace_text
                  }
                  value={fmt.kg(summary.trend_now)}
                />
              </Card>
            </Section>
          ) : null}

          {summary && summary.notes.length > 0 ? (
            <Section title="Notes">
              <Card>
                {summary.notes.map((n) => (
                  <Row key={n.date} label={n.text} sub={fmt.date(n.date)} />
                ))}
              </Card>
            </Section>
          ) : null}

          <Section>
            <button
              className="btn btn-quiet"
              type="button"
              onClick={() => setEditing(true)}
            >
              Edit goal
            </button>
          </Section>

          <Section title="Start over">
            {confirming ? (
              <ResetConfirm
                goal={goal}
                busy={busy}
                onCancel={() => setConfirming(false)}
                onConfirm={reset}
              />
            ) : (
              <>
                <button
                  className="btn btn-danger"
                  type="button"
                  onClick={() => setConfirming(true)}
                >
                  Reset goal
                </button>
                <p className="note">
                  Clears the plan and leaves every weigh-in and calorie entry
                  exactly as it is.
                </p>
              </>
            )}
          </Section>
        </>
      )}
    </>
  );
}

/** The checkpoint's own words for how this week should feel, when it has any.
 *  Lives on the checkpoint rather than the check-in, so it is looked up here
 *  rather than carried through the schedule. */
function visualFor(checkin: Checkin, summary: Summary | null): string | null {
  if (checkin.checkpoint_id === null) return null;
  const match = (summary?.checkpoints ?? []).find(
    (c) => c.checkpoint.id === checkin.checkpoint_id,
  );
  return match?.checkpoint.visual_goal_text ?? null;
}

/* A rung of the plan and the check-in it demands, in one row.
 *
 * Owed rungs are tappable and say so; the rest are the plan being read rather
 * than acted on. The planned weight stays the row's value throughout — that is
 * what the rung IS — while the check-in's state rides in the sub-line, so
 * scanning the column still reads as a ladder of weights. */
function CheckinRow({
  checkin,
  visual,
  onCheckin,
}: {
  checkin: Checkin;
  visual: string | null;
  onCheckin: (checkin: Checkin) => void;
}) {
  const sub = (
    <>
      <span className={`dot dot-${checkin.status}`} aria-hidden="true" />
      <span className={`checkin-${checkin.status}`}>
        {checkin.status === "done"
          ? `checked in${checkin.photos > 0 ? ` · ${checkin.photos} ${checkin.photos === 1 ? "photo" : "photos"}` : ""}`
          : `check-in ${whenText(checkin)}`}
      </span>
      {" · "}
      {fmt.date(checkin.date)}
      {visual ? ` · ${visual}` : ""}
    </>
  );

  const value = (
    <>
      {fmt.kg(checkin.target_weight_kg)}
      {checkin.status === "done" && checkin.measured_weight_kg !== null ? (
        <span className="row-sub">
          was {fmt.kg(checkin.measured_weight_kg)}
        </span>
      ) : null}
    </>
  );

  if (!isOwed(checkin)) {
    return <Row label={checkin.label} sub={sub} value={value} />;
  }

  return (
    <button
      type="button"
      className="row row-tappable"
      onClick={() => onCheckin(checkin)}
    >
      <span className="row-label">
        {checkin.label}
        <span className="row-sub">{sub}</span>
        <span className="row-sub">Covers {periodText(checkin)}</span>
      </span>
      <span className="row-value num">{value}</span>
    </button>
  );
}
