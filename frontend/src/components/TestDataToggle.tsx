import { useState } from "react";
import { api } from "../api/client";
import type { Me } from "../api/types";

/* The switch between the real dataset and a throwaway copy (development aid).
 *
 * It is a control rather than a banner because the two jobs are the same job:
 * the thing that tells you where you are is the thing that gets you out. A
 * separate strip saying "test data" with the way back buried three screens
 * away is how people end up typing real weigh-ins into a sandbox.
 *
 * Filled red when live, an outline when not. Red is deliberate and within
 * §8.1 -- fake numbers presented as real is a data-quality condition, not a
 * judgement about a weight.
 */
export function TestDataToggle({
  active,
  onToggled,
}: {
  active: boolean;
  /** Everything on screen belongs to the other dataset now, so the caller has
   *  to refetch rather than patch a field. */
  onToggled: () => void;
}) {
  const [busy, setBusy] = useState(false);

  async function toggle() {
    setBusy(true);
    try {
      await api.post<Me>("/api/me/sandbox", { enabled: !active });
      onToggled();
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      className={active ? "test-toggle test-toggle-on" : "test-toggle"}
      onClick={() => void toggle()}
      disabled={busy}
      aria-pressed={active}
      title={
        active
          ? "Showing test data. Tap to return to your real data."
          : "Switch to a throwaway copy of your data."
      }
    >
      TEST DATA
    </button>
  );
}
