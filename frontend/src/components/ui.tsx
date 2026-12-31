import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  type CSSProperties,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import type { Confidence } from "../api/types";
import { problem, type Range } from "../lib/number";
import { showDay } from "../lib/dates";

/* ---------- icons: one set, one weight, each used for one thing ---------- */

const PATHS = {
  back: <path d="M15 5l-7 7 7 7" />,
  chevron: <path d="M9 6l6 6-6 6" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  camera: (
    <>
      <path d="M4 8h3l1.5-2.5h7L17 8h3v11H4z" />
      <circle cx="12" cy="13" r="3.4" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M10.4 3h3.2l.5 2.5 1.7.9 2.4-.9 1.6 2.8-1.9 1.7v2l1.9 1.7-1.6 2.8-2.4-.9-1.7.9-.5 2.5h-3.2l-.5-2.5-1.7-.9-2.4.9-1.6-2.8L6.1 13v-2L4.2 9.3l1.6-2.8 2.4.9 1.7-.9z" />
    </>
  ),
  progress: <path d="M4 17.5L9.5 12l3.5 3.5L20 8" />,
  tdee: (
    <>
      <path d="M5.5 18a8.5 8.5 0 1 1 13 0" />
      <path d="M12 13l3.5-4" />
    </>
  ),
  goal: (
    <>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  data: (
    <>
      <rect x="4" y="5" width="16" height="14" rx="1.5" />
      <path d="M4 10h16M10 10v9" />
    </>
  ),
};

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  );
}

export function IconButton({
  icon,
  label,
  onClick,
}: {
  icon: IconName;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="icon-btn"
      onClick={onClick}
      aria-label={label}
      title={label}
    >
      <Icon name={icon} />
    </button>
  );
}

/* ---------- page furniture ---------- */

export function NavBar({
  title,
  onBack,
  onSettings,
}: {
  title: string;
  /** Puts the arrow top left; only on pages that sit under another. */
  onBack?: () => void;
  /** Puts the gear top right, the same place on every tab. */
  onSettings?: () => void;
}) {
  return (
    <header className="nav">
      {onBack ? <IconButton icon="back" label="Back" onClick={onBack} /> : null}
      <h1 tabIndex={-1}>{title}</h1>
      {onSettings ? (
        <IconButton icon="settings" label="Settings" onClick={onSettings} />
      ) : null}
    </header>
  );
}

