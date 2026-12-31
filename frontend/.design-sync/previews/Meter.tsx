import { Card, Meter, Row } from "health-frontend";

/** Default use: progress toward a count, in ink. */
export const Progress = () => (
  <Card>
    <Row label="Progress toward target" sub="88.4 kg → 80.0 kg" value="38%" />
    <div className="pad">
      <Meter label="Progress" have={38} need={100} />
    </div>
  </Card>
);

export const Fill = () => (
  <Card>
    <div className="pad">
      <Meter label="Progress" have={0} need={100} />
    </div>
    <div className="pad">
      <Meter label="Progress" have={38} need={100} />
    </div>
    <div className="pad">
      <Meter label="Progress" have={72} need={100} />
    </div>
    <div className="pad">
      <Meter label="Progress" have={100} need={100} />
    </div>
  </Card>
);

/** The TDEE trust bar. These are the ends of `trustColor()`'s scale: red means the
 *  estimate is not worth acting on, green means it has become a measurement.
 *  Red is legitimate here because it describes the data, never a body. */
export const TrustBar = () => (
  <Card>
    <Row label="Not trustworthy yet" sub="2 weigh-ins" value="12%" />
    <div className="pad">
      <Meter label="Progress" have={12} need={100} color="var(--danger)" />
    </div>
    <Row label="Getting there" sub="9 weigh-ins" value="45%" />
    <div className="pad">
      <Meter label="Progress" have={45} need={100} color="var(--caution)" />
    </div>
    <Row label="Reliable" sub="31 weigh-ins" value="92%" />
    <div className="pad">
      <Meter label="Progress" have={92} need={100} color="var(--positive)" />
    </div>
  </Card>
);

/** `need` of 0 is guarded -- the bar reads empty rather than dividing by zero. */
export const NoDenominator = () => (
  <Card>
    <div className="pad">
      <Meter label="Progress" have={5} need={0} />
    </div>
  </Card>
);
