// Design-system entry for /design-sync. The app has no library build, so this
// barrel is the export surface the converter bundles into window.HealthUI.
// Screens are deliberately excluded -- they are /api/metrics-driven page
// compositions, not reusable parts. `fmt` and `windowPoints` are utilities,
// not components, and would only add noise to the component index.

// tokens.css rides in through the JS module graph so esbuild emits it into
// _ds_bundle.css FIRST; cfg.cssEntry (app.css) is then appended after it.
// That order matters -- app.css consumes these custom properties -- and it
// keeps tokens tracking source with no copied file to go stale.
import "../src/styles/tokens.css";

export {
  Actions,
  Button,
  Confirm,
  Disclosure,
  Field,
  Icon,
  IconButton,
  LinkButton,
  NumberField,
  Segments,
  Switch,
  NavBar,
  Section,
  Card,
  Row,
  ConfidenceDot,
  InfoButton,
  Banner,
  Empty,
  Meter,
} from "../src/components/ui";
export { ToastProvider } from "../src/components/Toast";

export { Sparkline } from "../src/components/charts/Sparkline";
export { TdeeChart } from "../src/components/charts/TdeeChart";
export { TrendChart } from "../src/components/charts/TrendChart";
export { PlanChart } from "../src/components/charts/PlanChart";

export { Compare } from "../src/components/Compare";
export { EntryForm } from "../src/components/EntryForm";
export { GoalForm } from "../src/components/GoalForm";
