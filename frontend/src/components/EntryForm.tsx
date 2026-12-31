import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, explain } from "../api/client";
import type { Angle, Checkin, Photo, ProgressEntry } from "../api/types";
import { periodText } from "../lib/checkin";
import { isDay, showDay, today } from "../lib/dates";
import { RESTORED, useDraft, writeDraft } from "../lib/draft";
import { BICEPS, BODYFAT, GIRTH, WEIGHT, parseNum, problem, type Range } from "../lib/number";
import { shrink } from "../lib/photo";
import { photoUrl } from "../lib/photo-url";
import { useToast } from "./Toast";
import {
  Actions,
  Button,
  Disclosure,
  Field,
  Icon,
  LinkButton,
  NavBar,
  NumberField,
  Section,
  focusFirstError,
  plural,
  useEscape,
} from "./ui";

/* A check-in: what the tape and the scale said, and up to one photo per angle.
 * Deliberately not a daily log: the daily rows are a machine feed the phone
 * overwrites nightly, and these are typed by hand and never touched by ingest.
 *
 * Photos need an entry id to hang from, so a new entry is created the moment the
 * first photo is chosen rather than making people save twice. The server upserts
 * on the date, so that create and the later save are the same row.
 *
 * Opened from a mandatory check-in, the date and the weight arrive filled in: the
 * app knows both, and asking someone to retype a number it holds is how a
 * two-minute job starts feeling like paperwork. */

const ANGLES: { id: Angle; label: string }[] = [
  { id: "front", label: "Front" },
  { id: "side", label: "Side" },
  { id: "back", label: "Back" },
];

const NUMBERS = ["weight_kg", "waist_cm", "chest_cm", "biceps_cm", "bodyfat_pct"] as const;
type NumberKey = (typeof NUMBERS)[number];

const RANGE: Record<NumberKey, Range> = {
  weight_kg: WEIGHT,
  waist_cm: GIRTH,
  chest_cm: GIRTH,
  biceps_cm: BICEPS,
  bodyfat_pct: BODYFAT,
};

type Values = Record<NumberKey, string> & { date: string; notes: string };

interface Draft {
  values: Values;
  /** The row already made to hold a photo, when there is one. */
  entryId: number | null;
  /** The version being edited, so a change made elsewhere is noticed. */
  version: string | null;
}

const str = (v: number | null | undefined) =>
  v === null || v === undefined ? "" : String(v);

function start(entry: ProgressEntry | null, checkin: Checkin | null): Draft {
  // A date in the future is refused: a check-in due on Friday and made on
  // Wednesday is Wednesday's.
  const planned = checkin !== null && checkin.date < today() ? checkin.date : today();
  // The trend carries more decimals than a scale does.
  const measured =
    checkin === null || checkin.measured_weight_kg === null
      ? null
      : Math.round(checkin.measured_weight_kg * 10) / 10;
  return {
    values: {
      date: entry?.date ?? planned,
      weight_kg: str(entry ? entry.weight_kg : measured),
      waist_cm: str(entry?.waist_cm),
      chest_cm: str(entry?.chest_cm),
      biceps_cm: str(entry?.biceps_cm),
      bodyfat_pct: str(entry?.bodyfat_pct),
      notes: entry?.notes ?? "",
    },
    entryId: entry?.id ?? null,
    version: entry?.updated_at ?? null,
  };
}

