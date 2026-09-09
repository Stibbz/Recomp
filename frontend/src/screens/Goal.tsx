import type { Me } from "../api/types";
import { Card, Empty, NavBar, Row, Section, fmt } from "../components/ui";

export function GoalScreen({
  me,
  onSettings,
}: {
  me: Me;
  onSettings: () => void;
}) {
  const goal = me.active_goal;

  return (
    <>
      <NavBar
        title="Goal"
        action={
          <button
            type="button"
            className="nav-action"
            onClick={onSettings}
            aria-label="Settings"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="12" r="3.2" stroke="currentColor" strokeWidth="1.7" />
              <path
                d="M12 2.8v2.4M12 18.8v2.4M21.2 12h-2.4M5.2 12H2.8M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7M18.5 18.5l-1.7-1.7M7.2 7.2 5.5 5.5"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinecap="round"
              />
            </svg>
          </button>
        }
      />

      <Section>
        <Card>
          {goal === null ? (
            <Empty title="No goal yet">
              A goal is a start weight and date, a target, and the checkpoints in
              between. The chart draws its line through your own checkpoints
              rather than a fixed weekly rate, so the targets you set are the
              ones it holds you to.
            </Empty>
          ) : (
            <>
              <Row label="Started" value={fmt.date(goal.start_date)} />
              <Row label="Start weight" value={fmt.kg(goal.start_weight_kg)} />
              <Row label="Target" value={fmt.kg(goal.target_weight_kg)} />
              <Row label="Target date" value={fmt.date(goal.target_date)} />
            </>
          )}
        </Card>
      </Section>

      {goal === null ? (
        <Section>
          <p className="note">
            The goal editor arrives next. Everything about a goal stays editable
            afterwards — start weight, targets and dates — so nothing has to be
            right first time.
          </p>
        </Section>
      ) : null}
    </>
  );
}
