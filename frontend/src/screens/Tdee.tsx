import { useState } from "react";
import { api } from "../api/client";
import type { ImportResult, IngestStatus, Tdee } from "../api/types";
import { TdeeChart } from "../components/charts/TdeeChart";
import { trustColor, trustHint, trustLabel } from "../lib/trust";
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
  const [waterDismissed, setWaterDismissed] = useState(false);
  const [pasted, setPasted] = useState("");
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);

  const water = waterDismissed ? [] : tdee.water_warning;
  const showBanner = status?.stale && !dismissed && status.tokens.length > 0;

  function dismissWater() {
    setWaterDismissed(true);
  }

  /** The fix every user of the original spreadsheet ended up applying by hand,
   *  as one tap. Only the weigh-ins go: the food logged those days was real. */
  async function excludeWater() {
    await api.post("/api/daily/exclude-range", {
      from_date: water[0],
      to_date: water[water.length - 1],
      weight: true,
      calories: false,
    });
    onReload();
  }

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

      {water.length > 0 ? (
        <Banner onDismiss={waterDismissed ? undefined : dismissWater}>
          <strong>
            Those first {water.length} {water.length === 1 ? "day" : "days"} look
            like water, not fat.
          </strong>{" "}
          A big diet change sheds water first, and counted as fat it makes your
          TDEE look far higher than it is.{" "}
          <button type="button" className="link" onClick={excludeWater}>
            Leave them out of the calculation
          </button>
        </Banner>
      ) : null}

      <Section>
        <Card>
          {tdee.value === null ? (
            <Empty title="Nothing to work from yet">
              A weigh-in and a finished day of food logging is all it takes to
              start.
            </Empty>
          ) : (
            <>
              <div className="headline">
                <div
                  className="value num"
                  style={{ color: trustColor(tdee.trust) }}
                >
                  {fmt.kcal(tdee.value)}
                  <span className="unit">kcal/day</span>
                </div>
                <div className="caption num">
                  {tdee.margin === null
                    ? null
                    : `give or take ${Math.round(tdee.margin).toLocaleString()}`}
                </div>
              </div>

              <div className="pad">
                <Meter
                  have={Math.round(tdee.trust * 100)}
                  need={100}
                  color={trustColor(tdee.trust)}
                />
                <p className="trust-label" style={{ color: trustColor(tdee.trust) }}>
                  {trustLabel(tdee.trust)}
                </p>
                <p className="note" style={{ textAlign: "left", padding: 0 }}>
                  {trustHint(tdee.trust, tdee.weigh_ins)}
                </p>
              </div>

              <Row
                label="Based on"
                sub={`${tdee.window_weeks}-week window`}
                value={
                  <>
                    {tdee.weigh_ins} weigh-ins
                    <span className="row-sub">
                      food logged on {tdee.intake_days}{" "}
                      {tdee.intake_days === 1 ? "day" : "days"}
                    </span>
                  </>
                }
              />
              {tdee.measured_value !== null ? (
                <Row
                  label="From the data alone"
                  sub="Before the bodyweight estimate is blended in"
                  value={
                    <>
                      {fmt.kcal(tdee.measured_value)}
                      <span className="row-sub">
                        ±{Math.round(tdee.measured_margin ?? 0).toLocaleString()}
                      </span>
                    </>
                  }
                />
              ) : null}
            </>
          )}
        </Card>
      </Section>

      {tdee.history.length >= 2 ? (
        <Section title="Settling down">
          <Card>
            <TdeeChart points={tdee.history} />
            <p className="note">
              The band is how wrong this could be. It narrows as you log.
            </p>
          </Card>
        </Section>
      ) : null}

      <Section title={`Weeks (${tdee.weeks.length})`}>
        <Card>
          {tdee.weeks.length === 0 ? (
            <Empty title="Nothing logged yet">
              Once your phone starts pushing weights and calories, each week
              shows up here with how well it was logged. Every week counts
              toward the estimate — this table is just where you see the
              coverage.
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
