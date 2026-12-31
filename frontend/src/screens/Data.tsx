import { useEffect, useRef, useState } from "react";
import { api, explain } from "../api/client";
import type { CellState, DailyLog, Goal, ImportResult, OpeningWindow } from "../api/types";
import { TestDataRow } from "../components/TestData";
import { useToast } from "../components/Toast";
import {
  Button,
  Disclosure,
  Empty,
  Field,
  InfoButton,
  NavBar,
  Section,
  Segments,
  fmt,
  plural,
} from "../components/ui";
import { useDraft } from "../lib/draft";

/* Every value, and whether it counts.
 *
 * The estimate reads whatever is logged, which means a night out where the food
 * log was abandoned would otherwise land as a genuinely low-intake day and drag
 * TDEE down with no visible symptom. The fix is not a cleverer heuristic, it is
 * letting the person who was there say "that one is not a measurement".
 *
 * Toggles are per value rather than per day on purpose: a bad food log does not
 * make that morning's weigh-in bad. */

type Column = "weight" | "calories";
type Show = "all" | "suspect" | "off";

const LABEL: Record<CellState, string> = {
  counted: "Counted",
  suspect: "Counted, worth checking",
  excluded_auto: "Not counted",
  excluded_manual: "Switched off",
};

const PAGE = 30;

const matches = (day: DailyLog, show: Show) => {
  const states = [day.weight_state, day.calories_state];
  if (show === "suspect") return states.includes("suspect");
  if (show === "off") {
    // An empty cell is not a value anyone switched off.
    return (
      (day.weight_kg !== null && day.weight_state?.startsWith("excluded")) ||
      (day.calories !== null && day.calories_state?.startsWith("excluded")) ||
      false
    );
  }
  return true;
};

/** What was on screen when a day was opened and Back was pressed. */
let lastView: { show: Show; rows: number } = { show: "all", rows: PAGE };

