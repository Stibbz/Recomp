import { useId, useRef, useState, type FormEvent } from "react";
import { api, explain } from "../api/client";
import type { Goal } from "../api/types";
import { addWeeks, isDay, showDay, today, weeksBetween } from "../lib/dates";
import { RESTORED, useDraft, writeDraft } from "../lib/draft";
import { effective, generate, resolve, type Rung } from "../lib/ladder";
import { WEEKS, WEIGHT, parseNum, problem } from "../lib/number";
import { SUGGESTED_RATE, formatRate, rateColor, rateLabel } from "../lib/rate";
import { useToast } from "./Toast";
import {
  Actions,
  Button,
  Field,
  LinkButton,
  NavBar,
  NumberField,
  Section,
  focusFirstError,
  useEscape,
} from "./ui";

/* One form for both setup and editing. Nothing about a goal is permanent: a start
 * weight typed from memory on day one is exactly the kind of thing that gets
 * corrected in week two, and an app that made it read-only would just be teaching
 * people to start a second goal to fix a typo.
 *
 * Two rules run through the whole thing:
 *
 * 1. Everything is measured in WHOLE WEEKS from the start date. A goal is 42
 *    weeks long, not "until the 5th of July"; checkpoints sit at week 10, 20, 30.
 *    The dates are shown, but they are outputs. This is also what the goal line
 *    wants: §3.5 interpolates over week numbers.
 *
 * 2. Every weight field shows a suggestion as a PLACEHOLDER. An untouched field
 *    commits the suggestion it was showing, so the form can be submitted with no
 *    typing at all and produces exactly the plan it was displaying. */

const DURATIONS = ["14", "28", "42", "52"];
const FALLBACK_START_WEIGHT = 95;

interface Values {
  name: string;
  startDate: string;
  startWeight: string;
  weeks: string;
  targetWeight: string;
  interval: string;
  rungs: Rung[];
}

function start(goal: Goal | null): Values {
  return {
    name: goal?.name ?? "",
    startDate: goal?.start_date ?? today(),
    startWeight: goal ? String(goal.start_weight_kg) : "",
    weeks: goal ? String(weeksBetween(goal.start_date, goal.target_date)) : "42",
    targetWeight: goal ? String(goal.target_weight_kg) : "",
    interval: String(goal?.major_checkpoint_interval_weeks ?? 14),
    rungs: (goal?.checkpoints ?? []).map((c) => ({
      week: String(c.week_number),
      weight: c.target_weight_kg === null ? "" : String(c.target_weight_kg),
      visual: c.visual_goal_text ?? "",
    })),
  };
}

