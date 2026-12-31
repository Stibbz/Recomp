import { Compare } from "health-frontend";

/* Compare is a full screen, not a part -- it brings its own NavBar. The photo
 * wipe reads `/api/photos/<id>`, which no preview can serve, so the state that
 * renders truthfully here is the empty one. The two-photo cell below shows the
 * real chrome (angle chips, wipe slider, Then/Now pickers) with the images
 * standing in as their alt text. */

type Photo = {
  id: number;
  angle: "front" | "side" | "back";
  width: number | null;
  height: number | null;
  bytes: number | null;
  created_at: string;
};

type Entry = {
  id: number;
  goal_id: number | null;
  date: string;
  weight_kg: number | null;
  bodyfat_pct: number | null;
  waist_cm: number | null;
  chest_cm: number | null;
  biceps_cm: number | null;
  updated_at: string;
  notes: string | null;
  photos: Photo[];
};

const entry = (
  id: number,
  date: string,
  weight_kg: number,
  photos: Photo[],
): Entry => ({
  id,
  goal_id: 1,
  date,
  weight_kg,
  bodyfat_pct: null,
  waist_cm: null,
  chest_cm: null,
  biceps_cm: null,
  updated_at: `${date}T08:00:00`,
  notes: null,
  photos,
});

/** The state anyone sees first: entries exist, none of them carry a photo. */
export const NoPhotos = () => (
  <Compare
    entries={[
      entry(1, "2025-07-07", 88.4, []),
      entry(2, "2025-08-04", 86.6, []),
      entry(3, "2025-09-01", 85.2, []),
    ]}
    onBack={() => {}}
  />
);

/* The loaded two-photo state is deliberately NOT previewed. Both <img>s point
 * at /api/photos/<id>, which nothing can serve here, and the two unloadable
 * images collapse their alt text on top of each other into an unreadable
 * overlap -- a card that reads as broken rather than as this component. The
 * wipe is worth looking at in the running app instead. */
