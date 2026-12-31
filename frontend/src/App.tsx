import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { api, explain, SessionExpired } from "./api/client";
import type {
  DailyLog,
  Goal,
  IngestStatus,
  Me,
  ProgressEntry,
  Summary,
  Tdee,
  Trend,
} from "./api/types";
import { Compare } from "./components/Compare";
import { EntryForm } from "./components/EntryForm";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { GoalForm } from "./components/GoalForm";
import { TestDataStrip } from "./components/TestData";
import { ToastProvider, useToast } from "./components/Toast";
import { ActionsSlot, Button, Empty, Icon, NavBar, plural } from "./components/ui";
import { isOwed, planKey } from "./lib/checkin";
import {
  TABS,
  goBack,
  navigate,
  recallScroll,
  rememberScroll,
  useRoute,
  type Route,
  type Tab,
} from "./lib/route";
import { DataScreen } from "./screens/Data";
import { GoalScreen } from "./screens/Goal";
import { ProgressScreen } from "./screens/Progress";
import { SettingsScreen } from "./screens/Settings";
import { TdeeScreen } from "./screens/Tdee";

interface LoadError {
  text: string;
  tries: number;
  /** Only a reload, which passes the sign-in page, can mend this. */
  expired: boolean;
}

interface Data {
  me: Me;
  tdee: Tdee;
  days: DailyLog[];
  status: IngestStatus;
  goals: Goal[];
  trend: Trend;
  summary: Summary;
  entries: ProgressEntry[];
}

const TAB_LABEL: Record<Tab, string> = {
  progress: "Progress",
  tdee: "TDEE",
  goal: "Goal",
  data: "Data",
};

/** Seconds before each next try once loading has failed. */
const RETRY = [5, 10, 20, 40, 60];

async function fetchAll(): Promise<Data> {
  const [me, tdee, days, status, goals, trend, summary, entries] = await Promise.all([
    api.get<Me>("/api/me"),
    api.get<Tdee>("/api/metrics/tdee"),
    api.get<DailyLog[]>("/api/daily"),
    api.get<IngestStatus>("/api/me/ingest-status"),
    api.get<Goal[]>("/api/goals"),
    api.get<Trend>("/api/metrics/trend"),
    api.get<Summary>("/api/metrics/summary"),
    api.get<ProgressEntry[]>("/api/progress"),
  ]);
  return { me, tdee, days, status, goals, trend, summary, entries };
}

export default function App() {
  return <ToastProvider>{(toast) => <Shell toast={toast} />}</ToastProvider>;
}

