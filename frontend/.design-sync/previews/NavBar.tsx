import { NavBar } from "health-frontend";

export const Plain = () => <NavBar title="Progress" />;

export const WithSettings = () => (
  <NavBar title="Progress" onSettings={() => {}} />
);

export const WithBack = () => (
  <NavBar title="Compare photos" onBack={() => {}} />
);