export function Section({
  title,
  action,
  children,
}: {
  title?: string;
  /** Sits on the title's line, such as an info button. */
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="section">
      {title || action ? (
        <div className="section-head">
          {title ? <h2 className="section-title">{title}</h2> : <span />}
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** A run of related rows. Space does the grouping: there is no box. */
export function Card({ children }: { children: ReactNode }) {
  return <div className="card">{children}</div>;
}

export function Row({
  label,
  value,
  sub,
}: {
  label: ReactNode;
  value?: ReactNode;
  sub?: ReactNode;
}) {
  return (
    <div className="row">
      <div className="row-label">
        {label}
        {sub ? <span className="row-sub">{sub}</span> : null}
      </div>
      {value !== undefined ? (
        <div className="row-value num">{value}</div>
      ) : null}
    </div>
  );
}

/** Where the bottom row lives. Without one (a preview, a test) it stays inline. */
export const ActionsSlot = createContext<HTMLElement | null>(null);

/** The bottom row: pass the main button last, with Cancel just before it. */
export function Actions({
  children,
  extra,
  status,
  form = false,
}: {
  children?: ReactNode;
  /** Quieter actions, bottom left. */
  extra?: ReactNode;
  /** What the last attempt came to, above the buttons. */
  status?: ReactNode;
  form?: boolean;
}) {
  const slot = useContext(ActionsSlot);
  const row = (
    <div className={form ? "actions actions-form" : "actions"}>
      {status ? (
        <p className="actions-status error-text" role="alert">
          {status}
        </p>
      ) : null}
      <div className="actions-extra">{extra}</div>
      {children}
    </div>
  );
  return slot ? createPortal(row, slot) : row;
}

export function Button({
  children,
  kind = "main",
  busy = false,
  disabled = false,
  form,
  onClick,
}: {
  children: ReactNode;
  kind?: "main" | "quiet" | "bare";
  /** Shows a moving bar and ignores presses until the work is done. */
  busy?: boolean;
  disabled?: boolean;
  /** Submits the form with this id instead of running onClick. */
  form?: string;
  onClick?: () => void;
}) {
  return (
    <button
      type={form ? "submit" : "button"}
      form={form}
      className={kind === "main" ? "btn" : `btn btn-${kind}`}
      disabled={disabled}
      aria-busy={busy || undefined}
      onClick={(e: MouseEvent) => {
        if (busy) e.preventDefault();
        else onClick?.();
      }}
    >
      {children}
    </button>
  );
}

/* ---------- choices ---------- */

/** One of a few. A single highlight slides to the choice. */
export function Segments<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const i = Math.max(0, options.findIndex((o) => o.value === value));
  return (
    <div
      className="segments"
      role="group"
      aria-label={label}
      style={{ "--i": i, "--n": options.length } as CSSProperties}
    >
      <span className="segments-mark" aria-hidden="true" />
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Switch({
  label,
  sub,
  checked,
  onChange,
}: {
  label: string;
  sub?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const id = useId();
  return (
    <div className="row row-switch">
      <span className="row-label">
        <span id={id}>{label}</span>
        {sub ? <span className="row-sub">{sub}</span> : null}
      </span>
      <button
        type="button"
        role="switch"
        className="switch"
        aria-checked={checked}
        aria-labelledby={id}
        onClick={() => onChange(!checked)}
      />
    </div>
  );
}

/* ---------- fields ---------- */

export function Field({
  label,
  optional = false,
  hint,
  error,
  children,
}: {
  label: string;
  optional?: boolean;
  /** Under the field, until an error takes its place. */
  hint?: ReactNode;
  error?: string | null;
  /** Receives the ids to wire the message to the input. */
  children: (props: {
    id: string;
    "aria-describedby": string | undefined;
    "aria-invalid": true | undefined;
  }) => ReactNode;
}) {
  const id = useId();
  const message = error ?? hint;
  return (
    <div className="field" data-invalid={error ? "" : undefined}>
      <label className="field-label" htmlFor={id}>
        {label}
        {optional ? <span className="optional"> (optional)</span> : null}
      </label>
      {children({
        id,
        "aria-describedby": message ? `${id}-note` : undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {message ? (
        <span className="field-message" id={`${id}-note`}>
          {message}
        </span>
      ) : null}
    </div>
  );
}

/** A number as text with a decimal keypad: see lib/number.ts for why. */
export function NumberField({
  label,
  range,
  value,
  onChange,
  onBlur,
  error,
  hint,
  placeholder,
  optional,
}: {
  label: string;
  range: Range;
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  error?: string | null;
  hint?: ReactNode;
  placeholder?: string;
  optional?: boolean;
}) {
  const good = value.trim() !== "" && !error && problem(value, range) === null;
  return (
    <Field label={label} optional={optional} hint={hint} error={error}>
      {(props) => (
        <span className="field-box">
          <input
            {...props}
            className="num"
            type="text"
            inputMode={range.whole ? "numeric" : "decimal"}
            autoComplete="off"
            value={value}
            placeholder={placeholder}
            onChange={(e) => onChange(e.target.value)}
            onBlur={onBlur}
          />
          <span className="field-end">
            {good ? <Icon name="check" /> : null}
            {range.unit}
          </span>
        </span>
      )}
    </Field>
  );
}

/** Puts the cursor in the first field that has something wrong with it. */
export function focusFirstError(form: HTMLFormElement | null) {
  requestAnimationFrame(() =>
    form?.querySelector<HTMLInputElement>("[aria-invalid]")?.focus(),
  );
}

/** Escape leaves the page the way Cancel does, unless something above it (a
 *  dialog, an open explanation) wants the key first. */
export function useEscape(run: () => void) {
  const latest = useRef(run);
  latest.current = run;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector("dialog[open], .info[open]")) return;
      latest.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}

/* ---------- on request ---------- */

/** A section behind one line. The line says what is inside, so it can often stay
 *  shut. */
export function Disclosure({
  title,
  summary,
  open,
  children,
}: {
  title: string;
  summary?: ReactNode;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="disclosure" open={open}>
      <summary>
        <Icon name="chevron" />
        <strong>{title}</strong>
        {summary ? <span className="row-sub">{summary}</span> : null}
      </summary>
      <div className="disclosure-body">{children}</div>
    </details>
  );
}

/* An explanation that stays out of the way until it is wanted.
 *
 * The rules behind a mark matter enormously the first time you meet one and
 * never again, so they earn a small target rather than a paragraph on screen.
 * A <details> rather than a hover tooltip: this is a phone first, and there is
 * no hover on a phone. */
export function InfoButton({
  label,
  children,
}: {
  /** What the explanation is about, read out instead of a bare "i". */
  label: string;
  children: ReactNode;
}) {
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !el.open) return;
      el.open = false;
      el.querySelector("summary")?.focus();
      e.preventDefault();
    };
    const onDown = (e: PointerEvent) => {
      if (el.open && !el.contains(e.target as Node)) el.open = false;
    };
    // Capture: this has to answer Escape before the page's own handler does.
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onDown);
    };
  }, []);

  return (
    <details
      className="info"
      ref={box}
      onToggle={(e) => {
        // Opened near the bottom of the page, it would start out of sight.
        if (e.currentTarget.open) {
          e.currentTarget.querySelector(".info-body")?.scrollIntoView({ block: "nearest" });
        }
      }}
    >
      <summary aria-label={label} title={label}>
        <span className="info-dot" aria-hidden="true">
          i
        </span>
      </summary>
      <div className="info-body">{children}</div>
    </details>
  );
}

/** For a step that cannot be undone, and for nothing else. */
export function Confirm({
  title,
  children,
  action,
  busy = false,
  error,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  /** The button, named by what it does: "Reset goal", never "OK". */
  action: string;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const el = box.current;
    const before = document.activeElement as HTMLElement | null;
    if (el !== null && !el.open) el.showModal();
    return () => before?.focus?.();
  }, []);

  return (
    <dialog
      className="dialog"
      ref={box}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      onClick={(e) => {
        if (e.target === box.current) onCancel();
      }}
    >
      <h2 id={id}>{title}</h2>
      {children}
      {error ? (
        <p className="error-text" role="alert">
          {error}
        </p>
      ) : null}
      <div className="dialog-buttons">
        <Button kind="quiet" onClick={onCancel}>
          Cancel
        </Button>
        <Button busy={busy} onClick={onConfirm}>
          {action}
        </Button>
      </div>
    </dialog>
  );
}

/* ---------- status ---------- */

const CONFIDENCE: Record<Confidence, string> = {
  good: "well logged",
  fair: "partly logged",
  low: "hardly logged",
};

export function ConfidenceDot({ level }: { level: Confidence }) {
  return (
    <span
      className={`mark mark-${level}`}
      role="img"
      aria-label={CONFIDENCE[level]}
      title={CONFIDENCE[level]}
    />
  );
}

/** Something to know before reading the page. The edge says so; the words say
 *  what, and any button is a quiet one. */
export function Banner({
  children,
  actions,
  urgent = false,
}: {
  children: ReactNode;
  actions?: ReactNode;
  /** Announced at once: for a check-in whose date is here. */
  urgent?: boolean;
}) {
  return (
    <div className="banner" role={urgent ? "alert" : "status"}>
      <p>{children}</p>
      {actions ? <div className="banner-actions">{actions}</div> : null}
    </div>
  );
}

export function LinkButton({
  children,
  label,
  onClick,
}: {
  children: ReactNode;
  /** When the words alone do not say which one: "Remove front photo". */
  label?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="link link-line"
      aria-label={label}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** Why there is nothing here, and what to do about it. */
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children}
    </div>
  );
}

