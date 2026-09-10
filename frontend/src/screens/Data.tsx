import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import type {
  CellState,
  DailyLog,
  Goal,
  ImportResult,
  OpeningWindow,
} from "../api/types";
import { Card, Empty, InfoButton, NavBar, Section, fmt } from "../components/ui";

/* Every value, and whether it counts.
 *
 * The estimate reads whatever is logged, which means a night out where the food
 * log was abandoned would otherwise land as a genuinely low-intake day and drag
 * TDEE down with no visible symptom. The fix is not a cleverer heuristic, it is
 * letting the person who was there say "that one is not a measurement".
 *
 * Toggles are per value rather than per day on purpose: a bad food log does not
 * make that morning's weigh-in bad. */

const LABEL: Record<CellState, string> = {
  counted: "Counted",
  suspect: "Counted, worth a look",
  excluded_auto: "Not counted",
  excluded_manual: "Switched off",
};

export function DataScreen({
  days,
  goal,
  leading,
  opening,
  onReload,
}: {
  days: DailyLog[];
  goal: Goal | null;
  leading?: ReactNode;
  opening: OpeningWindow | null;
  onReload: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);

  async function toggle(day: DailyLog, field: "weight" | "calories") {
    const key = `${day.date}:${field}`;
    setBusy(key);
    try {
      await api.patch(`/api/daily/${day.date}/flags`, {
        [`${field}_excluded`]:
          field === "weight" ? !day.weight_excluded : !day.calories_excluded,
      });
      onReload();
    } finally {
      setBusy(null);
    }
  }

  const rows = [...days].reverse();

  return (
    <>
      <NavBar title="Data" leading={leading} />

      <Section>
        <p className="note" style={{ textAlign: "left" }}>
          Tap any value to leave it out of the TDEE calculation. Days you forgot
          to log, or gave up logging halfway through, are worth switching off —
          a half-logged day is not a low-calorie day.
        </p>
      </Section>

      <Section>
        <Card>
          {rows.length === 0 ? (
            <Empty title="Nothing logged yet">
              Your phone pushes the last seven days on every run.
            </Empty>
          ) : (
            rows.map((day) => (
              <div className="data-row" key={day.date}>
                <div className="data-date">{fmt.date(day.date)}</div>
                <Cell
                  value={day.weight_kg === null ? "—" : fmt.kg(day.weight_kg)}
                  state={day.weight_state}
                  note={day.weight_note}
                  disabled={day.weight_kg === null || busy !== null}
                  onToggle={() => toggle(day, "weight")}
                />
                <Cell
                  value={
                    day.calories === null ? "—" : `${fmt.kcal(day.calories)} kcal`
                  }
                  state={day.calories_state}
                  note={day.calories_note}
                  disabled={day.calories === null || busy !== null}
                  onToggle={() => toggle(day, "calories")}
                />
              </div>
            ))
          )}
        </Card>
      </Section>

      <Section
        title="What the marks mean"
        action={
          <InfoButton label="How a weigh-in gets called odd">
            <SuspicionRules opening={opening} />
          </InfoButton>
        }
      >
        <Card>
          <div className="pad legend-list">
            <p>
              <span className="cell-swatch counted" /> Counted — in the
              calculation.
            </p>
            <p>
              <span className="cell-swatch suspect" /> Counted, but odd enough to
              be worth checking. Still used unless you say otherwise.
            </p>
            <p>
              <span className="cell-swatch excluded" /> Not counted — today's
              food (the day isn't over), an implausible total, or switched off by
              you.
            </p>
          </div>
        </Card>
      </Section>

      {opening !== null && opening.suggested_start_kg !== null ? (
        <OpeningFortnight opening={opening} goal={goal} onReload={onReload} />
      ) : null}

      <Backfill onReload={onReload} />
    </>
  );
}

/* The rules behind the marks, on request only.
 *
 * They matter enormously the first time someone meets a mark and never again,
 * which is exactly what the info button is for. The thresholds are quoted in
 * kilos rather than percentages because that is the unit the person is looking
 * at on the screen behind this. */
function SuspicionRules({ opening }: { opening: OpeningWindow | null }) {
  return (
    <>
      <p>
        <strong>The mark hunts bad data, not a bad week.</strong> A different
        scale, clothes on, a mistyped digit. Real bodies swing a surprising
        amount overnight, so the bar is set well above anything water explains.
      </p>
      <p>
        <strong>The first two weeks</strong>
        {opening !== null
          ? ` — ${fmt.date(opening.start)} to ${fmt.date(opening.end)} — `
          : " "}
        are the settling window. A new diet drops glycogen and the water held
        with it, so a kilo overnight here is ordinary. Nothing gets marked below{" "}
        <strong>1.5 kg in a day</strong>, and there is no pace to compare
        against yet.
      </p>
      <p>
        <strong>After that</strong> the weight has consolidated and your own
        measured pace takes over. A weigh-in is marked when it moves further
        than that pace plus a water allowance — about{" "}
        <strong>1.5 kg overnight</strong>, more for a longer gap. So a kilo
        passes as an ordinary sharp swing; two kilos is odd enough to look at.
      </p>
      <p>
        A mark never removes anything. Everything marked still counts until you
        tap it off yourself.
      </p>
    </>
  );
}

/* The repair for a start weight typed from one morning's reading.
 *
 * One morning inside a settling fortnight is as likely to be the peak as the
 * floor, so the fortnight's own average is the better anchor -- and the offer
 * only appears when it would actually move the plan. */
function OpeningFortnight({
  opening,
  goal,
  onReload,
}: {
  opening: OpeningWindow;
  goal: Goal | null;
  onReload: () => void;
}) {
  const [busy, setBusy] = useState(false);

  async function useAverage() {
    if (goal === null || opening.suggested_start_kg === null) return;
    setBusy(true);
    try {
      await api.patch(`/api/goals/${goal.id}`, {
        start_weight_kg: opening.suggested_start_kg,
      });
      onReload();
    } finally {
      setBusy(false);
    }
  }

  const swing =
    opening.min_weight_kg !== null && opening.max_weight_kg !== null
      ? opening.max_weight_kg - opening.min_weight_kg
      : null;

  return (
    <Section title="Your starting weight">
      <Card>
        <div className="pad legend-list">
          <p>
            Over your first two weeks — {fmt.date(opening.start)} to{" "}
            {fmt.date(opening.end)} — you weighed in {opening.weigh_ins}{" "}
            {opening.weigh_ins === 1 ? "time" : "times"}, averaging{" "}
            <strong>{fmt.kg(opening.mean_weight_kg)}</strong>
            {swing !== null && swing > 0
              ? ` — between ${fmt.kg(opening.min_weight_kg)} and ${fmt.kg(
                  opening.max_weight_kg,
                )}`
              : ""}
            . Your plan starts from {fmt.kg(opening.stated_start_kg)}.
          </p>
          {goal === null || opening.suggested_start_kg === null ? null : (
            <>
              <p>
                The average is the steadier anchor: it does not care whether the
                day you typed happened to be a peak or a trough. Your{" "}
                {fmt.kg(opening.stated_start_kg)} could as easily have been the
                water as the other way round.
              </p>
              {!opening.complete ? (
                <p>
                  The fortnight is still running, so this average will move —
                  it settles on {fmt.date(opening.end)}.
                </p>
              ) : null}
              <div style={{ marginTop: 12 }}>
                <button
                  className="btn btn-quiet"
                  type="button"
                  disabled={busy}
                  onClick={useAverage}
                >
                  {busy
                    ? "Saving…"
                    : `Start the plan from ${fmt.kg(opening.suggested_start_kg)}`}
                </button>
              </div>
              <p style={{ marginTop: 10 }}>
                This only moves the plan's starting point. Every weigh-in and
                every calorie entry stays exactly as it is, and the checkpoints
                you set keep their own weights.
              </p>
            </>
          )}
        </div>
      </Card>
    </Section>
  );
}

/* The fallback path, and it says so. Health is the source of truth: the phone
 * pushes the last seven days on every run and corrects anything typed here, so
 * needing this at all means something upstream is not running. */
function Backfill({ onReload }: { onReload: () => void }) {
  const [pasted, setPasted] = useState("");
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);

  async function runImport() {
    setImporting(true);
    try {
      setResult(await api.postText<ImportResult>("/api/daily/import", pasted));
      setPasted("");
      onReload();
    } finally {
      setImporting(false);
    }
  }

  return (
    <Section title="Backfill">
      <details className="disclosure">
        <summary>Add past data</summary>
        <div className="pad">
          <p className="note" style={{ textAlign: "left", padding: 0, margin: "0 0 12px" }}>
            You shouldn't need this. Apple Health is the source of truth — your
            phone pushes the last seven days on every run, and anything typed
            here gets corrected by it later. Reach for this only to fill in days
            from before the Shortcut was set up, or when a push has been failing
            for long enough to leave a hole.
          </p>
          <p className="section-title" style={{ margin: "0 0 8px" }}>
            One row per day: date, weight, calories
          </p>
          <textarea
            value={pasted}
            onChange={(e) => setPasted(e.target.value)}
            placeholder={"2026-09-01, 95.4, 2180\n2026-09-02, 95.2, 2040"}
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
          />
          <div style={{ marginTop: 12 }}>
            <button
              className="btn"
              type="button"
              disabled={!pasted.trim() || importing}
              onClick={runImport}
            >
              {importing ? "Importing…" : "Import"}
            </button>
          </div>
          {result ? (
            <p className="note" style={{ textAlign: "left" }}>
              Wrote {result.days_written}{" "}
              {result.days_written === 1 ? "day" : "days"}.
              {result.errors.length > 0
                ? ` ${result.errors.length} line(s) skipped: ${result.errors[0]}`
                : ""}
            </p>
          ) : null}
        </div>
      </details>
    </Section>
  );
}

function Cell({
  value,
  state,
  note,
  disabled,
  onToggle,
}: {
  value: string;
  state: CellState | null;
  note: string | null;
  disabled: boolean;
  onToggle: () => void;
}) {
  const resolved: CellState = state ?? "excluded_auto";
  const off = resolved === "excluded_auto" || resolved === "excluded_manual";

  return (
    <button
      type="button"
      className={`cell cell-${resolved}`}
      onClick={onToggle}
      disabled={disabled}
      aria-pressed={!off}
      aria-label={`${value} — ${LABEL[resolved]}${note ? `, ${note}` : ""}`}
    >
      <span className="cell-value num">{value}</span>
      {note ? <span className="cell-note">{note}</span> : null}
    </button>
  );
}
