import { Card, Row } from "health-frontend";

export const LabelAndValue = () => (
  <Card>
    <Row label="Days with a weigh-in" value={54} />
  </Card>
);

export const WithSub = () => (
  <Card>
    <Row
      label="Logging streak"
      sub="Consecutive days with calories logged"
      value="18 days"
    />
  </Card>
);

export const LabelOnly = () => (
  <Card>
    <Row label="Water retention warning" sub="Two days above the 7-day mean" />
  </Card>
);

/** The Recent days list stacks weight over intake inside one value slot. */
export const CompositeValue = () => (
  <Card>
    <Row
      label="7 Sep"
      sub="Withings"
      value={
        <>
          85.1 kg<span className="row-sub">2,410 kcal</span>
        </>
      }
    />
    <Row
      label="6 Sep"
      sub="Manual"
      value={
        <>
          85.4 kg<span className="row-sub">no food logged</span>
        </>
      }
    />
  </Card>
);