/** Progress toward a count, or with `color` how far a value has come along a
 *  scale, as the TDEE trust bar does. */
export function Meter({
  label,
  have,
  need,
  color,
}: {
  label: string;
  have: number;
  need: number;
  color?: string;
}) {
  const pct = need > 0 ? Math.max(0, Math.min(100, (have / need) * 100)) : 0;
  return (
    <div
      className="meter"
      role="meter"
      aria-label={label}
      aria-valuenow={Math.round(have)}
      aria-valuemin={0}
      aria-valuemax={need}
    >
      <span style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

export const plural = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

export const fmt = {
  /** A difference, with its sign; rounds to a plain 0 rather than "-0.0". */
  signed: (v: number, dp = 1) => {
    const text = Math.abs(v).toFixed(dp);
    if (Number(text) === 0) return text;
    return `${v > 0 ? "+" : "-"}${text}`;
  },
  kg: (v: number | null | undefined, dp = 1) =>
    v === null || v === undefined ? "—" : `${v.toFixed(dp)} kg`,
  kcal: (v: number | null | undefined) =>
    v === null || v === undefined ? "—" : `${Math.round(v).toLocaleString()}`,
  date: (day: string | null) => showDay(day),
  /** "3 days ago" / "5 hours ago", for ingest freshness. */
  ago: (hours: number | null) => {
    if (hours === null) return "never";
    if (hours < 1) return "just now";
    if (hours < 24) return `${plural(Math.round(hours), "hour")} ago`;
    return `${plural(Math.round(hours / 24), "day")} ago`;
  },
};
