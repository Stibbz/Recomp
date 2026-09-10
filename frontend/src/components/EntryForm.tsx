import { useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Angle, Checkin, Photo, ProgressEntry } from "../api/types";
import { periodText } from "../lib/checkin";
import { shrink } from "../lib/photo";
import { Card, NavBar, Section } from "./ui";

/* A check-in: what the tape and the scale said, and up to one photo per angle.
 * Deliberately not a daily log — the daily rows are a machine feed the phone
 * overwrites nightly, and these are typed by hand and never touched by ingest.
 *
 * Photos need an entry id to hang from, so a brand-new entry is created the
 * moment the first photo is chosen rather than making people save twice. The
 * server upserts on the date, so that create and the later save are the same
 * row.
 *
 * Opened from a mandatory check-in, the date and the weight arrive already
 * filled: the app knows both, and asking someone to retype a number it holds is
 * how a two-minute job starts feeling like paperwork. */

const ANGLES: { id: Angle; label: string }[] = [
  { id: "front", label: "Front" },
  { id: "side", label: "Side" },
  { id: "back", label: "Back" },
];

function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function showDate(day: string): string {
  return new Date(day + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
  });
}

function num(value: string): number | null {
  const parsed = Number(value);
  return value.trim() === "" || !Number.isFinite(parsed) ? null : parsed;
}

