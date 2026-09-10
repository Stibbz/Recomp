import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { IngestStatus, IngestToken, Me } from "../api/types";
import { Card, NavBar, Row, Section, fmt } from "../components/ui";

export function SettingsScreen({
  me,
  status,
  leading,
  onClose,
  onReload,
}: {
  me: Me;
  status: IngestStatus | null;
  leading?: ReactNode;
  onClose: () => void;
  onReload: () => void;
}) {
  const [issued, setIssued] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function createToken() {
    setBusy(true);
    try {
      const token = await api.post<IngestToken & { token: string }>(
        "/api/me/tokens",
        { label: "iPhone" },
      );
      setIssued(token.token);
      onReload();
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: number) {
    await api.delete(`/api/me/tokens/${id}`);
    onReload();
  }

  async function setTheme(theme: Me["theme_pref"]) {
    await api.patch("/api/me", { theme_pref: theme });
    onReload();
  }

  const tokens = status?.tokens ?? [];

  return (
    <>
      <NavBar
        title="Settings"
        leading={leading}
        action={
          <button type="button" className="nav-action" onClick={onClose}>
            Done
          </button>
        }
      />

      <Section title="Account">
        <Card>
          <Row label="Signed in as" value={me.authentik_username} />
          {me.email ? <Row label="Email" value={me.email} /> : null}
        </Card>
      </Section>

      <Section title="Appearance">
        <Card>
          {(["system", "light", "dark"] as const).map((theme) => (
            <Row
              key={theme}
              label={theme[0].toUpperCase() + theme.slice(1)}
              value={
                <button
                  type="button"
                  className="nav-action"
                  style={{ minWidth: 44 }}
                  onClick={() => setTheme(theme)}
                  aria-pressed={me.theme_pref === theme}
                >
                  {me.theme_pref === theme ? "✓" : "Use"}
                </button>
              }
            />
          ))}
        </Card>
      </Section>

      <Section title="Phone sync">
        <Card>
          <Row
            label="Last successful push"
            sub={status?.stale ? "Nothing recent — check the Shortcut" : undefined}
            value={fmt.ago(status?.hours_since_success ?? null)}
          />
          {tokens.length === 0 ? (
            <Row label="No tokens yet" />
          ) : (
            tokens.map((t) => (
              <Row
                key={t.id}
                label={t.label ?? `Token ${t.id}`}
                sub={
                  t.revoked_at
                    ? "Revoked"
                    : t.last_used_at
                      ? `Last used ${fmt.date(t.last_used_at.slice(0, 10))}`
                      : "Never used"
                }
                value={
                  t.revoked_at ? (
                    "—"
                  ) : (
                    <button
                      type="button"
                      className="nav-action"
                      onClick={() => revoke(t.id)}
                    >
                      Revoke
                    </button>
                  )
                }
              />
            ))
          )}
        </Card>

        <div style={{ marginTop: 12 }}>
          <button
            className="btn"
            type="button"
            onClick={createToken}
            disabled={busy}
          >
            {busy ? "Creating…" : "Create a token"}
          </button>
        </div>

        {issued ? (
          <Card>
            <div className="pad">
              <p className="section-title" style={{ margin: "0 0 8px" }}>
                Copy this now — it is never shown again
              </p>
              <textarea
                readOnly
                value={issued}
                rows={2}
                style={{ minHeight: 64 }}
                onFocus={(e) => e.currentTarget.select()}
              />
              <p className="note" style={{ textAlign: "left" }}>
                Goes in the Shortcut as the <code>Authorization</code> header,
                with <code>Bearer </code> in front of it. Only its hash is
                stored here.
              </p>
            </div>
          </Card>
        ) : null}
      </Section>

      {status && status.recent_events.length > 0 ? (
        <Section title="Recent pushes">
          <Card>
            {status.recent_events.slice(0, 6).map((e) => (
              <Row
                key={e.id}
                label={new Date(e.received_at).toLocaleString(undefined, {
                  day: "numeric",
                  month: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
                sub={e.parse_error ?? undefined}
                value={e.status}
              />
            ))}
          </Card>
        </Section>
      ) : null}
    </>
  );
}
