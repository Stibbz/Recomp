/* Numbers as people type them. A Dutch keyboard's decimal key is a comma, and a
 * number field drops it without a word: "91,5" became 915. So the fields are text
 * with a decimal keypad, and this is the only thing that reads them. */

/** null when blank, NaN when it is not a number. */
export function parseNum(text: string): number | null {
  const t = text.trim();
  if (t === "") return null;
  return /^\d+([.,]\d*)?$/.test(t) ? Number(t.replace(",", ".")) : NaN;
}

export interface Range {
  min: number;
  max: number;
  /** Completes "Enter a weight from 30 to 300 kg, such as 92.5". */
  what: string;
  unit: string;
  example: string;
  whole?: boolean;
}

/* The same bounds as backend/app/schemas.py, which has the last word. */
export const WEIGHT: Range = { min: 30, max: 300, what: "a weight", unit: "kg", example: "92.5" };
export const GIRTH: Range = { min: 30, max: 250, what: "a size", unit: "cm", example: "94" };
export const BICEPS: Range = { min: 15, max: 100, what: "a size", unit: "cm", example: "36" };
export const BODYFAT: Range = { min: 1, max: 70, what: "a share", unit: "%", example: "22" };
export const WEEKS: Range = { min: 1, max: 520, what: "a length", unit: "weeks", example: "42", whole: true };

/** What to say under the field, or null when there is nothing wrong. */
export function problem(text: string, range: Range): string | null {
  const n = parseNum(text);
  if (n === null) return null;
  if (
    Number.isNaN(n) ||
    n < range.min ||
    n > range.max ||
    (range.whole === true && !Number.isInteger(n))
  ) {
    return `Enter ${range.what} from ${range.min} to ${range.max} ${range.unit}, such as ${range.example}`;
  }
  return null;
}
