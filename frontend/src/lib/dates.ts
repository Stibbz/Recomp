/* Days, not moments. Every date in this app is a calendar day written
 * YYYY-MM-DD, and the arithmetic is done at UTC midnight so that neither the
 * viewer's time zone nor a clock change can move it: east of Greenwich,
 * local-midnight-to-ISO is yesterday, which used to end every goal a day early. */

const DAY = 86_400_000;

const pad = (n: number) => String(n).padStart(2, "0");

/** Today where the person is. */
export function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const utc = (day: string) => Date.parse(`${day}T00:00:00Z`);

export function isDay(day: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(day) && !Number.isNaN(utc(day));
}

export function addDays(day: string, days: number): string {
  return new Date(utc(day) + days * DAY).toISOString().slice(0, 10);
}

export const addWeeks = (day: string, weeks: number) => addDays(day, weeks * 7);

export function weeksBetween(start: string, end: string): number {
  return Math.round((utc(end) - utc(start)) / (7 * DAY));
}

/** "3 Dec", and "3 Dec 2025" once the year is not this one. */
export function showDay(day: string | null, long = false): string {
  if (day === null || !isDay(day)) return "—";
  return new Date(utc(day)).toLocaleDateString(undefined, {
    timeZone: "UTC",
    day: "numeric",
    month: long ? "long" : "short",
    year: day.slice(0, 4) === today().slice(0, 4) ? undefined : "numeric",
  });
}

/** Two ends of an axis: both carry the year if either needs it. */
export function showSpan(from: string, to: string): [string, string] {
  const year = from.slice(0, 4) !== to.slice(0, 4);
  const one = (day: string) =>
    new Date(utc(day)).toLocaleDateString(undefined, {
      timeZone: "UTC",
      day: "numeric",
      month: "short",
      year: year ? "numeric" : undefined,
    });
  return [one(from), one(to)];
}
