import { useEffect, useState } from "react";

/* Which page this is lives in the address, so the browser's Back works, a
 * refresh stays put, and a page can be opened in a new tab. Only the part after
 * the # is used: the server has one page and never has to know the others. */

export type Tab = "progress" | "tdee" | "goal" | "data";

export type Route =
  | { page: Tab }
  | { page: "settings" }
  | { page: "compare" }
  | { page: "goal-form" }
  | { page: "checkin"; id: number | null; plan: string | null };

export const TABS: Tab[] = ["progress", "tdee", "goal", "data"];

export function parse(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [head, tail] = path.split("/");
  if (head === "goal" && tail === "edit") return { page: "goal-form" };
  if (head === "progress" && tail === "compare") return { page: "compare" };
  if (head === "settings") return { page: "settings" };
  if (head === "check-in") {
    const id = Number(tail);
    return {
      page: "checkin",
      id: Number.isInteger(id) && id > 0 ? id : null,
      plan: new URLSearchParams(query).get("plan"),
    };
  }
  return { page: TABS.find((t) => t === head) ?? "tdee" };
}

/** Where Back leads when this page was opened directly. */
export function parentOf(route: Route): string {
  switch (route.page) {
    case "goal-form":
      return "#/goal";
    case "compare":
    case "checkin":
      return "#/progress";
    default:
      return "#/tdee";
  }
}

/* Each history entry gets a number: its scroll position is kept under it, and
 * a number above the first says there is a page of ours to go back to. */
interface Entry {
  n: number;
}

const at = (): number => (window.history.state as Entry | null)?.n ?? 0;

const scrolls = new Map<number, number>();
const listeners = new Set<() => void>();
const announce = () => listeners.forEach((l) => l());

export function navigate(hash: string) {
  if (hash === window.location.hash) return;
  const n = at() + 1;
  scrolls.delete(n);
  window.history.pushState({ n } satisfies Entry, "", hash);
  announce();
}

/** Back, or up a level when there is nothing of ours behind this page. */
export function goBack() {
  if (at() > 0) {
    window.history.back();
    return;
  }
  window.history.replaceState(null, "", parentOf(parse(window.location.hash)));
  announce();
}

export const rememberScroll = (top: number) => scrolls.set(at(), top);
export const recallScroll = () => scrolls.get(at()) ?? 0;

export function useRoute(): [Route, string] {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const read = () => setHash(window.location.hash);
    listeners.add(read);
    window.addEventListener("popstate", read);
    return () => {
      listeners.delete(read);
      window.removeEventListener("popstate", read);
    };
  }, []);
  return [parse(hash), hash];
}