export function GoalForm({
  goal,
  suggestedStart = null,
  onLeave,
  onReload,
}: {
  goal: Goal | null;
  /** What the scale says now, to offer as the start of a new plan. */
  suggestedStart?: number | null;
  onLeave: (reopen?: boolean) => void;
  onReload: () => Promise<unknown> | void;
}) {
  const key = `goal:${goal?.id ?? "new"}`;
  const draft = useDraft<Values>(key, start(goal));
  const v = draft.value;
  const { toast } = useToast();
  const [errors, setErrors] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const formId = useId();

  const set = (patch: Partial<Values>, field?: string) => {
    draft.setValue((now) => ({ ...now, ...patch }));
    if (field && errors[field]) setErrors((e) => ({ ...e, [field]: null }));
  };

  const offered =
    suggestedStart === null
      ? FALLBACK_START_WEIGHT
      : Math.round(suggestedStart * 10) / 10;
  const startWeight = effective(v.startWeight, offered);
  const weeksOk = problem(v.weeks, WEEKS) === null && v.weeks.trim() !== "";
  const weeks = weeksOk ? (parseNum(v.weeks) as number) : 0;
  // Direction of travel comes from the target only once it has been typed; until
  // then the suggestion is a loss, which is what this app is for.
  const typedTarget = parseNum(v.targetWeight);
  const losing =
    typedTarget === null || Number.isNaN(typedTarget) || typedTarget <= startWeight;
  const plan = resolve(startWeight, v.rungs, weeks, v.targetWeight, losing);

  function check(): Record<string, string | null> {
    const found: Record<string, string | null> = {
      startDate: isDay(v.startDate) ? null : "Enter the day the plan starts",
      startWeight: problem(v.startWeight, WEIGHT),
      weeks: weeksOk ? null : (problem(v.weeks, WEEKS) ?? "Enter a number of weeks, such as 42"),
      targetWeight: problem(v.targetWeight, WEIGHT),
    };
    v.rungs.forEach((rung, i) => {
      found[`week${i}`] = weeksOk ? plan.rungs[i].weekProblem : null;
      found[`weight${i}`] = problem(rung.weight, WEIGHT);
    });
    return found;
  }

  const onBlur = (field: string) => () =>
    setErrors((e) => ({ ...e, [field]: check()[field] ?? null }));

  const updateRung = (i: number, patch: Partial<Rung>, field?: string) =>
    set({ rungs: v.rungs.map((r, n) => (n === i ? { ...r, ...patch } : r)) }, field);

  /** Swaps the ladder and offers the old one back. */
  function replaceRungs(rungs: Rung[], message: string) {
    const before = v.rungs;
    set({ rungs });
    setErrors({});
    toast(message, () => draft.setValue((now) => ({ ...now, rungs: before })));
  }

  function makeRungs() {
    const interval = parseNum(v.interval);
    if (interval === null || problem(v.interval, WEEKS) !== null || !weeksOk || interval >= weeks) {
      setErrors((e) => ({
        ...e,
        interval: weeksOk
          ? `Enter a whole number below ${weeks}, such as ${Math.max(1, Math.round(weeks / 3))}`
          : "Fill in the length of the plan first",
      }));
      return;
    }
    const rungs = generate(interval, weeks, v.rungs);
    if (v.rungs.length > 0) replaceRungs(rungs, "Checkpoints redone");
    else set({ rungs });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setFailed(null);
    const found = check();
    setErrors(found);
    if (Object.values(found).some(Boolean)) {
      focusFirstError(form.current);
      return;
    }
    setBusy(true);
    try {
      const interval = parseNum(v.interval);
      const body = {
        name: v.name.trim() || null,
        start_date: v.startDate,
        start_weight_kg: startWeight,
        target_weight_kg: plan.target.weight,
        target_date: addWeeks(v.startDate, weeks),
        major_checkpoint_interval_weeks:
          interval !== null && Number.isInteger(interval) && interval >= 1 && interval <= 104
            ? interval
            : 14,
        // The whole ladder in the same request, so a plan is saved entirely or
        // not at all. An untouched suggestion commits as it was shown.
        checkpoints: v.rungs.map((rung, i) => ({
          week_number: plan.rungs[i].week,
          is_major: true,
          target_weight_kg: plan.rungs[i].weight,
          visual_goal_text: rung.visual.trim() || null,
        })),
      };
      if (goal) await api.patch(`/api/goals/${goal.id}`, body);
      else await api.post("/api/goals", body);
      draft.clear();
      await onReload();
      toast(goal ? "Goal saved" : "Goal started");
      onLeave();
    } catch (err) {
      setBusy(false);
      setFailed(`Could not save the goal. ${explain(err)}`);
    }
  }

  function leave() {
    const kept = draft.dirty ? v : null;
    draft.clear();
    if (kept !== null) {
      toast("Changes discarded", () => {
        writeDraft(key, kept);
        onLeave(true);
      });
    }
    onLeave();
  }

  useEscape(leave);

  return (
    <div className="page page-form">
      <NavBar title={goal ? "Edit goal" : "New goal"} onBack={() => onLeave()} />

      <form id={formId} ref={form} onSubmit={save} noValidate>
        <Section>
          <p className="note">
            A grey weight is a suggestion at {(SUGGESTED_RATE * 100).toFixed(1)}% a
            week. Type over it, or leave it and it is saved as shown. You can change
            all of this later.
          </p>
          {draft.restored ? <p className="note">{RESTORED}</p> : null}
        </Section>

        <Section title="The plan">
          <Field label="Name" optional>
            {(props) => (
              <input
                {...props}
                type="text"
                maxLength={80}
                value={v.name}
                placeholder="Summer cut"
                onChange={(e) => set({ name: e.target.value })}
              />
            )}
          </Field>
          <div className="field-pair">
            <Field label="Start date" error={errors.startDate}>
              {(props) => (
                <input
                  {...props}
                  type="date"
                  value={v.startDate}
                  onChange={(e) => set({ startDate: e.target.value }, "startDate")}
                  onBlur={onBlur("startDate")}
                />
              )}
            </Field>
            <NumberField
              label="Start weight"
              range={WEIGHT}
              value={v.startWeight}
              placeholder={offered.toFixed(1)}
              error={errors.startWeight}
              onChange={(startWeight) => set({ startWeight }, "startWeight")}
              onBlur={onBlur("startWeight")}
            />
          </div>
          <div className="field-pair">
            <NumberField
              label="Length"
              range={WEEKS}
              value={v.weeks}
              error={errors.weeks}
              hint={
                weeksOk && isDay(v.startDate)
                  ? `Ends ${showDay(addWeeks(v.startDate, weeks))}`
                  : undefined
              }
              onChange={(weeks) => set({ weeks }, "weeks")}
              onBlur={onBlur("weeks")}
            />
            <NumberField
              label="Target weight"
              range={WEIGHT}
              value={v.targetWeight}
              placeholder={weeksOk ? plan.target.suggested.toFixed(1) : ""}
              error={errors.targetWeight}
              hint={weeksOk ? <Rate rate={plan.target.rate} /> : undefined}
              onChange={(targetWeight) => set({ targetWeight }, "targetWeight")}
              onBlur={onBlur("targetWeight")}
            />
          </div>
          <div className="chip-row pad" role="group" aria-label="Usual lengths">
            {DURATIONS.map((n) => (
              <button
                key={n}
                type="button"
                className="chip"
                aria-pressed={v.weeks.trim() === n}
                onClick={() => set({ weeks: n }, "weeks")}
              >
                {n} weeks
              </button>
            ))}
          </div>
        </Section>

        <Section title="Checkpoints">
          <p className="note">
            The plan's line runs through these weights, so its pace follows from
            them. Without any it runs straight from start to target.
          </p>
          <div className="field-pair pad">
            <NumberField
              label="One every"
              range={WEEKS}
              value={v.interval}
              error={errors.interval}
              onChange={(interval) => set({ interval }, "interval")}
            />
            <div className="field">
              <span className="field-label" aria-hidden="true">
                &nbsp;
              </span>
              <Button kind="quiet" onClick={makeRungs}>
                {v.rungs.length > 0 ? "Redo checkpoints" : "Set checkpoints"}
              </Button>
            </div>
          </div>

          {v.rungs.map((rung, i) => {
            const at = plan.rungs[i];
            const placed = weeksOk && at.weekProblem === null;
            return (
              <div className="rung" key={i} role="group" aria-label={`Checkpoint ${i + 1}`}>
                <div className="field-pair">
                  <NumberField
                    label="Week"
                    range={{ ...WEEKS, unit: "" }}
                    value={rung.week}
                    error={errors[`week${i}`]}
                    hint={
                      placed && isDay(v.startDate)
                        ? showDay(addWeeks(v.startDate, at.week))
                        : undefined
                    }
                    onChange={(week) => updateRung(i, { week }, `week${i}`)}
                    onBlur={onBlur(`week${i}`)}
                  />
                  <NumberField
                    label="Weight"
                    range={WEIGHT}
                    value={rung.weight}
                    placeholder={placed ? at.suggested.toFixed(1) : ""}
                    error={errors[`weight${i}`]}
                    hint={placed ? <Rate rate={at.rate} /> : undefined}
                    onChange={(weight) => updateRung(i, { weight }, `weight${i}`)}
                    onBlur={onBlur(`weight${i}`)}
                  />
                </div>
                <Field label="How it should feel" optional>
                  {(props) => (
                    <input
                      {...props}
                      type="text"
                      maxLength={400}
                      value={rung.visual}
                      onChange={(e) => updateRung(i, { visual: e.target.value })}
                    />
                  )}
                </Field>
                <div className="rung-end">
                  <LinkButton
                    label={`Delete the week ${rung.week || i + 1} checkpoint`}
                    onClick={() =>
                      replaceRungs(
                        v.rungs.filter((_, n) => n !== i),
                        "Checkpoint deleted",
                      )
                    }
                  >
                    Delete checkpoint
                  </LinkButton>
                </div>
              </div>
            );
          })}
        </Section>
      </form>

      <Actions form status={failed}>
        <Button kind="quiet" onClick={leave} disabled={busy}>
          Cancel
        </Button>
        <Button form={formId} busy={busy}>
          {goal ? "Save goal" : "Start goal"}
        </Button>
      </Actions>
    </div>
  );
}

/** The nudge: colour moves from grey through green in the durable 0.3-0.5% band
 *  and on to amber, and the words say the same for anyone it does not reach. */
function Rate({ rate }: { rate: number | null }) {
  if (rate === null || !Number.isFinite(rate)) return null;
  return (
    <span className="num">
      <span className="rate" style={{ color: rateColor(rate) }}>
        {formatRate(rate)}
      </span>
      <span className="rate-label">, {rateLabel(rate)}</span>
    </span>
  );
}
