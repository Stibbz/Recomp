import type { ReactNode } from "react";
import type { Confidence } from "../api/types";

export function NavBar({
  title,
  action,
  leading,
}: {
  title: string;
  action?: ReactNode;
  /** Sits ahead of the title, top left. The test-data switch rides here so it
   *  is in the same place on every screen. */
  leading?: ReactNode;
}) {
  return (
    <div className="nav">
      <div className="nav-inner">
        <div className="nav-lead">
          {leading}
          <h1>{title}</h1>
        </div>
        {action}
      </div>
    </div>
  );
}

export function Section({
  title,
  action,
  children,
}: {
  title?: string;
  /** Sits on the title's line — an info disclosure, a "show all" toggle. */
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="section">
      {title || action ? (
        <div className="section-head">
          {title ? <p className="section-title">{title}</p> : <span />}
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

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
  /** What the explanation is about — read out instead of a bare "i". */
  label: string;
  children: ReactNode;
}) {
  return (
    <details className="info">
      <summary aria-label={label} title={label}>
        <span className="info-dot" aria-hidden="true">
          i
        </span>
      </summary>
      <div className="info-body">{children}</div>
    </details>
  );
}

export function ConfidenceDot({ level }: { level: Confidence }) {
  return <span className={`dot dot-${level}`} aria-hidden="true" />;
}

export function Banner({
  children,
  onDismiss,
  urgent = false,
}: {
  children: ReactNode;
  onDismiss?: () => void;
  /** For the one thing in the app with a deadline: a mandatory check-in whose
   *  date is here. Heavier, and deliberately not dismissible. */
  urgent?: boolean;
}) {
  return (
    <div
      className={urgent ? "banner banner-urgent" : "banner"}
      role={urgent ? "alert" : "status"}
    >
      <div>{children}</div>
      {onDismiss ? (
        <button type="button" onClick={onDismiss}>
          Dismiss
        </button>
      ) : null}
    </div>
  );
}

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

/** Progress toward a count, or -- with `color` -- how far a value has come
 *  along a scale, as the TDEE trust bar does. */
export function Meter({
  have,
  need,
  color,
}: {
  have: number;
  need: number;
  color?: string;
}) {
  const pct = need > 0 ? Math.min(100, (have / need) * 100) : 0;
  return (
    <div
      className="meter"
      role="progressbar"
      aria-valuenow={have}
      aria-valuemin={0}
      aria-valuemax={need}
    >
      <span style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

export const fmt = {
  kg: (v: number | null | undefined, dp = 1) =>
    v === null || v === undefined ? "—" : `${v.toFixed(dp)} kg`,
  kcal: (v: number | null | undefined) =>
    v === null || v === undefined ? "—" : `${Math.round(v).toLocaleString()}`,
  date: (iso: string | null) =>
    iso
      ? new Date(iso + (iso.length === 10 ? "T00:00:00" : "")).toLocaleDateString(
          undefined,
          { day: "numeric", month: "short" },
        )
      : "—",
  /** "3 days ago" / "5 hours ago" — for ingest freshness. */
  ago: (hours: number | null) => {
    if (hours === null) return "never";
    if (hours < 1) return "just now";
    if (hours < 24) return `${Math.round(hours)}h ago`;
    return `${Math.round(hours / 24)}d ago`;
  },
};
