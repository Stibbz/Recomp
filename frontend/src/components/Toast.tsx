import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { explain } from "../api/client";

/* Good news, and a way back.
 *
 * A delete is held for the five seconds its "Undo" is on screen and only then
 * sent, so undoing it needs nothing from the server and cannot half-work. What
 * is waiting is in `hidden`; the screens leave those things out meanwhile. */

const SHOW_MS = 5_000;

interface Pending {
  id: string;
  /** "Could not delete the check-in", should it come to that. */
  failed: string;
  commit: (keepalive: boolean) => Promise<unknown>;
  after: () => Promise<unknown> | void;
}

interface Message {
  key: number;
  text: string;
  undo?: () => void;
}

interface Toasts {
  toast: (text: string, undo?: () => void) => void;
  /** Hide `id` now, run `commit` when the time to undo has passed. */
  removeLater: (text: string, pending: Pending) => void;
  /** Finish anything waiting, before writing something that could meet it. */
  settle: () => Promise<void>;
  hidden: ReadonlySet<string>;
}

const Context = createContext<Toasts>({
  toast: () => {},
  removeLater: () => {},
  settle: async () => {},
  hidden: new Set(),
});

export const useToast = () => useContext(Context);

export function ToastProvider({ children }: { children: (toast: ReactNode) => ReactNode }) {
  const [message, setMessage] = useState<Message | null>(null);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const [held, setHeld] = useState(false);
  const waiting = useRef<Pending | null>(null);
  const count = useRef(0);

  const show = useCallback((text: string, undo?: () => void) => {
    count.current += 1;
    setHeld(false);
    setMessage({ key: count.current, text, undo });
  }, []);

  const unhide = useCallback((id: string) => {
    setHidden((now) => new Set([...now].filter((x) => x !== id)));
  }, []);

  const settle = useCallback(async () => {
    const pending = waiting.current;
    if (pending === null) return;
    waiting.current = null;
    setMessage(null);
    try {
      await pending.commit(false);
      await pending.after();
    } catch (err) {
      show(`${pending.failed}, so it is back. ${explain(err)}`);
    }
    unhide(pending.id);
  }, [show, unhide]);

  const toast = useCallback(
    (text: string, undo?: () => void) => {
      void settle();
      show(text, undo);
    },
    [settle, show],
  );

  const removeLater = useCallback(
    (text: string, pending: Pending) => {
      void settle();
      waiting.current = pending;
      setHidden((now) => new Set([...now, pending.id]));
      show(text, () => {
        waiting.current = null;
        unhide(pending.id);
      });
    },
    [settle, show, unhide],
  );

  // The clock stops while the message is pointed at or holds the focus.
  useEffect(() => {
    if (message === null || held) return;
    const timer = window.setTimeout(() => {
      setMessage(null);
      void settle();
    }, SHOW_MS);
    return () => window.clearTimeout(timer);
  }, [message, held, settle]);

  // Closing the app is not an undo.
  useEffect(() => {
    const leave = () => {
      void waiting.current?.commit(true).catch(() => {});
      waiting.current = null;
    };
    window.addEventListener("pagehide", leave);
    return () => window.removeEventListener("pagehide", leave);
  }, []);

  const value = useMemo(
    () => ({ toast, removeLater, settle, hidden }),
    [toast, removeLater, settle, hidden],
  );

  return (
    <Context.Provider value={value}>
      {children(
        <div className="toast-slot" role="status">
          {message ? (
            <div
              className="toast"
              key={message.key}
              onPointerEnter={() => setHeld(true)}
              onPointerLeave={() => setHeld(false)}
              onFocus={() => setHeld(true)}
              onBlur={() => setHeld(false)}
            >
              <span>{message.text}</span>
              {message.undo ? (
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    message.undo?.();
                    setMessage(null);
                  }}
                >
                  Undo
                </button>
              ) : null}
            </div>
          ) : null}
        </div>,
      )}
    </Context.Provider>
  );
}
