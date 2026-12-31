import { useState } from "react";
import { api, explain } from "../api/client";
import type { Checkin, Goal, Summary, Trend } from "../api/types";
import { PlanChart } from "../components/charts/PlanChart";
import { useToast } from "../components/Toast";
import {
  Actions,
  Banner,
  Button,
  Card,
  Confirm,
  Empty,
  InfoButton,
  NavBar,
  Row,
  Section,
  fmt,
  plural,
} from "../components/ui";
import { isOwed, nextAction, periodText, planKey, whenText } from "../lib/checkin";
import { navigate } from "../lib/route";

export function GoalScreen({
  goal,
  summary,
  trend,
  onSettings,
  onReload,
}: {
  goal: Goal | null;
  summary: Summary;
  trend: Trend;
  onSettings: () => void;
  onReload: () => Promise<unknown> | void;
}) {
  const { toast } = useToast();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function reset(id: number) {
    setBusy(true);
    setFailed(null);
    try {
      await api.delete(`/api/goals/${id}`);
      await onReload();
      setConfirming(false);
      toast("Goal reset");
    } catch (err) {
      setFailed(`Could not reset the goal. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  }

  if (goal === null) {
    return (
      <div className="page">
        <NavBar title="Goal" onSettings={onSettings} />
        <Empty title="No goal yet">
          A goal is a start weight and date, a target, and the checkpoints in
          between. The line is drawn through your own checkpoints rather than at a
          fixed weekly rate, so the targets you set are the ones it holds you to.
        </Empty>
        <Actions>
          <Button onClick={() => navigate("#/goal/edit")}>Set a goal</Button>
        </Actions>
      </div>
    );
  }

  const owed = nextAction(summary.checkins);
  // The goal line the Progress chart draws, reused rather than re-derived.
  const planPoints = trend.points.filter((p) => p.goal !== null);
  const open = (c: Checkin) => navigate(`#/check-in?plan=${planKey(c)}`);

  return (
    <div className="page">
      <NavBar title="Goal" onSettings={onSettings} />

      <div className="columns">
        <div>
          {owed !== null ? (
            <Banner
              urgent
              actions={
                <button
                  type="button"
                  className="link link-line"
                  onClick={() => open(owed)}
                >
                  {`Do ${owed.label.toLowerCase()} check-in`}
                </button>
              }
            >
              <strong>
                {owed.label} check-in {whenText(owed)}.
              </strong>{" "}
              Measurements and photos turn a line on a chart into something you can
              actually see.
            </Banner>
          ) : null}

          {/* One ladder, read top to bottom: where it started, every rung, then
              where it ends. Each rung is also a mandatory check-in, so each
              carries its own state: the plan and the evidence for it are the same
              list. */}
          <Section>
            <p className="card-title">{goal.name ?? "Your plan"}</p>
            {summary.checkins.map((c) => (
              <CheckinRow
                key={planKey(c)}
                checkin={c}
                visual={visualFor(c, summary)}
                onCheckin={open}
              />
            ))}
            {goal.segments.length > 1 ? (
              <p className="note num">
                Between checkpoints that is{" "}
                {goal.segments
                  .map((s) => `${Math.abs(s.weekly_rate * 100).toFixed(2)}%`)
                  .join(", then ")}{" "}
                of your bodyweight a week. It follows from the weights you set; no
                rate is stored.
              </p>
            ) : null}
            {goal.checkpoints.length === 0 ? (
              <p className="note">
                No checkpoints yet, so the line runs straight from start to target.
                Add a few under Edit goal and it follows the weights you set.
              </p>
            ) : null}
          </Section>
        </div>

        <div>
          {summary.current_week !== null ? (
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

          {planPoints.length >= 2 ? (
            <Section
              title="The shape of it"
              action={
                <InfoButton label="About the check-ins in a plan">
                  <p>
                    <strong>Every dot is a check-in the plan asks for.</strong>{" "}
                    The start, each checkpoint and the target: weigh in, measure,
                    and take the three photos on that date.
                  </p>
                  <p>
                    They have a date because a week only happens once. A photo taken
                    six weeks late is a photo of a different body. The weight is
                    filled in from your weigh-ins; the tape and the camera are up to
                    you.
                  </p>
                </InfoButton>
              }
            >
              <PlanChart points={planPoints} checkins={summary.checkins} />
              <p className="note">
                A filled dot is a check-in you made. A hollow one is still to come.
              </p>
            </Section>
          ) : null}

          {summary.notes.length > 0 ? (
            <Section title="Notes">
              {summary.notes.map((n) => (
                <Row key={n.date} label={n.text} sub={fmt.date(n.date)} />
              ))}
            </Section>
          ) : null}
        </div>
      </div>

      <Actions
        extra={
          <Button kind="bare" onClick={() => setConfirming(true)}>
            Reset goal
          </Button>
        }
      >
        <Button onClick={() => navigate("#/goal/edit")}>Edit goal</Button>
      </Actions>

      {confirming ? (
        <Confirm
          title={`Reset ${goal.name ? `"${goal.name}"` : "this goal"}?`}
          action="Reset goal"
          busy={busy}
          error={failed}
          onCancel={() => {
            setConfirming(false);
            setFailed(null);
          }}
          onConfirm={() => void reset(goal.id)}
        >
          <p>
            This deletes the plan
            {goal.checkpoints.length > 0
              ? ` and its ${plural(goal.checkpoints.length, "checkpoint")}`
              : ""}
            : {fmt.kg(goal.start_weight_kg)} on {fmt.date(goal.start_date)} to{" "}
            {fmt.kg(goal.target_weight_kg)} on {fmt.date(goal.target_date)}. It
            cannot be undone.
          </p>
          <p>
            Your weigh-ins, calories, check-ins and photos all stay, and TDEE does
            not change.
          </p>
        </Confirm>
      ) : null}
    </div>
  );
}

/** The checkpoint's own words for how this week should feel, when it has any. */
function visualFor(checkin: Checkin, summary: Summary): string | null {
  if (checkin.checkpoint_id === null) return null;
  return (
    summary.checkpoints.find((c) => c.checkpoint.id === checkin.checkpoint_id)
      ?.checkpoint.visual_goal_text ?? null
  );
}

/* A rung of the plan and the check-in it asks for, in one row.
 *
 * Owed rungs open the form, made ones open what was recorded, and the rest are
 * the plan being read. The planned weight stays the row's value throughout, so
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
  const done = checkin.status === "done";
  const label = (
    <>
      <span className={`mark mark-${checkin.status}`} aria-hidden="true" />
      {checkin.label}
      <span className="row-sub">
        {fmt.date(checkin.date)}
        {", "}
        <span className={`checkin-${checkin.status}`}>
          {done
            ? `checked in${checkin.photos > 0 ? ` with ${plural(checkin.photos, "photo")}` : ""}`
            : `check-in ${whenText(checkin)}`}
        </span>
      </span>
      {isOwed(checkin) ? (
        <span className="row-sub">Covers {periodText(checkin)}</span>
      ) : null}
      {visual ? <span className="row-sub">{visual}</span> : null}
    </>
  );
  const value = (
    <>
      {fmt.kg(checkin.target_weight_kg)}
      {done && checkin.measured_weight_kg !== null ? (
        <span className="row-sub">was {fmt.kg(checkin.measured_weight_kg)}</span>
      ) : null}
    </>
  );

  const open = isOwed(checkin)
    ? () => onCheckin(checkin)
    : done && checkin.entry_id !== null
      ? () => navigate(`#/check-in/${checkin.entry_id}`)
      : null;
  if (open === null) return <Row label={label} value={value} />;

  return (
    <button type="button" className="row row-tappable" onClick={open}>
      <span className="row-label">{label}</span>
      <span className="row-value num">{value}</span>
    </button>
  );
}
