import { useCallback, useEffect, useState } from "react";
import { api, SessionExpired } from "./api/client";
import type {
  Checkin,
  DailyLog,
  Goal,
  IngestStatus,
  Me,
  ProgressEntry,
  Summary,
  Tdee,
  Trend,
} from "./api/types";
import { TestDataToggle } from "./components/TestDataToggle";
import { DataScreen } from "./screens/Data";
import { GoalScreen } from "./screens/Goal";
import { ProgressScreen } from "./screens/Progress";
import { SettingsScreen } from "./screens/Settings";
import { TdeeScreen } from "./screens/Tdee";

type Tab = "progress" | "tdee" | "goal" | "data";

interface Data {
  me: Me;
  tdee: Tdee;
  days: DailyLog[];
  status: IngestStatus | null;
  goals: Goal[];
  trend: Trend;
  summary: Summary;
  entries: ProgressEntry[];
}

export default function App() {
  const [tab, setTab] = useState<Tab>("tdee");
  const [settings, setSettings] = useState(false);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  /* A check-in started from the Goal tab opens the form on Progress, where the
   * form lives. Held here rather than in either screen: it is a hand-off
   * between two tabs, and neither owns it. */
  const [checkin, setCheckin] = useState<Checkin | null>(null);

  const load = useCallback(async () => {
    try {
      const [me, tdee, days, status, goals, trend, summary, entries] =
        await Promise.all([
          api.get<Me>("/api/me"),
          api.get<Tdee>("/api/metrics/tdee"),
          api.get<DailyLog[]>("/api/daily"),
          api.get<IngestStatus>("/api/me/ingest-status"),
          api.get<Goal[]>("/api/goals"),
          api.get<Trend>("/api/metrics/trend"),
          api.get<Summary>("/api/metrics/summary"),
          api.get<ProgressEntry[]>("/api/progress"),
        ]);
      setData({ me, tdee, days, status, goals, trend, summary, entries });
      setError(null);
    } catch (err) {
      // SessionExpired has already triggered a reload to Authentik.
      if (err instanceof SessionExpired) return;
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const theme = data?.me.theme_pref;
    const root = document.documentElement;
    if (theme === "light" || theme === "dark") {
      root.setAttribute("data-theme", theme);
    } else {
      root.removeAttribute("data-theme");
    }
  }, [data?.me.theme_pref]);

  if (error) {
    return (
      <div className="app">
        <div className="empty" style={{ marginTop: 80 }}>
          <strong>Could not load your data</strong>
          {error}
          <div style={{ marginTop: 16, padding: "0 40px" }}>
            <button className="btn" type="button" onClick={() => void load()}>
              Try again
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="app">
        <div className="empty" style={{ marginTop: 80 }}>
          Loading…
        </div>
      </div>
    );
  }

  /* Its home is the Data tab, but once it is on it follows you: a dataset you
   * cannot tell you are in, from the screen you happen to be looking at, is
   * the whole failure mode. Being the way out as well as the sign is the point
   * -- see components/TestDataToggle. It all goes when SANDBOX_ENABLED does. */
  const testToggle =
    data.me.sandbox_available && (data.me.sandbox_active || tab === "data") ? (
      <TestDataToggle
        active={data.me.sandbox_active}
        onToggled={() => void load()}
      />
    ) : null;

  /* The disclaimer, separate from the switch on purpose: the toggle says where
   * you are and gets you out, this says what it means for what is on screen. */
  const testStrip = data.me.sandbox_active ? (
    <div className="test-strip" role="status">
      Test data — your real data is not being shown or changed
    </div>
  ) : null;

  if (settings) {
    return (
      <div className="app">
        {testStrip}
        <main>
          <SettingsScreen
            me={data.me}
            leading={testToggle}
            status={data.status}
            onClose={() => setSettings(false)}
            onReload={() => void load()}
          />
        </main>
      </div>
    );
  }

  const activeGoal = data.goals.find((g) => g.is_active) ?? null;

  return (
    <div className="app">
      {testStrip}
      <main>
        {tab === "progress" ? (
          <ProgressScreen
            leading={testToggle}
            goal={activeGoal}
            days={data.days}
            summary={data.summary}
            trend={data.trend}
            entries={data.entries}
            showBodyfat={data.me.show_bodyfat}
            openCheckin={checkin}
            onCheckinOpened={() => setCheckin(null)}
            onReload={() => void load()}
          />
        ) : null}
        {tab === "tdee" ? (
          <TdeeScreen
            leading={testToggle}
            tdee={data.tdee}
            status={data.status}
            onReload={() => void load()}
          />
        ) : null}
        {tab === "goal" ? (
          <GoalScreen
            leading={testToggle}
            goal={activeGoal}
            summary={data.summary}
            trend={data.trend}
            onSettings={() => setSettings(true)}
            onCheckin={(c) => {
              setCheckin(c);
              setTab("progress");
            }}
            onReload={() => void load()}
          />
        ) : null}
        {tab === "data" ? (
          <DataScreen
            leading={testToggle}
            days={data.days}
            goal={activeGoal}
            opening={data.tdee.opening}
            onReload={() => void load()}
          />
        ) : null}
      </main>

      <nav className="tabs">
        <TabButton
          id="progress"
          label="Progress"
          current={tab}
          onSelect={setTab}
          icon={
            <path
              d="M4 17.5 9.5 12l3.5 3.5L20 8"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
              fill="none"
            />
          }
        />
        <TabButton
          id="tdee"
          label="TDEE"
          current={tab}
          onSelect={setTab}
          icon={
            <>
              <circle
                cx="12"
                cy="13"
                r="7.2"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
              />
              <path
                d="M12 13V9.2"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
              />
            </>
          }
        />
        <TabButton
          id="goal"
          label="Goal"
          current={tab}
          onSelect={setTab}
          icon={
            <>
              <circle
                cx="12"
                cy="12"
                r="7.6"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
              />
              <circle
                cx="12"
                cy="12"
                r="2.6"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
              />
            </>
          }
        />
        <TabButton
          id="data"
          label="Data"
          current={tab}
          onSelect={setTab}
          icon={
            <>
              <rect
                x="4"
                y="4.5"
                width="16"
                height="15"
                rx="2"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
              />
              <path
                d="M4 9.5h16M9.5 9.5V19.5"
                stroke="currentColor"
                strokeWidth="1.8"
              />
            </>
          }
        />
      </nav>
    </div>
  );
}

function TabButton({
  id,
  label,
  icon,
  current,
  onSelect,
}: {
  id: Tab;
  label: string;
  icon: React.ReactNode;
  current: Tab;
  onSelect: (tab: Tab) => void;
}) {
  return (
    <button
      type="button"
      className="tab"
      aria-current={current === id ? "page" : undefined}
      onClick={() => onSelect(id)}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {icon}
      </svg>
      {label}
    </button>
  );
}
