import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { Checkpoint, Goal } from "../api/types";
import {
  SUGGESTED_RATE,
  formatRate,
  project,
  rateColor,
  rateLabel,
  weeklyRate,
} from "../lib/rate";
import { Card, NavBar, Section } from "./ui";

/* One form for both setup and editing. Nothing about a goal is permanent — a
 * start weight typed from memory on day one is exactly the kind of thing that
 * gets corrected in week two, and an app that made it read-only would just be
 * teaching people to start a second goal to fix a typo.
 *
 * Two rules run through the whole thing:
 *
 * 1. Everything is measured in WHOLE WEEKS from the start date. A goal is 42
 *    weeks long, not "until the 5th of July"; checkpoints sit at week 10, 20,
 *    30. The dates are shown, but they are outputs. This is also what the goal
 *    line wants — §3.5 interpolates over week numbers, so a calendar-first form
 *    would only be converting back and forth.
 *
 * 2. Every weight field shows a suggestion as a PLACEHOLDER, the way a search
 *    box shows "Search…". It vanishes the moment you type. An untouched field
 *    commits the suggestion it was showing, so the form can be submitted with
 *    no typing at all and produces exactly the plan it was displaying. */

interface Row {
  id: number | null;
  week: string;
  weight: string;
  visual: string;
}

const DAY = 86_400_000;
const DURATIONS = [14, 28, 42, 52];
const DEFAULT_DURATION = 42;
const DEFAULT_START_WEIGHT = 95;
const DEFAULT_INTERVAL = 14;

function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function addWeeks(start: string, weeks: number): string {
  return iso(new Date(Date.parse(start + "T00:00:00") + weeks * 7 * DAY));
}

function weeksBetween(start: string, end: string): number {
  return Math.round(
    (Date.parse(end + "T00:00:00") - Date.parse(start + "T00:00:00")) / (7 * DAY),
  );
}

