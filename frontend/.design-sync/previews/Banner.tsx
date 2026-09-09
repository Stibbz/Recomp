import { Banner } from "health-frontend";

export const Plain = () => (
  <Banner>Your phone has not pushed data for 3 days.</Banner>
);

export const Dismissible = () => (
  <Banner onDismiss={() => {}}>
    Six days in August had no weigh-in. They are excluded from the estimate
    until you add one.
  </Banner>
);

export const WaterWarning = () => (
  <Banner onDismiss={() => {}}>
    Two readings this week sit well above the trend. That is usually water, not
    fat — the estimate will settle on its own.
  </Banner>
);
