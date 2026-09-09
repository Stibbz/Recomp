import { useState } from "react";
import type { Angle, ProgressEntry } from "../api/types";
import { Card, Empty, NavBar, Section, fmt } from "./ui";

/* Two photos of the same angle, one wiping across the other.
 *
 * A side-by-side pair is the obvious layout and it is the wrong one on a phone:
 * two 40%-width images of the same person, months apart, look like two pictures
 * of the same person. Overlaying them so the same body part sits in the same
 * place is what makes the difference legible — the eye compares an edge, not two
 * thumbnails.
 *
 * The default pair is the earliest and the latest entry that both have the
 * angle, which is the comparison anyone opening this screen wants first. */

const LABEL: Record<Angle, string> = {
  front: "Front",
  side: "Side",
  back: "Back",
};

function photoFor(entry: ProgressEntry | undefined, angle: Angle) {
  return entry?.photos.find((p) => p.angle === angle) ?? null;
}

export function Compare({
  entries,
  onClose,
}: {
  entries: ProgressEntry[];
  onClose: () => void;
}) {
  // Oldest first: this screen reads left to right, then and now.
  const ordered = [...entries].sort((a, b) => a.date.localeCompare(b.date));
  const angles = (["front", "side", "back"] as Angle[]).filter((a) =>
    ordered.some((e) => photoFor(e, a) !== null),
  );

  const [angle, setAngle] = useState<Angle>(angles[0] ?? "front");
  const withAngle = ordered.filter((e) => photoFor(e, angle) !== null);

  const [leftId, setLeftId] = useState<number | null>(null);
  const [rightId, setRightId] = useState<number | null>(null);
  const [position, setPosition] = useState(50);

  const left =
    withAngle.find((e) => e.id === leftId) ?? withAngle[0] ?? undefined;
  const right =
    withAngle.find((e) => e.id === rightId) ??
    withAngle[withAngle.length - 1] ??
    undefined;

  const leftPhoto = photoFor(left, angle);
  const rightPhoto = photoFor(right, angle);

  return (
    <>
      <NavBar
        title="Compare"
        action={
          <button type="button" className="nav-action" onClick={onClose}>
            Done
          </button>
        }
      />

      {angles.length === 0 ? (
        <Section>
          <Card>
            <Empty title="No photos yet">
              Add a photo to two entries and this screen wipes one across the
              other.
            </Empty>
          </Card>
        </Section>
      ) : (
        <>
          {angles.length > 1 ? (
            <Section>
              <div className="chip-row">
                {angles.map((a) => (
                  <button
                    key={a}
                    type="button"
                    className="chip"
                    aria-pressed={angle === a}
                    onClick={() => {
                      setAngle(a);
                      // The pair is per angle; a stale id would silently fall
                      // back to the defaults anyway, so clear it explicitly.
                      setLeftId(null);
                      setRightId(null);
                    }}
                  >
                    {LABEL[a]}
                  </button>
                ))}
              </div>
            </Section>
          ) : null}

          <Section>
            <Card>
              {leftPhoto === null || rightPhoto === null ? (
                <Empty title="One photo at this angle">
                  A comparison needs two. Add this angle to another entry.
                </Empty>
              ) : (
                <>
                  <div className="compare">
                    <img
                      className="compare-base"
                      src={`/api/photos/${rightPhoto.id}`}
                      alt={`${LABEL[angle]} photo from ${fmt.date(right!.date)}`}
                    />
                    <img
                      className="compare-overlay"
                      style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
                      src={`/api/photos/${leftPhoto.id}`}
                      alt={`${LABEL[angle]} photo from ${fmt.date(left!.date)}`}
                    />
                    <div className="compare-divider" style={{ left: `${position}%` }} />
                    <input
                      className="compare-range"
                      type="range"
                      min={0}
                      max={100}
                      value={position}
                      onChange={(e) => setPosition(Number(e.target.value))}
                      aria-label="Wipe between the two photos"
                    />
                  </div>
                  <div className="compare-labels">
                    <span>{fmt.date(left!.date)}</span>
                    <span>{fmt.date(right!.date)}</span>
                  </div>
                </>
              )}
            </Card>
          </Section>

          <Section title="Then">
            <Card>
              <EntryPicker
                entries={withAngle}
                selectedId={left?.id ?? null}
                onSelect={setLeftId}
              />
            </Card>
          </Section>

          <Section title="Now">
            <Card>
              <EntryPicker
                entries={withAngle}
                selectedId={right?.id ?? null}
                onSelect={setRightId}
              />
            </Card>
          </Section>
        </>
      )}
    </>
  );
}

function EntryPicker({
  entries,
  selectedId,
  onSelect,
}: {
  entries: ProgressEntry[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  return (
    <div className="picker-row">
      {entries.map((e) => (
        <button
          key={e.id}
          type="button"
          className="chip"
          aria-pressed={selectedId === e.id}
          onClick={() => onSelect(e.id)}
        >
          {fmt.date(e.date)}
        </button>
      ))}
    </div>
  );
}
