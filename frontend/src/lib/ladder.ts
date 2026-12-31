/* The checkpoint ladder as the form shows it. Pure, so that what is suggested on
 * screen and what is saved come from one place. */

import { WEEKS, WEIGHT, parseNum, problem } from "./number";
import { SUGGESTED_RATE, project, weeklyRate } from "./rate";

export interface Rung {
  week: string;
  weight: string;
  visual: string;
}

export interface Resolved {
  week: number;
  /** Typed, or the suggestion that was on screen. NaN when neither will do. */
  weight: number;
  suggested: number;
  /** From the rung before this one. */
  rate: number | null;
  weekProblem: string | null;
}

const round = (kg: number) => Math.round(kg * 10) / 10;

/** A typed value if there is one, otherwise the suggestion that was on screen.
 *  The whole placeholder scheme rests on these two never disagreeing. */
export function effective(typed: string, suggested: number): number {
  return parseNum(typed) ?? suggested;
}

/** Walks the ladder in week order, resolving each rung against the one before.
 *  Suggestions cascade: edit week 20 and every later suggestion follows from the
 *  number you typed, rather than staying on a line that no longer describes the
 *  plan. */
export function resolve(
  startWeight: number,
  rungs: Rung[],
  finalWeek: number,
  targetTyped: string,
  losing: boolean,
): { rungs: Resolved[]; target: Resolved } {
  let prevWeek = 0;
  let prevWeight = startWeight;
  const resolved: Resolved[] = [];

  const step = (week: number, typed: string): Resolved => {
    const suggested = round(
      project(prevWeight, week - prevWeek, SUGGESTED_RATE, losing),
    );
    const weight = effective(typed, suggested);
    const rate = weeklyRate(prevWeight, weight, week - prevWeek);
    // One mistyped weight must not blank every suggestion after it.
    if (problem(typed, WEIGHT) === null && Number.isFinite(weight)) {
      prevWeek = week;
      prevWeight = weight;
    }
    return { week, weight, suggested, rate, weekProblem: null };
  };

  const order = rungs
    .map((rung, index) => ({ rung, index, week: parseNum(rung.week) ?? NaN }))
    .sort((a, b) => a.week - b.week || a.index - b.index);

  for (const { rung, index, week } of order) {
    const outside = !Number.isInteger(week) || week < 1 || week >= finalWeek;
    if (outside || week <= prevWeek) {
      resolved[index] = {
        week,
        weight: NaN,
        suggested: NaN,
        rate: null,
        weekProblem: outside
          ? finalWeek > 2
            ? `Enter a whole week from 1 to ${finalWeek - 1}`
            : "This goal is too short for a checkpoint"
          : `Week ${week} is already in the list`,
      };
      continue;
    }
    resolved[index] = step(week, rung.weight);
  }

  return { rungs: resolved, target: step(finalWeek, targetTyped) };
}

/** Rungs at every `interval` weeks. A rung already at one of those weeks is kept
 *  as it was typed. */
export function generate(interval: number, finalWeek: number, now: Rung[]): Rung[] {
  // A blank interval used to be read as 0 here, and week 0 never ends.
  if (problem(String(interval), WEEKS) !== null) return now;
  const next: Rung[] = [];
  for (let week = interval; week < finalWeek; week += interval) {
    next.push(
      now.find((r) => parseNum(r.week) === week) ?? {
        week: String(week),
        weight: "",
        visual: "",
      },
    );
  }
  return next;
}
