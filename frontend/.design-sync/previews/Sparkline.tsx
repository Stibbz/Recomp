import { Card, Sparkline } from "health-frontend";

/* Eight weeks of 7-day trailing trend from a cut: 88.4 kg down to 85.2, with
 * the usual mid-cut plateau around week four rather than a clean straight
 * line. Fixed values, not generated -- previews must render identically on
 * every build or their grades churn. */
const TREND = [
  88.4, 88.3, 88.1, 88.0, 87.8, 87.7, 87.5, 87.4, 87.2, 87.1, 86.9, 86.8, 86.7,
  86.6, 86.6, 86.5, 86.5, 86.4, 86.4, 86.4, 86.3, 86.3, 86.2, 86.0, 85.9, 85.8,
  85.6, 85.5, 85.4, 85.3, 85.2,
];

export const TrendSeries = () => (
  <Card>
    <div className="headline">
      <div className="value num">
        85.2
        <span className="unit">kg trend</span>
      </div>
      <div className="caption">Down 0.4 kg over the last week</div>
    </div>
    <Sparkline values={TREND} />
  </Card>
);

/** Gaps are normal -- the trend is null until three readings sit inside a
 *  seven-day window, so the line breaks rather than interpolating. */
export const WithGaps = () => (
  <Card>
    <Sparkline
      values={[
        88.4, 88.3, 88.1, null, null, 87.7, 87.5, 87.4, null, 87.1, 86.9, 86.8,
        null, null, null, 86.5, 86.4, 86.3, 86.1, 85.9, 85.6, 85.4, 85.2,
      ]}
    />
  </Card>
);

/** Two readings is the minimum that draws anything; below that it renders
 *  nothing at all and the caller shows an Empty instead. */
export const Minimum = () => (
  <Card>
    <Sparkline values={[88.4, 87.9]} />
  </Card>
);