function showDate(day: string): string {
  return new Date(day + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function toRow(c: Checkpoint): Row {
  return {
    id: c.id,
    week: String(c.week_number),
    weight: c.target_weight_kg === null ? "" : String(c.target_weight_kg),
    visual: c.visual_goal_text ?? "",
  };
}

/** A typed value if there is one, otherwise the suggestion that was on screen.
 *  The whole placeholder scheme rests on these two never disagreeing. */
function effective(typed: string, suggested: number): number {
  const value = Number(typed);
  return typed.trim() !== "" && Number.isFinite(value) ? value : suggested;
}

interface Anchor {
  week: number;
  weight: number;
  /** Rate from the anchor before this one — what the row's chip reports. */
  rate: number | null;
}

/** Walks the ladder in week order, resolving each row against the anchor above
 *  it. Suggestions cascade: edit week 20 and every later suggestion re-derives
 *  from the number you actually typed, rather than staying pinned to a line
 *  drawn from the start weight that no longer describes the plan. */
function ladder(
  startWeight: number,
  rows: Row[],
  finalWeek: number,
  targetTyped: string,
  losing: boolean,
): { rows: (Anchor & { suggested: number })[]; target: Anchor & { suggested: number } } {
  let prevWeek = 0;
  let prevWeight = startWeight;

  const ordered = [...rows]
    .map((row, index) => ({ row, index }))
    .sort((a, b) => Number(a.row.week) - Number(b.row.week));

  const resolved = new Map<number, Anchor & { suggested: number }>();

  for (const { row, index } of ordered) {
    const week = Number(row.week);
    if (!Number.isFinite(week) || week <= prevWeek || week >= finalWeek) {
      resolved.set(index, { week, weight: NaN, rate: null, suggested: NaN });
      continue;
    }
    const suggested = round(project(prevWeight, week - prevWeek, SUGGESTED_RATE, losing));
    const weight = effective(row.weight, suggested);
    resolved.set(index, {
      week,
      weight,
      suggested,
      rate: weeklyRate(prevWeight, weight, week - prevWeek),
    });
    prevWeek = week;
    prevWeight = weight;
  }

  const targetSuggested = round(
    project(prevWeight, finalWeek - prevWeek, SUGGESTED_RATE, losing),
  );
  const targetWeight = effective(targetTyped, targetSuggested);

  return {
    rows: rows.map((_, i) => resolved.get(i) as Anchor & { suggested: number }),
    target: {
      week: finalWeek,
      weight: targetWeight,
      suggested: targetSuggested,
      rate: weeklyRate(prevWeight, targetWeight, finalWeek - prevWeek),
    },
  };
}

function round(kg: number): number {
  return Math.round(kg * 10) / 10;
}

export function GoalForm({
  goal,
  onDone,
  onCancel,
}: {
  goal: Goal | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(goal?.name ?? "");
  const [startDate, setStartDate] = useState(goal?.start_date ?? iso(new Date()));
  const [startWeight, setStartWeight] = useState(
    goal ? String(goal.start_weight_kg) : "",
  );
  const [weeks, setWeeks] = useState(
    goal ? weeksBetween(goal.start_date, goal.target_date) : DEFAULT_DURATION,
  );
  const [targetWeight, setTargetWeight] = useState(
    goal ? String(goal.target_weight_kg) : "",
  );
  const [rows, setRows] = useState<Row[]>(goal ? goal.checkpoints.map(toRow) : []);
  const [interval, setInterval] = useState(
    goal?.major_checkpoint_interval_weeks ?? DEFAULT_INTERVAL,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = effective(startWeight, DEFAULT_START_WEIGHT);
  // Direction of travel comes from the target only once it has been typed;
  // until then the suggestion is a loss, which is what this app is for.
  const losing = targetWeight.trim() === "" ? true : Number(targetWeight) <= start;
  const plan = ladder(start, rows, weeks, targetWeight, losing);
  const durations = [...new Set([...DURATIONS, weeks])].sort((a, b) => a - b);

  function update(index: number, patch: Partial<Row>) {
    setRows((current) =>
      current.map((row, i) => (i === index ? { ...row, ...patch } : row)),
    );
  }

  function generate() {
    const next: Row[] = [];
    for (let week = interval; week < weeks; week += interval) {
      const existing = rows.find((r) => Number(r.week) === week);
      next.push(existing ?? { id: null, week: String(week), weight: "", visual: "" });
    }
    setRows(next);
  }

  async function save() {
    setError(null);

    if (!Number.isFinite(start) || start <= 0) {
      setError("A start weight is needed.");
      return;
    }

    const kept = rows
      .map((row, i) => ({ row, resolved: plan.rows[i] }))
      .filter(({ row }) => row.week.trim() !== "");

    if (kept.some(({ resolved }) => !Number.isFinite(resolved.weight))) {
      setError(
        `Checkpoint weeks have to be whole numbers between 1 and ${weeks - 1}, and each one later than the last.`,
      );
      return;
    }

    setBusy(true);
    try {
      const body = {
        name: name.trim() === "" ? null : name.trim(),
        start_date: startDate,
        start_weight_kg: start,
        target_weight_kg: plan.target.weight,
        target_date: addWeeks(startDate, weeks),
        major_checkpoint_interval_weeks: interval,
      };
      const saved = goal
        ? await api.patch<Goal>(`/api/goals/${goal.id}`, body)
        : await api.post<Goal>("/api/goals", body);

      const removed = (goal?.checkpoints ?? []).filter(
        (c) => !kept.some(({ row }) => row.id === c.id),
      );
      for (const c of removed) {
        await api.delete(`/api/checkpoints/${c.id}`);
      }

      if (kept.length > 0) {
        await api.post(
          `/api/goals/${saved.id}/checkpoints`,
          kept.map(({ row, resolved }) => ({
            week_number: resolved.week,
            is_major: true,
            // The suggestion commits when the field was never touched: what the
            // form showed is what gets saved.
            target_weight_kg: resolved.weight,
            visual_goal_text: row.visual.trim() === "" ? null : row.visual.trim(),
          })),
        );
      }

      onDone();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? "The server rejected that — check the weights and week numbers."
          : "Could not save. Try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <NavBar
        title={goal ? "Edit goal" : "New goal"}
        action={
          <button type="button" className="nav-action" onClick={onCancel}>
            Cancel
          </button>
        }
      />

      {/* Named first, and asked for before anything numeric: a plan you have
          called something is a plan you have decided to have. */}
      <Section title="Call it something">
        <Card>
          <Field label="Name">
            <input
              type="text"
              value={name}
              maxLength={80}
              placeholder="Summer cut"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
        </Card>
        <p className="note">
          Optional, and editable later. It is what the Goal tab calls this plan.
        </p>
      </Section>

      <Section title="The plan">
        <Card>
          <Field label="Start date">
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </Field>
          <Field label="Start weight" unit="kg">
            <input
              type="number"
              inputMode="decimal"
              step="0.1"
              value={startWeight}
              placeholder={String(DEFAULT_START_WEIGHT.toFixed(1))}
              onChange={(e) => setStartWeight(e.target.value)}
            />
          </Field>
        </Card>
      </Section>

      <Section title="How long">
        <div className="chip-row">
          {durations.map((n) => (
            <button
              key={n}
              type="button"
              className="chip"
              aria-pressed={weeks === n}
              onClick={() => setWeeks(n)}
            >
              {n} weeks
            </button>
          ))}
        </div>
        <p className="note">Ends {showDate(addWeeks(startDate, weeks))}.</p>
      </Section>

      <Section title="Target">
        <Card>
          <Field label={`Week ${weeks}`} unit="kg" rate={plan.target.rate}>
            <input
              type="number"
              inputMode="decimal"
              step="0.1"
              value={targetWeight}
              placeholder={plan.target.suggested.toFixed(1)}
              onChange={(e) => setTargetWeight(e.target.value)}
            />
          </Field>
        </Card>
        <p className="note">
          Every weight here is a suggestion at {(SUGGESTED_RATE * 100).toFixed(1)}% a
          week until you type over it — and a suggestion you leave alone is the one
          that gets saved.
        </p>
      </Section>

      <Section title="Checkpoints">
        <Card>
          <Field label="Every" unit="weeks">
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={weeks - 1}
              value={interval}
              onChange={(e) => setInterval(Number(e.target.value))}
            />
          </Field>
          <div className="pad">
            <button className="btn btn-quiet" type="button" onClick={generate}>
              {rows.length > 0 ? "Redo the ladder" : "Set checkpoints"}
            </button>
          </div>
        </Card>

        {rows.length > 0 ? (
          <Card>
            {rows.map((row, i) => (
              <div className="row row-form" key={i}>
                <div className="field-grid">
                  <label>
                    <span>Week</span>
                    <input
                      type="number"
                      inputMode="numeric"
                      min={1}
                      max={weeks - 1}
                      value={row.week}
                      onChange={(e) => update(i, { week: e.target.value })}
                    />
                  </label>
                  <label>
                    <span>Target kg</span>
                    <input
                      type="number"
                      inputMode="decimal"
                      step="0.1"
                      value={row.weight}
                      placeholder={
                        Number.isFinite(plan.rows[i]?.suggested)
                          ? plan.rows[i].suggested.toFixed(1)
                          : ""
                      }
                      onChange={(e) => update(i, { weight: e.target.value })}
                    />
                  </label>
                  <button
                    type="button"
                    className="nav-action"
                    onClick={() => setRows(rows.filter((_, n) => n !== i))}
                    aria-label={`Remove the week ${row.week || i + 1} checkpoint`}
                  >
                    Remove
                  </button>
                </div>
                <div className="row-meta">
                  <Rate rate={plan.rows[i]?.rate ?? null} />
                  <span className="row-sub">
                    {Number.isFinite(Number(row.week))
                      ? showDate(addWeeks(startDate, Number(row.week)))
                      : ""}
                  </span>
                </div>
                <input
                  type="text"
                  value={row.visual}
                  placeholder="How it should feel — optional"
                  onChange={(e) => update(i, { visual: e.target.value })}
                />
              </div>
            ))}
          </Card>
        ) : null}

        <p className="note">
          Checkpoints are what the line is drawn through: the rate is worked out
          from them, not the other way round. Without any, the line runs straight
          from start to target.
        </p>
      </Section>

      {error ? (
        <Section>
          <p className="note">{error}</p>
        </Section>
      ) : null}

      <Section>
        <button className="btn" type="button" onClick={save} disabled={busy}>
          {busy ? "Saving…" : goal ? "Save changes" : "Start this goal"}
        </button>
        {goal === null ? (
          <p className="note">Everything here stays editable afterwards.</p>
        ) : null}
      </Section>
    </>
  );
}

/** The nudge (§8.1's discipline, one saturated colour at a time): colour moves
 *  from grey through green in the durable 0.3–0.5% band and on to amber, and
 *  the words say the same thing for anyone the colour does not reach. */
function Rate({ rate }: { rate: number | null }) {
  if (rate === null) return <span className="rate" />;
  return (
    <span className="rate num" style={{ color: rateColor(rate) }}>
      {formatRate(rate)}
      <span className="rate-label">{rateLabel(rate)}</span>
    </span>
  );
}

function Field({
  label,
  unit,
  rate,
  children,
}: {
  label: string;
  unit?: string;
  rate?: number | null;
  children: React.ReactNode;
}) {
  return (
    <label className="row row-field">
      <span className="row-label">
        {label}
        {rate !== undefined ? (
          <span className="row-sub">
            <Rate rate={rate} />
          </span>
        ) : null}
      </span>
      <span className="row-input">
        {children}
        {unit ? <span className="row-sub">{unit}</span> : null}
      </span>
    </label>
  );
}
