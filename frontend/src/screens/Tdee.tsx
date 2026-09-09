import { useState } from "react";
import { api } from "../api/client";
import type { ImportResult, IngestStatus, Tdee } from "../api/types";
import { TdeeChart, toPoints } from "../components/charts/TdeeChart";
import {
  Banner,
  Card,
  ConfidenceDot,
  Empty,
  Meter,
  NavBar,
  Row,
  Section,
  fmt,
} from "../components/ui";

const DISMISS_KEY = "stale-dismissed-until";

function dismissedRecently(): boolean {
  try {
    const until = window.localStorage.getItem(DISMISS_KEY);
    return until !== null && Date.now() < Number(until);
  } catch {
    // Private windows and blocked site data both throw on access.
    return false;
  }
}

export function TdeeScreen({
  tdee,
  status,
  onReload,
}: {
  tdee: Tdee;
  status: IngestStatus | null;
  onReload: () => void;
}) {
  const [dismissed, setDismissed] = useState(dismissedRecently);
  const [pasted, setPasted] = useState("");
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);

  const points = toPoints(tdee.weeks, tdee.need);
  const showBanner = status?.stale && !dismissed && status.tokens.length > 0;

  function dismiss() {
    try {
      window.localStorage.setItem(
        DISMISS_KEY,
        String(Date.now() + 24 * 3600 * 1000),
      );
    } catch {
      /* a per-viewer convenience; losing it costs nothing */
    }
    setDismissed(true);
  }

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
    <>
      <NavBar title="TDEE" />

      {showBanner ? (
        <Banner onDismiss={dismiss}>
          <strong>No data from your phone for a while.</strong> Last successful
          push {fmt.ago(status!.hours_since_success)}. Check the Shortcut.
        </Banner>
      ) : null}

      <Section>
        <Card>
          {tdee.value === null ? (
            <>
              <Empty title="Not enough data yet">
                {tdee.have} of {tdee.need} good weeks collected. A week counts
                once it has five days carrying both a weight and a calorie
                total.
                <Meter have={tdee.have} need={tdee.need} />
              </Empty>
            </>
          ) : (
            <div className="headline">
              <div className="value num">
                {fmt.kcal(tdee.value)}
                <span className="unit">kcal/day</span>
              </div>
              <div className="caption">
                Rolling average of your last {tdee.need} good weeks
              </div>
            </div>
          )}
        </Card>
      </Section>

      {points.length >= 2 ? (
        <Section title="Weekly trend">
          <Card>
            <TdeeChart points={points} />
            <div className="chart-legend">
              <span>
                <i
                  className="swatch"
                  style={{ background: "var(--text-2)", height: 2 }}
                />
                Weekly
              </span>
              <span>
                <i className="swatch" style={{ background: "var(--accent)" }} />
                Rolling average
              </span>
            </div>
          </Card>
        </Section>
      ) : null}

      <Section title={`Weeks (${tdee.weeks.length})`}>
        <Card>
          {tdee.weeks.length === 0 ? (
            <Empty title="Nothing logged yet">
              Once your phone starts pushing weights and calories, each week
              shows up here with its own confidence.
            </Empty>
          ) : (
            [...tdee.weeks].reverse().map((w) => (
              <Row
                key={`${w.iso_year}-${w.iso_week}`}
                label={
                  <>
                    <ConfidenceDot level={w.confidence} />
                    Week {w.iso_week}
                    <span className="row-sub">
                      {w.n_complete} complete {w.n_complete === 1 ? "day" : "days"}
                      {w.confidence === "low" ? " — not counted" : ""}
                      {w.interval_days && w.interval_days !== 7
                        ? ` · ${w.interval_days}d since previous`
                        : ""}
                    </span>
                  </>
                }
                value={
                  w.tdee !== null ? (
                    <>
                      {fmt.kcal(w.tdee)}
                      <span className="row-sub">{fmt.kg(w.avg_weight_kg)}</span>
                    </>
                  ) : (
                    <>
                      —<span className="row-sub">{fmt.kg(w.avg_weight_kg)}</span>
                    </>
                  )
                }
              />
            ))
          )}
        </Card>
      </Section>

      <Section title="Backfill">
        <details className="disclosure">
          <summary>Add past data</summary>
          <div className="pad">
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
            <p className="note" style={{ textAlign: "left" }}>
              Imported values still get corrected by your phone later — Health
              stays the source of truth.
            </p>
          </div>
        </details>
      </Section>
    </>
  );
}
