import { Card, ConfidenceDot, Row } from "health-frontend";

/** The full confidence scale: `good` is the teal accent, `fair` is amber, and
 *  `low` is a muted grey (`--separator`) -- deliberately NOT red. A weekly
 *  bucket's confidence is descriptive and gates nothing, so it never earns an
 *  error colour (§8.1). */
export const Levels = () => (
  <Card>
    <Row
      label={
        <>
          <ConfidenceDot level="good" /> Week 32
        </>
      }
      sub="6 weigh-ins, 7 days logged"
      value="2,540 kcal"
    />
    <Row
      label={
        <>
          <ConfidenceDot level="fair" /> Week 31
        </>
      }
      sub="4 weigh-ins, 5 days logged"
      value="2,480 kcal"
    />
    <Row
      label={
        <>
          <ConfidenceDot level="low" /> Week 30
        </>
      }
      sub="2 weigh-ins, 3 days logged"
      value="2,610 kcal"
    />
  </Card>
);

export const Inline = () => (
  <Card>
    <Row
      label="Estimate quality"
      value={
        <>
          <ConfidenceDot level="good" /> good
        </>
      }
    />
  </Card>
);
