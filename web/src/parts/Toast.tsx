import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import { messageOf } from "../api/client";

export interface Message {
  text: string;
  undo?: () => Promise<void>;
}

const Context = createContext<(message: Message) => void>(() => {});
const SHOWN_MS = 10_000;

export function useToast(): (message: Message) => void {
  return useContext(Context);
}

/** One message at a time, for ten seconds. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<Message | null>(null);
  const show = useCallback((next: Message) => setMessage({ ...next }), []);

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(null), SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [message]);

  return (
    <Context.Provider value={show}>
      {children}
      <div className="toast-place" role="status">
        {message ? (
          <div className="toast">
            <span>{message.text}</span>
            {message.undo ? (
              <button
                type="button"
                onClick={() => {
                  const undo = message.undo!;
                  setMessage(null);
                  undo().catch((error: unknown) => show({ text: messageOf(error) }));
                }}
              >
                Undo
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    </Context.Provider>
  );
}
