import type { Checkin } from "../api/types";

/* One vocabulary for check-in urgency, shared by the Progress banner and the
 * Goal ladder. Two screens describing the same overdue week in two different
 * ways is how a person stops believing either of them. */

export function whenText(c: Checkin): string {
  if (c.status === "done") return "done";
  const days = c.days_until;
  if (days === 0) return "due today";
  if (days === 1) return "due tomorrow";
  if (days > 1) return `in ${days} days`;
  if (days === -1) return "1 day late";
  return `${Math.abs(days)} days late`;
}

/** What the check-in is a report on. A checkpoint is never about how the week
 *  went — it is about the stretch since the last one. */
export function periodText(c: Checkin): string {
  if (c.kind === "start") return "where you're starting from";
  if (c.period_weeks <= 0) return "this stretch";
  return c.period_weeks === 1 ? "the last week" : `the last ${c.period_weeks} weeks`;
}

export function isOwed(c: Checkin): boolean {
  return c.status === "due" || c.status === "overdue";
}

/** The one the screen should shout about: the oldest thing still owed. Mirrors
 *  `next_action` in services/checkins.py — overdue first, because the photo of
 *  week 14 cannot be taken in week 20. */
export function nextAction(checkins: Checkin[]): Checkin | null {
  const overdue = checkins.filter((c) => c.status === "overdue");
  if (overdue.length > 0) return overdue[0];
  const due = checkins.filter((c) => c.status === "due");
  return due.length > 0 ? due[0] : null;
}

/** Names one anchor of the plan in an address. */
export const planKey = (c: Checkin) => `${c.kind}-${c.week}`;