function Shell({ toast }: { toast: ReactNode }) {
  const [route, hash] = useRoute();
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<LoadError | null>(null);
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const { hidden } = useToast();
  const latest = useRef(0);

  /** Never throws: a failed refresh leaves what is on screen where it was and
   *  says so above it. */
  const load = useCallback(async () => {
    latest.current += 1;
    const mine = latest.current;
    try {
      const fresh = await fetchAll();
      // Two reloads can overlap; the older answer must not win.
      if (mine !== latest.current) return;
      setData(fresh);
      setError(null);
    } catch (err) {
      if (mine !== latest.current) return;
      setError((e) => ({
        text: err instanceof SessionExpired ? err.message : explain(err),
        tries: (e?.tries ?? 0) + 1,
        expired: err instanceof SessionExpired,
      }));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useTheme(data?.me.theme_pref);

  const main = useRef<HTMLElement>(null);
  const ready = data !== null;
  usePageChange(main, hash, ready);

  const nested = !(TABS as string[]).includes(route.page);
  const tab: Tab =
    route.page === "goal-form"
      ? "goal"
      : route.page === "checkin" || route.page === "compare"
        ? "progress"
        : route.page === "settings"
          ? "tdee"
          : route.page;

  return (
    <ActionsSlot.Provider value={slot}>
      <div className="app" data-nested={nested ? "" : undefined}>
        {data?.me.sandbox_active ? <TestDataStrip onChanged={load} /> : null}
        {error !== null && data !== null ? (
          <Retry error={error} onRetry={load} />
        ) : null}
        <Tabs current={route.page === "settings" ? null : tab} />
        <main ref={main} onScroll={(e) => rememberScroll(e.currentTarget.scrollTop)}>
          {data !== null ? (
            <ErrorBoundary key={hash}>
              <div className="arrive">
                <Page
                  key={`${hash}:${data.me.sandbox_active}`}
                  route={route}
                  hash={hash}
                  data={{
                    ...data,
                    entries: data.entries
                      .filter((e) => !hidden.has(`entry:${e.id}`))
                      .map((e) => ({
                        ...e,
                        photos: e.photos.filter((p) => !hidden.has(`photo:${p.id}`)),
                      })),
                  }}
                  onPrefs={(prefs) =>
                    setData((d) => (d === null ? d : { ...d, me: { ...d.me, ...prefs } }))
                  }
                  onReload={load}
                />
              </div>
            </ErrorBoundary>
          ) : error !== null ? (
            <div className="page page-form">
              <NavBar title="No data yet" />
              <Empty title="Could not load your data">{error.text}</Empty>
              <Retry error={error} onRetry={load} bare />
            </div>
          ) : (
            <Skeleton title={nested ? " " : TAB_LABEL[tab]} />
          )}
        </main>
        {toast}
        <div className="actions-slot" ref={setSlot} />
      </div>
    </ActionsSlot.Provider>
  );
}

function Page({
  route,
  hash,
  data,
  onPrefs,
  onReload,
}: {
  route: Route;
  hash: string;
  data: Data;
  onPrefs: (prefs: Partial<Me>) => void;
  onReload: () => Promise<void>;
}) {
  const goal = data.goals.find((g) => g.is_active) ?? null;
  const settings = () => navigate("#/settings");
  /** Leaves a form; `reopen` returns to it when Cancel is undone. */
  const leave = (reopen?: boolean) => (reopen ? navigate(hash) : goBack());

  switch (route.page) {
    case "progress":
      return (
        <ProgressScreen
          goal={goal}
          days={data.days}
          summary={data.summary}
          trend={data.trend}
          entries={data.entries}
          showBodyfat={data.me.show_bodyfat}
          onSettings={settings}
        />
      );
    case "tdee":
      return (
        <TdeeScreen
          tdee={data.tdee}
          status={data.status}
          onSettings={settings}
          onReload={onReload}
        />
      );
    case "goal":
      return (
        <GoalScreen
          goal={goal}
          summary={data.summary}
          trend={data.trend}
          onSettings={settings}
          onReload={onReload}
        />
      );
    case "data":
      return (
        <DataScreen
          days={data.days}
          goal={goal}
          opening={data.tdee.opening}
          testData={data.me.sandbox_available ? data.me.sandbox_active : null}
          onSettings={settings}
          onReload={onReload}
        />
      );
    case "settings":
      return (
        <SettingsScreen
          me={data.me}
          status={data.status}
          onBack={goBack}
          onPrefs={onPrefs}
          onReload={onReload}
        />
      );
    case "compare":
      return <Compare entries={data.entries} onBack={goBack} />;
    case "goal-form":
      return (
        <GoalForm
          goal={goal}
          suggestedStart={data.summary.trend_now}
          onLeave={leave}
          onReload={onReload}
        />
      );
    case "checkin": {
      const entry = data.entries.find((e) => e.id === route.id) ?? null;
      if (route.id !== null && entry === null) {
        return (
          <div className="page page-form">
            <NavBar title="Check-in" onBack={goBack} />
            <Empty title="This check-in is gone">
              It was deleted, here or on another device.
            </Empty>
          </div>
        );
      }
      const planned = data.summary.checkins.find((c) => planKey(c) === route.plan) ?? null;
      return (
        <EntryForm
          entry={entry}
          checkin={planned !== null && isOwed(planned) ? planned : null}
          entries={data.entries}
          showBodyfat={data.me.show_bodyfat}
          onLeave={leave}
          onReload={onReload}
        />
      );
    }
  }
}

function Tabs({ current }: { current: Tab | null }) {
  return (
    <nav
      className="tabs"
      aria-label="Pages"
      style={{ "--i": Math.max(0, TABS.indexOf(current ?? "tdee")) } as CSSProperties}
    >
      {current !== null ? <span className="tab-mark" aria-hidden="true" /> : null}
      {TABS.map((id) => (
        <a
          key={id}
          href={`#/${id}`}
          className="tab"
          aria-current={current === id ? "page" : undefined}
          onClick={(e) => {
            // Leave "open in a new tab" to the browser.
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
            e.preventDefault();
            navigate(`#/${id}`);
          }}
        >
          <Icon name={id} />
          {TAB_LABEL[id]}
        </a>
      ))}
    </nav>
  );
}

/** Tries again by itself, sooner when the connection returns, and says when. */
function Retry({
  error,
  onRetry,
  bare = false,
}: {
  error: LoadError;
  onRetry: () => Promise<void>;
  bare?: boolean;
}) {
  const [left, setLeft] = useState(0);
  const [busy, setBusy] = useState(false);

  const retry = useCallback(async () => {
    setBusy(true);
    await onRetry();
    setBusy(false);
  }, [onRetry]);

  useEffect(() => {
    if (error.expired) return;
    const wait = RETRY[Math.min(error.tries, RETRY.length) - 1];
    const due = Date.now() + wait * 1000;
    setLeft(wait);
    const timer = window.setInterval(() => {
      const seconds = Math.ceil((due - Date.now()) / 1000);
      setLeft(Math.max(0, seconds));
      if (seconds <= 0) {
        window.clearInterval(timer);
        void retry();
      }
    }, 1000);
    const online = () => void retry();
    window.addEventListener("online", online);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", online);
    };
  }, [error, retry]);

  const when = error.expired ? "" : busy || left === 0 ? "Trying again…" : `Trying again in ${plural(left, "second")}.`;
  const now = error.expired ? () => window.location.reload() : () => void retry();
  const label = error.expired ? "Sign in again" : "Try again now";
  if (bare) {
    return (
      <div className="pad">
        <p className="note num">{when}</p>
        <div className="pad">
          <Button busy={busy} onClick={now}>
            {label}
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div className="strip">
      <span>
        <strong role="status">These numbers may be out of date.</strong> {error.text}{" "}
        <span className="num">{when}</span>
      </span>
      <button type="button" className="link link-line" onClick={now}>
        {label}
      </button>
    </div>
  );
}

function Skeleton({ title }: { title: string }) {
  return (
    <div className="page" aria-busy="true">
      <NavBar title={title} />
      <p className="visually-hidden" role="status">
        Loading
      </p>
      <div className="columns" aria-hidden="true">
        <div>
          <div className="skeleton" style={{ width: 180, height: 44 }} />
          <div className="skeleton" style={{ height: 200, marginTop: 16 }} />
          <div className="skeleton" style={{ height: 88, marginTop: 24 }} />
        </div>
      </div>
    </div>
  );
}

/** The chosen colours, and the browser's own bar to match. */
function useTheme(theme: Me["theme_pref"] | undefined) {
  useEffect(() => {
    if (theme === undefined) return;
    const root = document.documentElement;
    if (theme === "system") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", theme);
    const paint = () => {
      const colour = getComputedStyle(root).getPropertyValue("--bg").trim();
      document
        .querySelectorAll('meta[name="theme-color"]')
        .forEach((m) => m.setAttribute("content", colour));
    };
    paint();
    const media = window.matchMedia("(prefers-color-scheme: light)");
    media.addEventListener("change", paint);
    return () => media.removeEventListener("change", paint);
  }, [theme]);
}

/** On a new page: its name in the title bar, the scroll position it was left at,
 *  and the focus on its heading, so a screen reader hears where it is. */
function usePageChange(
  main: React.RefObject<HTMLElement | null>,
  hash: string,
  ready: boolean,
) {
  const first = useRef(true);
  useLayoutEffect(() => {
    if (!ready || main.current === null) return;
    const heading = main.current.querySelector("h1");
    document.title = `${heading?.textContent ?? ""} - Weight`;
    main.current.scrollTop = recallScroll();
    if (!first.current) heading?.focus({ preventScroll: true });
    first.current = false;
  }, [main, hash, ready]);
}
