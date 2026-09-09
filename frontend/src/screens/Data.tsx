import { useState } from "react";
import { api } from "../api/client";
import type { CellState, DailyLog } from "../api/types";
import { Card, Empty, NavBar, Section, fmt } from "../components/ui";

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
  onReload,
}: {
  days: DailyLog[];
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
      <NavBar title="Data" />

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

      <Section title="What the marks mean">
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
    </>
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
