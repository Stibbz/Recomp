import { useState } from "react";
import { api } from "../api/client";
import type { Goal, Summary } from "../api/types";
import { GoalForm } from "../components/GoalForm";
import { Card, Empty, NavBar, Row, Section, fmt } from "../components/ui";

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
          <p className="confirm-title">Reset this goal?</p>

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
  onSettings,
  onReload,
}: {
  goal: Goal | null;
  summary: Summary | null;
  onSettings: () => void;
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

  return (
    <>
      <NavBar
        title="Goal"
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
          <Section>
            <Card>
              <Row label="Started" value={fmt.date(goal.start_date)} />
              <Row label="Start weight" value={fmt.kg(goal.start_weight_kg)} />
              <Row label="Target" value={fmt.kg(goal.target_weight_kg)} />
              <Row label="Target date" value={fmt.date(goal.target_date)} />
              {summary !== null && summary.current_week !== null ? (
                <Row
                  label="Now"
                  sub={
                    summary.current_week < 0
                      ? `Starts ${fmt.date(goal.start_date)}`
                      : summary.pace_text
                  }
                  value={
                    summary.current_week < 0
                      ? "Not started"
                      : `Week ${summary.current_week}`
                  }
                />
              ) : null}
            </Card>
          </Section>

          <Section title="Checkpoints">
            <Card>
              {goal.checkpoints.length === 0 ? (
                <Empty title="No checkpoints">
                  Without them the line runs straight from start to target. Add
                  a few and it bends to follow the targets you actually set.
                </Empty>
              ) : (
                (summary?.checkpoints ?? []).map((c) => (
                  <Row
                    key={c.checkpoint.id}
                    label={`Week ${c.checkpoint.week_number}`}
                    sub={
                      c.checkpoint.visual_goal_text ??
                      (c.is_past
                        ? `Trend was ${fmt.kg(c.trend_at_week)}`
                        : fmt.date(c.date))
                    }
                    value={
                      <>
                        {fmt.kg(c.target_weight_kg)}
                        {c.reached === true ? (
                          <span className="row-sub">reached</span>
                        ) : null}
                      </>
                    }
                  />
                ))
              )}
            </Card>
            {goal.segments.length > 1 ? (
              <p className="note">
                {goal.segments
                  .map((s) => `${(s.weekly_rate * 100).toFixed(2)}%`)
                  .join(" → ")}{" "}
                a week — the taper your checkpoints imply, not a rate anyone
                typed in.
              </p>
            ) : null}
          </Section>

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