export function DataScreen({
  days,
  goal,
  opening,
  testData,
  onSettings,
  onReload,
}: {
  days: DailyLog[];
  goal: Goal | null;
  opening: OpeningWindow | null;
  /** Whether the test set is on; null when this server does not offer one. */
  testData: boolean | null;
  onSettings: () => void;
  onReload: () => Promise<unknown> | void;
}) {
  const { toast } = useToast();
  const [show, setShow] = useState(lastView.show);
  const [limit, setLimit] = useState(lastView.rows);
  /** Taps the server has not confirmed yet, by "date:column". */
  const [flips, setFlips] = useState<Record<string, boolean>>({});
  /** Days changed in this view: they stay put although they no longer match. */
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());

  useEffect(() => {
    lastView = { show, rows: limit };
  }, [show, limit]);

  async function toggle(day: DailyLog, column: Column) {
    const key = `${day.date}:${column}`;
    if (key in flips) return;
    const off = !(column === "weight" ? day.weight_excluded : day.calories_excluded);
    setFlips((f) => ({ ...f, [key]: off }));
    setTouched((t) => new Set([...t, day.date]));
    try {
      await api.patch(`/api/daily/${day.date}/flags`, { [`${column}_excluded`]: off });
      await onReload();
    } catch (err) {
      toast(
        `${fmt.date(day.date)} is still ${off ? "counted" : "switched off"}. ${explain(err)}`,
      );
    } finally {
      setFlips(({ [key]: _, ...rest }) => rest);
    }
  }

  const count = (s: Show) => days.filter((d) => matches(d, s)).length;
  const found = days.filter((d) => matches(d, show)).length;
  const rows = [...days].reverse().filter((d) => matches(d, show) || touched.has(d.date));
  const shown = rows.slice(0, limit);

  const cell = (day: DailyLog, column: Column) => {
    const raw = column === "weight" ? day.weight_kg : day.calories;
    const state = column === "weight" ? day.weight_state : day.calories_state;
    const note = column === "weight" ? day.weight_note : day.calories_note;
    if (raw === null) {
      return (
        <span className="cell cell-none" aria-label="Nothing logged">
          —
        </span>
      );
    }
    const flip = flips[`${day.date}:${column}`];
    const resolved: CellState =
      flip === undefined ? (state ?? "excluded_auto") : flip ? "excluded_manual" : "counted";
    const text = column === "weight" ? fmt.kg(raw) : `${fmt.kcal(raw)} kcal`;
    const why =
      flip === undefined ? note : flip ? "switched off" : null;
    return (
      <button
        type="button"
        className={`cell cell-${resolved}`}
        onClick={() => void toggle(day, column)}
        aria-pressed={!resolved.startsWith("excluded")}
        aria-label={`${text} on ${fmt.date(day.date)}: ${LABEL[resolved]}${why ? `, ${why}` : ""}`}
      >
        <span className="cell-value num">
          {column === "weight" ? raw.toFixed(1) : fmt.kcal(raw)}
        </span>
        {why ? <span className="cell-note">{why}</span> : null}
      </button>
    );
  };

  return (
    <div className="page">
      <NavBar title="Data" onSettings={onSettings} />

      <div className="columns">
        <div>
          <Section>
            <p className="note">
              Tap a value to leave it out of the TDEE calculation, or to put it
              back. Switch off days you forgot to log or gave up on halfway: a
              half-logged day is not a low-calorie day.
            </p>
          </Section>

          {days.length === 0 ? (
            <Section>
              <Empty title="Nothing logged yet">
                Weigh-ins and calories show up here once they arrive. To fill in
                days yourself, open "Add past data" on this page.
              </Empty>
            </Section>
          ) : (
            <Section>
              <Segments
                label="Which days to show"
                options={[
                  { value: "all", label: "All" },
                  { value: "suspect", label: `To check (${count("suspect")})` },
                  { value: "off", label: `Off (${count("off")})` },
                ]}
                value={show}
                onChange={(next) => {
                  setShow(next);
                  setLimit(PAGE);
                  setTouched(new Set());
                }}
              />
              <p className="note num" role="status">
                {show === "all"
                  ? plural(days.length, "day")
                  : `${found} of ${plural(days.length, "day")}`}
              </p>

              {rows.length === 0 ? (
                <div className="pad">
                  <Empty
                    title={
                      show === "suspect" ? "Nothing looks odd" : "Nothing is switched off"
                    }
                  >
                    {show === "suspect"
                      ? "Values that do not fit the rest of your data show up here."
                      : "Every logged value counts. Tap one under All to leave it out."}
                  </Empty>
                </div>
              ) : (
                <table className="table data-table">
                  <thead>
                    <tr>
                      <th scope="col">Day</th>
                      <th scope="col">Weight (kg)</th>
                      <th scope="col">Eaten (kcal)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((day) => (
                      <tr key={day.date}>
                        <th scope="row" className="num">
                          {fmt.date(day.date)}
                        </th>
                        <td>{cell(day, "weight")}</td>
                        <td>{cell(day, "calories")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {rows.length > shown.length ? (
                <button
                  type="button"
                  className="link link-line"
                  onClick={() => setLimit((n) => n + PAGE * 3)}
                >
                  {`Show ${Math.min(PAGE * 3, rows.length - shown.length)} more days`}
                </button>
              ) : null}
            </Section>
          )}
        </div>

        <div>
          <Section
            title="What the marks mean"
            action={
              <InfoButton label="How a weigh-in gets called odd">
                <SuspicionRules opening={opening} />
              </InfoButton>
            }
          >
            <div className="legend-list">
              <p>
                <span className="cell cell-swatch cell-counted" />
                Counted.
              </p>
              <p>
                <span className="cell cell-swatch cell-suspect" />
                Counted, but odd enough to check.
              </p>
              <p>
                <span className="cell cell-swatch cell-excluded_manual" />
                Not counted: today's food, an implausible total, or switched off by
                you.
              </p>
            </div>
          </Section>

          {opening !== null && opening.suggested_start_kg !== null && goal !== null ? (
            <OpeningFortnight opening={opening} goal={goal} onReload={onReload} />
          ) : null}

          <Section>
            <Backfill onReload={onReload} />
          </Section>

          {testData !== null ? (
            <Section title="Testing">
              <TestDataRow active={testData} onChanged={onReload} />
            </Section>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/* The rules behind the marks, on request only. The thresholds are quoted in kilos
 * rather than percentages because that is the unit on the screen behind this. */
function SuspicionRules({ opening }: { opening: OpeningWindow | null }) {
  return (
    <>
      <p>
        <strong>The mark hunts bad data, not a bad week.</strong> A different scale,
        clothes on, a mistyped digit. Bodies swing a surprising amount overnight, so
        the bar is set well above anything water explains.
      </p>
      <p>
        <strong>In the first two weeks</strong>
        {opening !== null
          ? ` (${fmt.date(opening.start)} to ${fmt.date(opening.end)})`
          : ""}{" "}
        a new diet sheds water, so a kilo overnight is ordinary. Nothing is marked
        below <strong>1.5 kg in a day</strong>.
      </p>
      <p>
        <strong>After that</strong> your own measured pace takes over. A weigh-in is
        marked when it moves further than that pace plus an allowance for water:
        about <strong>1.5 kg overnight</strong>, more for a longer gap.
      </p>
      <p>
        A mark never removes anything. Everything marked still counts until you tap
        it off yourself.
      </p>
    </>
  );
}

/* The repair for a start weight typed from one morning's reading.
 *
 * One morning inside a settling fortnight is as likely to be the peak as the
 * floor, so the fortnight's own average is the better anchor, and the offer only
 * appears when it would actually move the plan. */
function OpeningFortnight({
  opening,
  goal,
  onReload,
}: {
  opening: OpeningWindow;
  goal: Goal;
  onReload: () => Promise<unknown> | void;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);

  async function startFrom(kg: number, undoTo: number | null) {
    setBusy(true);
    try {
      await api.patch(`/api/goals/${goal.id}`, { start_weight_kg: kg });
      await onReload();
      toast(
        `The plan starts from ${fmt.kg(kg)}`,
        undoTo === null ? undefined : () => void startFrom(undoTo, null),
      );
    } catch (err) {
      toast(`Could not change the start weight. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  }

  const { min_weight_kg: min, max_weight_kg: max, suggested_start_kg: kg } = opening;
  if (kg === null) return null;

  return (
    <Section title="Your starting weight">
      <p>
        In your first two weeks you weighed in {plural(opening.weigh_ins, "time")},
        averaging <strong>{fmt.kg(opening.mean_weight_kg)}</strong>
        {min !== null && max !== null && max > min
          ? `, between ${fmt.kg(min)} and ${fmt.kg(max)}`
          : ""}
        . Your plan starts from {fmt.kg(opening.stated_start_kg)}, which may have been
        a peak or a dip.
      </p>
      {!opening.complete ? (
        <p className="note">
          The two weeks are still running, so this average moves until{" "}
          {fmt.date(opening.end)}.
        </p>
      ) : null}
      <div className="pad">
        <Button
          kind="quiet"
          busy={busy}
          onClick={() => void startFrom(kg, goal.start_weight_kg)}
        >
          {`Start the plan from ${fmt.kg(kg)}`}
        </Button>
      </div>
      <p className="note">Your weigh-ins and checkpoints stay as they are.</p>
    </Section>
  );
}

/* The fallback path, and it says so. Health is the source of truth, and a push
 * from the phone later corrects whatever was typed here. */
function Backfill({ onReload }: { onReload: () => Promise<unknown> | void }) {
  const { toast } = useToast();
  const draft = useDraft("past-data", "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);

  const pasted = draft.value;
  const lines = pasted.split("\n").filter((l) => l.trim() !== "");

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const result = await api.postText<ImportResult>("/api/daily/import", pasted);
      await onReload();
      if (result.days_written > 0) toast(`${plural(result.days_written, "day")} added`);
      if (result.errors.length === 0) draft.setValue("");
      else {
        // Nothing typed is thrown away while part of it still needs fixing.
        setError(
          `${plural(result.errors.length, "row")} could not be read and ${result.errors.length === 1 ? "was" : "were"} left out: ${result.errors.slice(0, 3).join("; ")}. Fix ${result.errors.length === 1 ? "it" : "them"} and add the rows again; days already added are simply overwritten.`,
        );
        area.current?.focus();
      }
    } catch (err) {
      setError(`Could not add the rows. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Disclosure
      title="Add past data"
      summary={lines.length > 0 ? `${plural(lines.length, "row")} not added yet` : "for days your phone never sent"}
      open={draft.restored}
    >
      <Field
        label="Rows"
        error={error}
        hint="One day per row: date, weight in kg, calories. A later push from your phone corrects them."
      >
        {(props) => (
          <textarea
            {...props}
            ref={area}
            className="mono"
            value={pasted}
            onChange={(e) => {
              draft.setValue(e.target.value);
              setError(null);
            }}
            placeholder={"2026-09-01, 95.4, 2180\n2026-09-02, 95.2, 2040"}
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
          />
        )}
      </Field>
      <div className="pad">
        <Button
          kind="quiet"
          busy={busy}
          disabled={lines.length === 0}
          onClick={() => void run()}
        >
          {lines.length === 0 ? "Add rows" : `Add ${plural(lines.length, "row")}`}
        </Button>
      </div>
    </Disclosure>
  );
}
