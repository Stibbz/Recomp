import { useEffect, useRef, useState } from "react";

/* What has been typed but not saved, kept for the tab's lifetime: a refresh, a
 * wrong Back or an expired sign-in must not cost anyone their input. */

const PREFIX = "draft:";

export function readDraft<T>(key: string): T | null {
  try {
    const raw = window.sessionStorage.getItem(PREFIX + key);
    return raw === null ? null : (JSON.parse(raw) as T);
  } catch {
    return null;
  }
}

export function writeDraft(key: string, value: unknown) {
  try {
    if (value === null) window.sessionStorage.removeItem(PREFIX + key);
    else window.sessionStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    /* storage is blocked or full: the form still works, it just cannot recover */
  }
}

export const RESTORED =
  "What you typed earlier is still here. Cancel throws it away.";

/** State that survives a reload. Nothing is stored until it differs from the
 *  start, so an untouched form never comes back as somebody's draft. */
export function useDraft<T>(key: string, initial: T) {
  const start = useRef(initial);
  const [restored] = useState(() => readDraft<T>(key) !== null);
  const [value, setValue] = useState<T>(() => readDraft<T>(key) ?? initial);
  const done = useRef(false);
  const dirty = JSON.stringify(value) !== JSON.stringify(start.current);

  useEffect(() => {
    if (!done.current) writeDraft(key, dirty ? value : null);
  }, [key, value, dirty]);

  /** Saved or thrown away: forget it, and stay quiet while the page leaves. */
  const clear = () => {
    done.current = true;
    writeDraft(key, null);
  };

  return { value, setValue, dirty, restored, clear, start: start.current };
}
