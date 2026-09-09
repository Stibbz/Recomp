import { NavBar } from "health-frontend";

export const Plain = () => <NavBar title="Progress" />;

export const WithAction = () => (
  <NavBar
    title="Progress"
    action={
      <button type="button" className="nav-action">
        Add entry
      </button>
    }
  />
);

export const Compare = () => (
  <NavBar
    title="Compare"
    action={
      <button type="button" className="nav-action">
        Done
      </button>
    }
  />
);
