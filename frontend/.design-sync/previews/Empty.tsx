import { Card, Empty } from "health-frontend";

export const TitleOnly = () => (
  <Card>
    <Empty title="Nothing yet" />
  </Card>
);

export const WithBody = () => (
  <Card>
    <Empty title="Building your trend">
      2 readings so far. The trend needs three inside a seven-day window before
      it means anything — daily scale weight on its own is mostly water.
    </Empty>
  </Card>
);

export const NoGoal = () => (
  <Card>
    <Empty title="No goal set">
      Set one on the Goal tab and this screen gains a target line to measure
      against.
    </Empty>
  </Card>
);
