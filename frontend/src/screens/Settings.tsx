import { useState } from "react";
import { api, explain } from "../api/client";
import type { IngestStatus, IngestToken, Me } from "../api/types";
import { useToast } from "../components/Toast";
import {
  Button,
  Card,
  Confirm,
  Disclosure,
  Field,
  LinkButton,
  NavBar,
  Row,
  Section,
  Segments,
  Switch,
  fmt,
  plural,
} from "../components/ui";

type Prefs = Partial<Pick<Me, "theme_pref" | "show_bodyfat">>;

export function SettingsScreen({
  me,
  status,
  onBack,
  onPrefs,
  onReload,
}: {
  me: Me;
  status: IngestStatus | null;
  onBack: () => void;
  /** Shows a choice at once, ahead of the server. */
  onPrefs: (prefs: Prefs) => void;
  onReload: () => Promise<unknown> | void;
}) {
  const { toast } = useToast();
  const [issued, setIssued] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<IngestToken | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function change(prefs: Prefs, before: Prefs) {
    onPrefs(prefs);
    try {
      await api.patch("/api/me", prefs);
    } catch (err) {
      onPrefs(before);
      toast(`Your choice was not saved, so it is back as it was. ${explain(err)}`);
    }
  }

  async function createToken() {
    setCreating(true);
    try {
      const made = await api.post<IngestToken & { token: string }>("/api/me/tokens", {
        label: "iPhone",
      });
      setIssued(made.token);
      await onReload();
    } catch (err) {
      toast(`Could not create a token. ${explain(err)}`);
    } finally {
      setCreating(false);
    }
  }

  async function revoke(token: IngestToken) {
    setBusy(true);
    setFailed(null);
    try {
      await api.delete(`/api/me/tokens/${token.id}`);
      await onReload();
      setRevoking(null);
      toast("Token revoked");
    } catch (err) {
      setFailed(`Could not revoke the token. ${explain(err)}`);
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Token copied");
    } catch {
      toast("Could not copy it. Select the token and copy it by hand.");
    }
  }

  const tokens = status?.tokens ?? [];
  const live = tokens.filter((t) => t.revoked_at === null);
  const events = status?.recent_events.slice(0, 6) ?? [];
  const nameOf = (t: IngestToken) => t.label ?? `Token ${t.id}`;

  return (
    <div className="page page-form">
      <NavBar title="Settings" onBack={onBack} />

      <Section title="Appearance">
        <Segments
          label="Colours"
          options={[
            { value: "system", label: "Device" },
            { value: "light", label: "Light" },
            { value: "dark", label: "Dark" },
          ]}
          value={me.theme_pref}
          onChange={(theme_pref) =>
            void change({ theme_pref }, { theme_pref: me.theme_pref })
          }
        />
      </Section>

      <Section title="Check-ins">
        <Switch
          label="Ask for body fat"
          sub="Adds one field to a check-in. Nothing else uses it."
          checked={me.show_bodyfat}
          onChange={(show_bodyfat) =>
            void change({ show_bodyfat }, { show_bodyfat: me.show_bodyfat })
          }
        />
      </Section>

      <Section title="Phone sync">
        <Card>
          <Row
            label="Last push that worked"
            sub={
              status?.stale ? "Nothing recent. Check the export on your phone." : undefined
            }
            value={fmt.ago(status?.hours_since_success ?? null)}
          />
          {tokens.map((t) => (
            <Row
              key={t.id}
              label={nameOf(t)}
              sub={
                t.last_used_at
                  ? `Last used ${fmt.date(t.last_used_at.slice(0, 10))}`
                  : "Never used"
              }
              value={
                t.revoked_at ? (
                  "Revoked"
                ) : (
                  <LinkButton
                    label={`Revoke ${nameOf(t)}`}
                    onClick={() => {
                      setFailed(null);
                      setRevoking(t);
                    }}
                  >
                    Revoke
                  </LinkButton>
                )
              }
            />
          ))}
        </Card>

        {issued ? (
          <div className="pad">
            <Field
              label="Your new token"
              hint="Copy it now: it is never shown again. It goes in the Authorization header, after the word Bearer."
            >
              {(props) => (
                <textarea
                  {...props}
                  className="mono"
                  readOnly
                  value={issued}
                  rows={2}
                  onFocus={(e) => e.currentTarget.select()}
                />
              )}
            </Field>
            <div className="pad">
              <Button kind="quiet" onClick={() => void copy(issued)}>
                Copy token
              </Button>
            </div>
          </div>
        ) : (
          <div className="pad">
            <Button kind="quiet" busy={creating} onClick={() => void createToken()}>
              {live.length > 0 ? "Create another token" : "Create a token"}
            </Button>
          </div>
        )}

        {events.length > 0 ? (
          <Disclosure title="Recent pushes" summary={plural(events.length, "push", "pushes")}>
            {events.map((e) => (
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
          </Disclosure>
        ) : null}
      </Section>

      <Section title="Account">
        <Card>
          <Row label="Signed in as" value={me.authentik_username} />
          {me.email ? <Row label="Email" value={me.email} /> : null}
        </Card>
      </Section>

      {revoking ? (
        <Confirm
          title={`Revoke ${nameOf(revoking)}?`}
          action="Revoke token"
          busy={busy}
          error={failed}
          onCancel={() => setRevoking(null)}
          onConfirm={() => void revoke(revoking)}
        >
          <p>
            Whatever uses this token stops sending data at once. It cannot be undone;
            you would have to create a new token and put it in there.
          </p>
        </Confirm>
      ) : null}
    </div>
  );
}
