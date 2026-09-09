import type { ReactNode } from "react";
import { Card, Row, Section } from "health-frontend";

/* Section supplies the horizontal padding and the vertical rhythm between
 * groups; the Cards inside it are `--surface`. Both only read correctly against
 * the app's `--bg`, which the preview harness paints over -- hence the frame. */
const Page = ({ children }: { children: ReactNode }) => (
  <div style={{ background: "var(--bg)", padding: "1px 0 16px" }}>{children}</div>
);

export const Titled = () => (
  <Page>
    <Section title="Consistency">
      <Card>
        <Row
          label="Logging streak"
          sub="Consecutive days with calories logged"
          value="18 days"
        />
        <Row label="Days with a weigh-in" value={54} />
      </Card>
    </Section>
  </Page>
);

export const Untitled = () => (
  <Page>
    <Section>
      <Card>
        <Row label="Trend" sub="7-day trailing" value="85.2 kg" />
      </Card>
    </Section>
  </Page>
);

/** The rhythm between stacked sections -- 22px above each, and the title in
 *  small caps sitting outside the card. */
export const Stacked = () => (
  <Page>
    <Section title="Against the plan">
      <Card>
        <Row label="Pace" sub="0.3 kg ahead of the line" value="+0.3 kg" />
      </Card>
    </Section>
    <Section title="Recent days">
      <Card>
        <Row label="7 Sep" sub="Withings" value="85.1 kg" />
        <Row label="6 Sep" sub="Withings" value="85.4 kg" />
      </Card>
    </Section>
  </Page>
);
