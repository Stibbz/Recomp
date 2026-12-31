import { useState } from "react";
import { api, explain } from "../api/client";
import type { Me } from "../api/types";
import { useToast } from "./Toast";
import { Switch } from "./ui";

/* The switch between the real dataset and a throwaway copy (development aid).
 *
 * Off, it is one row on the Data page. On, it is a strip across the top of every
 * page that says so and is also the way out: a separate sign with the way back
 * three screens away is how people end up typing real weigh-ins into a sandbox.
 * The red is a thin edge and a word, and it is within §8.1: made-up numbers that
 * look real are a data-quality condition, not a judgement about a weight. */

function useTestData(onChanged: () => Promise<unknown> | void) {
  const { toast, settle } = useToast();
  const [busy, setBusy] = useState(false);
  const turn = async (on: boolean) => {
    if (busy) return;
    setBusy(true);
    try {
      // Anything still waiting to be deleted belongs to the data on screen now.
      await settle();
      await api.post<Me>("/api/me/sandbox", { enabled: on });
      // Every number on screen belongs to the other set, so all of it reloads.
      await onChanged();
    } catch (err) {
      toast(`Could not switch the test data ${on ? "on" : "off"}. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  };
  return { busy, turn };
}

export function TestDataStrip({ onChanged }: { onChanged: () => Promise<unknown> | void }) {
  const { busy, turn } = useTestData(onChanged);
  return (
    <div className="strip strip-test" role="status">
      <span>
        <strong>Test data.</strong> Your real data is not shown or changed.
      </span>
      <button
        type="button"
        className="link link-line"
        onClick={() => void turn(false)}
      >
        {busy ? "Switching…" : "Show my real data"}
      </button>
    </div>
  );
}

export function TestDataRow({
  active,
  onChanged,
}: {
  active: boolean;
  onChanged: () => Promise<unknown> | void;
}) {
  const { turn } = useTestData(onChanged);
  return (
    <Switch
      label="Show test data"
      sub="Swaps in a made-up set to try things on. Your real data stays as it is."
      checked={active}
      onChange={(on) => void turn(on)}
    />
  );
}
