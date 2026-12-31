import { useState } from "react";
import { api, explain } from "../api/client";
import type { IngestStatus, Tdee } from "../api/types";
import { TdeeChart } from "../components/charts/TdeeChart";
import { useToast } from "../components/Toast";
import {
  Banner,
  ConfidenceDot,
  Disclosure,
  Empty,
  LinkButton,
  Meter,
  NavBar,
  Row,
  Section,
  fmt,
  plural,
} from "../components/ui";
import { trustColor, trustHint, trustLabel } from "../lib/trust";

const DISMISS_KEY = "stale-dismissed-until";
const RECENT_WEEKS = 8;

function dismissedRecently(): boolean {
  try {
    return Date.now() < Number(window.localStorage.getItem(DISMISS_KEY) ?? 0);
  } catch {
    // Private windows and blocked site data both throw on access.
    return false;
  }
}

export function TdeeScreen({
  tdee,
  status,
  onSettings,
  onReload,
}: {
  tdee: Tdee;
  status: IngestStatus | null;
  onSettings: () => void;
  onReload: () => Promise<unknown> | void;
}) {
  const { toast } = useToast();
  const [dismissed, setDismissed] = useState(dismissedRecently);
  const [waterDismissed, setWaterDismissed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [allWeeks, setAllWeeks] = useState(false);

  const water = waterDismissed ? [] : tdee.water_warning;
  const showBanner = status?.stale && !dismissed && status.tokens.length > 0;

  /** The fix every user of the original spreadsheet ended up applying by hand,
   *  as one tap. Only the marked weigh-ins go: the food logged those days was
   *  real, and so are the good weigh-ins between them. */
  async function setWater(dates: string[], excluded: boolean) {
    if (busy) return;
    setBusy(true);
    try {
      await api.post("/api/daily/exclude-range", {
        from_date: dates[0],
        to_date: dates[dates.length - 1],
        dates,
        weight: true,
        calories: false,
        excluded,
      });
      await onReload();
      if (excluded) {
        toast(`${plural(dates.length, "weigh-in")} left out`, () =>
          void setWater(dates, false),
        );
      }
    } catch (err) {
      toast(`Could not change those weigh-ins. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  }

  function dismiss() {
    try {
      window.localStorage.setItem(DISMISS_KEY, String(Date.now() + 24 * 3600 * 1000));
    } catch {
      /* a convenience; losing it costs nothing */
    }
    setDismissed(true);
  }

  const weeks = [...tdee.weeks].reverse();
  const shown = allWeeks ? weeks : weeks.slice(0, RECENT_WEEKS);
  const perWeek = tdee.slope_kg_per_day === null ? null : tdee.slope_kg_per_day * 7;

  return (
    <div className="page">
      <NavBar title="TDEE" onSettings={onSettings} />

      <div className="columns">
        <div>
          {showBanner ? (
            <Banner actions={<LinkButton onClick={dismiss}>Hide for a day</LinkButton>}>
              <strong>No data from your phone for a while.</strong> The last push
              arrived {fmt.ago(status.hours_since_success)}. Check the export on
              your phone.
            </Banner>
          ) : null}

          {water.length > 0 ? (
            <Banner
              actions={
                <>
                  <LinkButton onClick={() => void setWater(water, true)}>
                    {`Leave out ${plural(water.length, "weigh-in")}`}
                  </LinkButton>
                  <LinkButton onClick={() => setWaterDismissed(true)}>
                    Not now
                  </LinkButton>
                </>
              }
            >
              <strong>
                {water.length === 1
                  ? "One of the first weigh-ins looks"
                  : `${water.length} of the first weigh-ins look`}{" "}
                like water, not fat.
              </strong>{" "}
              A big change of diet sheds water first. Counted as fat, it makes your
              TDEE look far higher than it is.
            </Banner>
          ) : null}

          <Section>
            {tdee.value === null ? (
              <Empty title="Nothing to work from yet">
                One weigh-in and one finished day of food logging is all it takes to
                start.
              </Empty>
            ) : (
              <>
                <div className="headline">
                  <div className="value num">
                    {fmt.kcal(tdee.value)}
                    <span className="unit">kcal a day</span>
                  </div>
                  <div className="caption num">
                    {tdee.margin === null
                      ? "What you burn"
                      : `What you burn, give or take ${fmt.kcal(tdee.margin)}`}
                  </div>
                </div>
                <Meter
                  label="How far to trust this"
                  have={Math.round(tdee.trust * 100)}
                  need={100}
                  color={trustColor(tdee.trust)}
                />
                <p className="pad">
                  <strong style={{ color: trustColor(tdee.trust) }}>
                    {trustLabel(tdee.trust)}.
                  </strong>{" "}
                  {trustHint(tdee.trust, tdee.weigh_ins)}
                </p>
              </>
            )}
          </Section>

          {tdee.history.length >= 2 ? (
            <Section title="How it settled">
              <TdeeChart points={tdee.history} />
              <p className="note">
                The band is how wrong this could be. It narrows as you log.
              </p>
            </Section>
          ) : null}

          {/* The app's central number as an argument rather than an assertion. */}
          {tdee.value !== null ? (
            <Section>
              <Disclosure
                title="How this number is made"
                summary={`${plural(tdee.weigh_ins, "weigh-in")}, ${plural(tdee.intake_days, "day")} of food`}
              >
                <Row
                  label="What you ate"
                  sub={`Average of ${plural(tdee.intake_days, "finished day")} in the last ${tdee.window_weeks} weeks`}
                  value={tdee.mean_calories === null ? "—" : `${fmt.kcal(tdee.mean_calories)} kcal`}
                />
                <Row
                  label="What your weight did"
                  sub={`Over ${plural(tdee.span_days, "day")}. Losing means you burn more than you eat`}
                  value={
                    perWeek === null
                      ? "—"
                      : `${fmt.signed(perWeek, 2)} kg a week`
                  }
                />
                {tdee.measured_value !== null ? (
                  <Row
                    label="So your data says"
                    sub={`At ${fmt.kcal(tdee.kcal_per_kg)} kcal per kilo, give or take ${fmt.kcal(tdee.measured_margin ?? 0)}`}
                    value={`${fmt.kcal(tdee.measured_value)} kcal`}
                  />
                ) : null}
                {tdee.seed_value !== null ? (
                  <Row
                    label="Guess from bodyweight"
                    sub="Blended in, and counting for less with every weigh-in"
                    value={`${fmt.kcal(tdee.seed_value)} kcal`}
                  />
                ) : null}
                {tdee.reason ? <p className="note">{tdee.reason}</p> : null}
              </Disclosure>
            </Section>
          ) : null}
        </div>

        <div>
          <Section title="Weeks">
            {weeks.length === 0 ? (
              <Empty title="Nothing logged yet">
                Each week shows up here once weights and calories arrive.
              </Empty>
            ) : (
              <>
                <table className="table num">
                  <thead>
                    <tr>
                      <th scope="col">Week</th>
                      <th scope="col" className="right">
                        Weight
                      </th>
                      <th scope="col" className="right">
                        Burned
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((w) => (
                      <tr key={`${w.iso_year}-${w.iso_week}`}>
                        <th scope="row">
                          <ConfidenceDot level={w.confidence} /> {w.iso_week}
                        </th>
                        <td className="right">{fmt.kg(w.avg_weight_kg)}</td>
                        <td className="right">
                          {w.tdee === null ? "—" : `${fmt.kcal(w.tdee)} kcal`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {weeks.length > RECENT_WEEKS ? (
                  <button
                    type="button"
                    className="link link-line"
                    onClick={() => setAllWeeks((v) => !v)}
                  >
                    {allWeeks
                      ? `Show the last ${RECENT_WEEKS} weeks`
                      : `Show all ${weeks.length} weeks`}
                  </button>
                ) : null}
                <p className="note">
                  <span className="mark mark-good" /> well logged{" "}
                  <span className="mark mark-fair" /> partly{" "}
                  <span className="mark mark-low" /> hardly. The mark only describes
                  the week: every week counts toward the estimate.
                </p>
              </>
            )}
          </Section>
        </div>
      </div>
    </div>
  );
}
