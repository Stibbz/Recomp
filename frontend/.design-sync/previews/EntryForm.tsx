import { EntryForm } from "health-frontend";

/* A full-screen form with its own NavBar. It holds all its state locally and
 * only talks to the API on submit, so it renders faithfully in a preview --
 * the photo tiles are the one part that would need a server. */

type Entry = {
  id: number;
  goal_id: number | null;
  date: string;
  weight_kg: number | null;
  bodyfat_pct: number | null;
  waist_cm: number | null;
  chest_cm: number | null;
  notes: string | null;
  photos: never[];
};

const EXISTING: Entry = {
  id: 3,
  goal_id: 1,
  date: "2025-09-01",
  weight_kg: 85.2,
  bodyfat_pct: 18.4,
  waist_cm: 88.5,
  chest_cm: 104.0,
  notes: "Felt flat all week — travel, and the sleep was rubbish.",
  photos: [],
};

const noop = () => {};

/** A new entry: today's date prefilled, everything else waiting. */
export const New = () => (
  <EntryForm
    entry={null}
    showBodyfat
    onDone={noop}
    onCancel={noop}
    onReload={noop}
  />
);

/** Editing an existing entry, every measurement filled in. */
export const Editing = () => (
  <EntryForm
    entry={EXISTING}
    showBodyfat
    onDone={noop}
    onCancel={noop}
    onReload={noop}
  />
);

/** `showBodyfat` off omits the collapsed "Body fat" disclosure entirely -- it
 *  is a per-user setting, not a disabled input. When on, the field ships
 *  collapsed rather than absent: it is off the eye line by default and feeds
 *  none of the encouraging metrics either way. */
export const WithoutBodyfat = () => (
  <EntryForm
    entry={EXISTING}
    showBodyfat={false}
    onDone={noop}
    onCancel={noop}
    onReload={noop}
  />
);
