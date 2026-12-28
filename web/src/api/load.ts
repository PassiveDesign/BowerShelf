import { useCallback, useEffect, useState } from "react";

import { useLink } from "../local/link";
import { api, ApiError } from "./client";

export interface Loaded<T> {
  data: T | undefined;
  error: ApiError | undefined;
  reload: () => void;
}

/**
 * Fetch a path, again when it changes, on `reload`, and when the link or the local data
 * changes. A late reply is ignored.
 */
export function useLoad<T>(path: string): Loaded<T> {
  const [state, setState] = useState<{ path: string; data?: T; error?: ApiError }>({ path });
  const [turn, setTurn] = useState(0);
  const { version } = useLink();
  useEffect(() => {
    const abort = new AbortController();
    api.get<T>(path, abort.signal).then(
      (data) => {
        if (!abort.signal.aborted) setState({ path, data });
      },
      (error: unknown) => {
        if (abort.signal.aborted || !(error instanceof ApiError)) return;
        // What is already shown stays when the server cannot be asked again.
        setState((now) =>
          error.status === 0 && now.path === path && now.data !== undefined
            ? now
            : { path, error },
        );
      },
    );
    return () => abort.abort();
  }, [path, turn, version]);
  const reload = useCallback(() => setTurn((value) => value + 1), []);
  const fresh = state.path === path ? state : undefined;
  return { data: fresh?.data, error: fresh?.error, reload };
}
