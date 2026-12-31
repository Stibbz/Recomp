import type { ReactNode } from "react";
import { Card, Empty, Meter, Row } from "health-frontend";

/* Card is `--surface` (white) and only reads as a raised surface against the
 * app's `--bg`. The preview harness paints the page white, so these cells put
 * the real page background back -- otherwise the card is white-on-white and its
 * radius and grouping are invisible. */
const Page = ({ children }: { children: ReactNode }) => (
  <div style={{ background: "var(--bg)", padding: 16 }}>{children}</div>
);

export const WithRows = () => (
  <Page>
    <Card>
      <Row label="Pace" sub="0.3 kg ahead of the line" value="+0.3 kg" />
      <Row label="Progress toward target" sub="88.4 kg → 80.0 kg" value="38%" />
    </Card>
  </Page>
);

export const Headline = () => (
  <Page>
    <Card>
      <div className="headline">
        <div className="value num">
          85.2
          <span className="unit">kg trend</span>
        </div>
        <div className="caption">Down 0.4 kg over the last week · a new low</div>
      </div>
    </Card>
  </Page>
);

export const WithMeter = () => (
  <Page>
    <Card>
      <Row label="Progress toward target" value="38%" />
      <div className="pad">
        <Meter label="Progress" have={38} need={100} />
      </div>
    </Card>
  </Page>
);

/** Consecutive cards stack with a 12px gap -- `.card + .card` handles it, so
 *  siblings need no wrapper. */
export const Stacked = () => (
  <Page>
    <Card>
      <Row label="Logging streak" value="18 days" />
    </Card>
    <Card>
      <Row label="Days with a weigh-in" value={54} />
    </Card>
  </Page>
);

export const Emptyish = () => (
  <Page>
    <Card>
      <Empty title="No entries yet">
        An entry is a date, whatever you measured, and up to three photos. Two of
        them a month apart is what the compare view is for.
      </Empty>
    </Card>
  </Page>
);