function str(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

/** The trend carries more decimals than a scale does; a prefilled weight should
 *  look like something a person could have read off one. */
function roundKg(value: number | null): number | null {
  return value === null ? null : Math.round(value * 10) / 10;
}

export function EntryForm({
  entry,
  checkin = null,
  showBodyfat,
  onDone,
  onCancel,
  onReload,
}: {
  entry: ProgressEntry | null;
  /** The mandatory check-in this is answering, when it is one. Supplies the
   *  date and the measured weight, and says what the notes are about. */
  checkin?: Checkin | null;
  showBodyfat: boolean;
  onDone: () => void;
  onCancel: () => void;
  /** Photos save as they are chosen, so the list behind this screen is already
   *  stale before the form is dismissed. */
  onReload: () => void;
}) {
  const [current, setCurrent] = useState<ProgressEntry | null>(entry);
  const [date, setDate] = useState(
    entry?.date ?? checkin?.date ?? iso(new Date()),
  );
  const [weight, setWeight] = useState(
    str(entry?.weight_kg ?? roundKg(checkin?.measured_weight_kg ?? null)),
  );
  const [bodyfat, setBodyfat] = useState(str(entry?.bodyfat_pct ?? null));
  const [waist, setWaist] = useState(str(entry?.waist_cm ?? null));
  const [chest, setChest] = useState(str(entry?.chest_cm ?? null));
  const [biceps, setBiceps] = useState(str(entry?.biceps_cm ?? null));
  const [notes, setNotes] = useState(entry?.notes ?? "");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState<Angle | null>(null);
  const [nonce, setNonce] = useState<Partial<Record<Angle, number>>>({});
  const [error, setError] = useState<string | null>(null);

  const body = () => ({
    date,
    weight_kg: num(weight),
    bodyfat_pct: showBodyfat ? num(bodyfat) : null,
    waist_cm: num(waist),
    chest_cm: num(chest),
    biceps_cm: num(biceps),
    notes: notes.trim() === "" ? null : notes.trim(),
  });

  /** The row a photo can be attached to, creating it if this is a new entry. */
  async function ensureEntry(): Promise<ProgressEntry> {
    if (current !== null) return current;
    const created = await api.post<ProgressEntry>("/api/progress", body());
    setCurrent(created);
    return created;
  }

  async function upload(angle: Angle, file: File) {
    setError(null);
    setUploading(angle);
    try {
      const target = await ensureEntry();
      const form = new FormData();
      form.append("angle", angle);
      // A name is required by the multipart encoder; the server names the file
      // itself from the user, entry and angle.
      form.append("file", await shrink(file), "photo.jpg");
      const photo = await api.postForm<Photo>(
        `/api/progress/${target.id}/photos`,
        form,
      );
      setCurrent({
        ...target,
        photos: [...target.photos.filter((p) => p.angle !== angle), photo],
      });
      // Replacing an angle keeps the photo id, and the response is cacheable for
      // a day — without a buster the slot would keep showing the old image.
      setNonce((n) => ({ ...n, [angle]: Date.now() }));
      onReload();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? "The server would not take that image."
          : "Could not upload that photo.",
      );
    } finally {
      setUploading(null);
    }
  }

  async function removePhoto(photoId: number) {
    setError(null);
    setBusy(true);
    try {
      await api.delete(`/api/photos/${photoId}`);
      setCurrent((c) =>
        c === null ? c : { ...c, photos: c.photos.filter((p) => p.id !== photoId) },
      );
      onReload();
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setError(null);
    setBusy(true);
    try {
      if (current === null) {
        await api.post("/api/progress", body());
      } else {
        await api.patch(`/api/progress/${current.id}`, body());
      }
      onDone();
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 409
          ? "There is already a check-in on that date."
          : "Could not save that. Check the numbers and try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (current === null) return;
    setBusy(true);
    try {
      await api.delete(`/api/progress/${current.id}`);
      onDone();
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <NavBar
        title={
          entry
            ? "Edit check-in"
            : checkin
              ? `${checkin.label} check-in`
              : "New check-in"
        }
        action={
          <button type="button" className="nav-action" onClick={onCancel}>
            Cancel
          </button>
        }
      />

      {checkin !== null && entry === null ? (
        <Section>
          <p className="note" style={{ textAlign: "left" }}>
            Your plan asks for this one on {showDate(checkin.date)}. The weight
            is already filled from your weigh-ins — the tape and the photos are
            the part only you can do.
          </p>
        </Section>
      ) : null}

      <Section title="Measurements">
        <Card>
          <Field label="Date">
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </Field>
          <Field label="Weight" unit="kg">
            <input
              type="number"
              inputMode="decimal"
              step="0.1"
              value={weight}
              onChange={(e) => setWeight(e.target.value)}
            />
          </Field>
          <Field label="Waist" unit="cm">
            <input
              type="number"
              inputMode="decimal"
              step="0.5"
              value={waist}
              onChange={(e) => setWaist(e.target.value)}
            />
          </Field>
          <Field label="Chest" unit="cm">
            <input
              type="number"
              inputMode="decimal"
              step="0.5"
              value={chest}
              onChange={(e) => setChest(e.target.value)}
            />
          </Field>
          <Field label="Biceps" unit="cm">
            <input
              type="number"
              inputMode="decimal"
              step="0.5"
              value={biceps}
              onChange={(e) => setBiceps(e.target.value)}
            />
          </Field>
        </Card>
        <p className="note">
          Every field is optional. A photo on its own is a perfectly good
          check-in.
        </p>
      </Section>

      {/* Collapsed rather than absent (§12.3): it is off by default in the eye
          line, and it feeds none of the encouraging metrics either way. */}
      {showBodyfat ? (
        <Section>
          <details className="disclosure">
            <summary>Body fat</summary>
            <Card>
              <Field label="Body fat" unit="%">
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.1"
                  value={bodyfat}
                  onChange={(e) => setBodyfat(e.target.value)}
                />
              </Field>
            </Card>
            <p className="note">
              Home scales and calipers are both wildly imprecise, so this is only
              worth reading as a direction over months. Nothing else in the app
              uses it.
            </p>
          </details>
        </Section>
      ) : null}

      <Section title="Photos">
        <div className="photo-slots">
          {ANGLES.map(({ id, label }) => (
            <PhotoSlot
              key={id}
              label={label}
              photoId={current?.photos.find((p) => p.angle === id)?.id ?? null}
              version={nonce[id]}
              busy={uploading === id}
              disabled={busy || uploading !== null}
              onPick={(file) => void upload(id, file)}
              onRemove={(photoId) => void removePhoto(photoId)}
            />
          ))}
        </div>
        <p className="note">
          Resized on the phone before they leave it, and stripped of location
          data on the way in.
        </p>
      </Section>

      {/* Not "how the week went": a check-in reports on the stretch since the
          last one, which at a checkpoint is a good deal longer than a week. */}
      <Section title="Notes">
        <input
          type="text"
          value={notes}
          placeholder={
            checkin !== null
              ? `How ${periodText(checkin)} went — optional`
              : "How the last stretch went — optional"
          }
          onChange={(e) => setNotes(e.target.value)}
        />
      </Section>

      {error ? (
        <Section>
          <p className="note">{error}</p>
        </Section>
      ) : null}

      <Section>
        <button className="btn" type="button" onClick={save} disabled={busy}>
          {busy ? "Saving…" : "Save check-in"}
        </button>
      </Section>

      {current !== null ? (
        <Section>
          <button
            className="btn btn-danger"
            type="button"
            onClick={remove}
            disabled={busy}
          >
            Delete check-in
          </button>
          <p className="note">
            Removes this date's measurements and its photos. Your weigh-ins and
            calorie logs are untouched.
          </p>
        </Section>
      ) : null}
    </>
  );
}

function PhotoSlot({
  label,
  photoId,
  version,
  busy,
  disabled,
  onPick,
  onRemove,
}: {
  label: string;
  photoId: number | null;
  version?: number;
  busy: boolean;
  disabled: boolean;
  onPick: (file: File) => void;
  onRemove: (photoId: number) => void;
}) {
  const input = useRef<HTMLInputElement>(null);

  return (
    <div className="photo-slot">
      <button
        type="button"
        className="photo-slot-target"
        onClick={() => input.current?.click()}
        disabled={disabled}
        aria-label={photoId === null ? `Add the ${label} photo` : `Replace the ${label} photo`}
      >
        {photoId === null ? (
          <span className="photo-slot-empty">{busy ? "…" : "+"}</span>
        ) : (
          <img
            src={`/api/photos/${photoId}${version ? `?v=${version}` : ""}`}
            alt={`${label} photo`}
          />
        )}
      </button>
      <div className="photo-slot-meta">
        <span>{label}</span>
        {photoId !== null ? (
          <button
            type="button"
            className="link"
            onClick={() => onRemove(photoId)}
            disabled={disabled}
          >
            Remove
          </button>
        ) : null}
      </div>
      <input
        ref={input}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          // Cleared so that picking the same file twice fires a change event.
          e.target.value = "";
          if (file) onPick(file);
        }}
      />
    </div>
  );
}

function Field({
  label,
  unit,
  children,
}: {
  label: string;
  unit?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="row row-field">
      <span className="row-label">{label}</span>
      <span className="row-input">
        {children}
        {unit ? <span className="row-sub">{unit}</span> : null}
      </span>
    </label>
  );
}
