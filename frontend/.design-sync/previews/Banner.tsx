import { Banner, LinkButton } from "health-frontend";

export const Plain = () => (
  <Banner>Your phone has not pushed data for 3 days.</Banner>
);

export const Dismissible = () => (
  <Banner actions={<LinkButton onClick={() => {}}>Hide for a day</LinkButton>}>
    Six days in August had no weigh-in. They are excluded from the estimate
    until you add one.
  </Banner>
);

export const WaterWarning = () => (
  <Banner actions={<LinkButton onClick={() => {}}>Hide for a day</LinkButton>}>
    Two readings this week sit well above the trend. That is usually water, not
    fat — the estimate will settle on its own.
  </Banner>
);