export function EntryForm({
  entry,
  checkin = null,
  entries = [],
  showBodyfat,
  onLeave,
  onReload,
}: {
  entry: ProgressEntry | null;
  /** The mandatory check-in this answers, when it is one. Supplies the date and
   *  the measured weight, and says what the notes are about. */
  checkin?: Checkin | null;
  /** Every check-in, to see that a day already has one. */
  entries?: ProgressEntry[];
  showBodyfat: boolean;
  /** `reopen` is given when there is something to come back to. */
  onLeave: (reopen?: boolean) => void;
  onReload: () => Promise<unknown> | void;
}) {
  const key = `check-in:${entry?.id ?? "new"}${checkin ? `:${checkin.kind}-${checkin.week}` : ""}`;
  const draft = useDraft<Draft>(key, start(entry, checkin));
  const { values } = draft.value;
  // The row a recovered draft was adding photos to may be gone by now.
  useEffect(() => {
    if (entry !== null) return;
    draft.setValue((d) =>
      d.entryId === null || entries.some((e) => e.id === d.entryId)
        ? d
        : { ...d, entryId: null, version: null },
    );
    // Once, on arrival: later the list and this form change together.
  }, []);
  const { toast, removeLater, settle, hidden } = useToast();
  const [photos, setPhotos] = useState<Photo[]>(
    () => entries.find((e) => e.id === draft.value.entryId)?.photos ?? entry?.photos ?? [],
  );
  const [errors, setErrors] = useState<Partial<Record<keyof Values, string | null>>>({});
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState<Angle | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const formId = useId();

  const set = (field: keyof Values, value: string) => {
    draft.setValue((d) => ({ ...d, values: { ...d.values, [field]: value } }));
    if (errors[field]) setErrors((e) => ({ ...e, [field]: null }));
  };

  function check(field: keyof Values): string | null {
    const value = values[field];
    if (field === "notes") return null;
    if (field !== "date") return problem(value, RANGE[field]);
    if (!isDay(value)) return "Enter a date, such as today's";
    if (value > today()) return "Enter a date up to today";
    return value < "2000-01-01" ? "Enter a date after the year 2000" : null;
  }

  const onBlur = (field: keyof Values) => () =>
    setErrors((e) => ({ ...e, [field]: check(field) }));

  /** Only what this form changed. The rest may have been filled in on another
   *  device, or is hidden here (body fat), and is not this form's to erase. */
  function changes(): Record<string, unknown> {
    const before = draft.start.values;
    const fresh = entry === null;
    const body: Record<string, unknown> = {};
    if (fresh || values.date !== before.date) body.date = values.date;
    for (const field of NUMBERS) {
      if (fresh ? values[field].trim() !== "" : values[field] !== before[field]) {
        body[field] = parseNum(values[field]);
      }
    }
    if (fresh ? values.notes.trim() !== "" : values.notes !== before.notes) {
      body.notes = values.notes.trim() || null;
    }
    return body;
  }

  async function upload(angle: Angle, file: File) {
    setFailed(null);
    const wrongDate = check("date");
    if (wrongDate) {
      setErrors((e) => ({ ...e, date: wrongDate }));
      focusFirstError(form.current);
      return;
    }
    setUploading(angle);
    try {
      await settle();
      let id = draft.value.entryId;
      if (id === null) {
        const made = await api.post<ProgressEntry>("/api/progress", { date: values.date });
        id = made.id;
        setPhotos(made.photos);
        draft.setValue((d) => ({ ...d, entryId: made.id, version: made.updated_at }));
      }
      const body = new FormData();
      body.append("angle", angle);
      // A name is required by the multipart encoder; the server names the file
      // itself from the user, entry and angle.
      body.append("file", await shrink(file), "photo.jpg");
      const photo = await api.postForm<Photo>(`/api/progress/${id}/photos`, body);
      setPhotos((now) => [...now.filter((p) => p.angle !== angle), photo]);
      void onReload();
    } catch (err) {
      setFailed(
        err instanceof ApiError && err.status === 422
          ? `Could not add the ${angle} photo. Choose a JPEG, PNG or HEIC picture.`
          : `Could not add the ${angle} photo. ${explain(err)}`,
      );
    } finally {
      setUploading(null);
    }
  }

  function removePhoto(photo: Photo, label: string) {
    removeLater(`${label} photo deleted`, {
      id: `photo:${photo.id}`,
      failed: "Could not delete the photo",
      commit: async (keepalive) => {
        await api.delete(`/api/photos/${photo.id}`, keepalive);
        setPhotos((now) => now.filter((p) => p.id !== photo.id));
      },
      after: onReload,
    });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy || uploading !== null) return;
    setFailed(null);
    const found = Object.fromEntries(
      (Object.keys(values) as (keyof Values)[]).map((f) => [f, check(f)]),
    );
    setErrors(found);
    if (Object.values(found).some(Boolean)) {
      focusFirstError(form.current);
      return;
    }
    setBusy(true);
    try {
      await settle();
      const { entryId, version } = draft.value;
      if (entryId === null) await api.post("/api/progress", changes());
      else {
        await api.patch(`/api/progress/${entryId}`, {
          ...changes(),
          if_updated_at: version,
        });
      }
      draft.clear();
      await onReload();
      toast("Check-in saved");
      onLeave();
    } catch (err) {
      setBusy(false);
      if (err instanceof ApiError && err.status === 409) {
        if (err.detail === "changed elsewhere") {
          setFailed(
            "Not saved: this check-in was changed somewhere else after you opened it. Reload the page to see that version; what you typed stays here.",
          );
          // The next attempt is made knowingly, on top of the other version.
          draft.setValue((d) => ({ ...d, version: null }));
          return;
        }
        setErrors({ date: "There is already a check-in on this day. Choose another date" });
        focusFirstError(form.current);
        return;
      }
      setFailed(`Could not save the check-in. ${explain(err)}`);
    }
  }

  function leave() {
    const kept = draft.dirty ? draft.value : null;
    draft.clear();
    if (kept !== null) {
      const photosStay = entry === null && kept.entryId !== null;
      toast(photosStay ? "Changes discarded, photos kept" : "Changes discarded", () => {
        writeDraft(key, kept);
        onLeave(true);
      });
    }
    onLeave();
  }

  useEscape(leave);

  function remove() {
    const id = draft.value.entryId;
    if (id === null) return;
    draft.clear();
    removeLater("Check-in deleted", {
      id: `entry:${id}`,
      failed: "Could not delete the check-in",
      commit: (keepalive) => api.delete(`/api/progress/${id}`, keepalive),
      after: onReload,
    });
    onLeave();
  }

  const already =
    draft.value.entryId === null && entries.some((e) => e.date === values.date);
  const shown = photos.filter((p) => !hidden.has(`photo:${p.id}`));

  const number = (field: NumberKey, label: string) => (
    <NumberField
      label={label}
      range={RANGE[field]}
      value={values[field]}
      error={errors[field]}
      onChange={(v) => set(field, v)}
      onBlur={onBlur(field)}
    />
  );

  return (
    <div className="page page-form">
      <NavBar
        title={
          entry ? "Edit check-in" : checkin ? `${checkin.label} check-in` : "New check-in"
        }
        onBack={() => onLeave()}
      />

      <form id={formId} ref={form} onSubmit={save} noValidate>
        <Section>
          <p className="note">
            {checkin !== null && entry === null
              ? `Your plan asks for this one on ${showDay(checkin.date, true)}. The weight comes from your weigh-ins; the tape and the photos are up to you.`
              : "Fill in what you measured. Every field is optional, and a photo on its own is a perfectly good check-in."}
          </p>
          {draft.restored ? <p className="note">{RESTORED}</p> : null}
        </Section>

        <Section title="Measurements">
          <div className="field-pair">
            <Field
              label="Date"
              error={errors.date}
              hint={
                already
                  ? "This day has a check-in. What you fill in here is added to it."
                  : undefined
              }
            >
              {(props) => (
                <input
                  {...props}
                  type="date"
                  max={today()}
                  value={values.date}
                  onChange={(e) => set("date", e.target.value)}
                  onBlur={onBlur("date")}
                />
              )}
            </Field>
            {number("weight_kg", "Weight")}
          </div>
          <div className="field-pair">
            {number("waist_cm", "Waist")}
            {number("chest_cm", "Chest")}
          </div>
          <div className="field-pair">
            {number("biceps_cm", "Biceps")}
          </div>
          {showBodyfat ? (
            <Disclosure
              title="Body fat"
              summary={
                values.bodyfat_pct ? `${values.bodyfat_pct}%` : "not measured"
              }
              open={draft.start.values.bodyfat_pct !== ""}
            >
              {number("bodyfat_pct", "Body fat")}
              <p className="note">
                Home scales and calipers are both wildly imprecise, so read this
                only as a direction over months. Nothing else in the app uses it.
              </p>
            </Disclosure>
          ) : null}
        </Section>

        <Section title="Photos">
          <div className="photo-slots">
            {ANGLES.map(({ id, label }) => (
              <PhotoSlot
                key={id}
                label={label}
                photo={shown.find((p) => p.angle === id) ?? null}
                busy={uploading === id}
                disabled={busy || uploading !== null}
                onPick={(file) => void upload(id, file)}
                onRemove={(photo) => removePhoto(photo, label)}
              />
            ))}
          </div>
          <p className="note">
            A photo is saved as soon as you choose it. It is made smaller on your
            device, and its location is removed.
          </p>
        </Section>

        {/* Not "how the week went": a check-in reports on the stretch since the
            last one, which at a checkpoint is a good deal longer than a week. */}
        <Section title="Notes">
          <Field
            label={
              checkin !== null && checkin.kind !== "start"
                ? `How ${periodText(checkin)} went`
                : "How it is going"
            }
          >
            {(props) => (
              <textarea
                {...props}
                rows={3}
                maxLength={2000}
                value={values.notes}
                onChange={(e) => set("notes", e.target.value)}
              />
            )}
          </Field>
        </Section>
      </form>

      <Actions
        form
        status={failed}
        extra={
          draft.value.entryId !== null ? (
            <Button kind="bare" onClick={remove} disabled={busy}>
              {`Delete${shown.length > 0 ? ` with ${plural(shown.length, "photo")}` : ""}`}
            </Button>
          ) : null
        }
      >
        <Button kind="quiet" onClick={leave} disabled={busy}>
          Cancel
        </Button>
        <Button form={formId} busy={busy} disabled={uploading !== null}>
          Save check-in
        </Button>
      </Actions>
    </div>
  );
}

function PhotoSlot({
  label,
  photo,
  busy,
  disabled,
  onPick,
  onRemove,
}: {
  label: string;
  photo: Photo | null;
  busy: boolean;
  disabled: boolean;
  onPick: (file: File) => void;
  onRemove: (photo: Photo) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const name = label.toLowerCase();

  return (
    <div>
      <button
        type="button"
        className={busy ? "photo-slot-target skeleton" : "photo-slot-target"}
        onClick={() => input.current?.click()}
        disabled={disabled}
        aria-label={photo === null ? `Add the ${name} photo` : `Replace the ${name} photo`}
      >
        {busy ? (
          "Adding…"
        ) : photo === null ? (
          <Icon name="camera" />
        ) : (
          <img src={photoUrl(photo)} alt={`${label} photo`} />
        )}
      </button>
      <div className="photo-slot-meta">
        <span>{label}</span>
        {photo !== null && !disabled ? (
          <LinkButton label={`Delete the ${name} photo`} onClick={() => onRemove(photo)}>
            Delete
          </LinkButton>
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
