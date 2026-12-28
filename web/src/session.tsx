// Who is signed in, and the small lists every screen needs.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { api, ApiError, messageOf, onSignedOut, setCsrf } from "./api/client";
import type { CategoryInfo, Location, Settings, User } from "./api/types";
import { database, forget, heldAccount, holding, saveAccount } from "./local/copy";
import { link, useLink } from "./local/link";
import { queued } from "./local/queue";
import { watch } from "./local/reach";
import { exclusive, run, startSync, syncStatus } from "./local/sync";

export interface Shared {
  user: User;
  users: User[];
  locations: Location[];
  categories: CategoryInfo[];
  settings: Settings;
}

export interface Session extends Shared {
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
  /** Show the sign-in form again, keeping the copy behind it. */
  signInAgain: () => void;
}

export type State =
  | { at: "loading" }
  | { at: "failed"; message: string; offline: boolean }
  | { at: "setup" }
  | { at: "signed-out" }
  | ({ at: "signed-in" } & Shared);

interface SignedInReply {
  user: User;
  csrf_token: string;
}

async function loadShared(user: User): Promise<Shared> {
  const [users, locations, categories, settings] = await Promise.all([
    api.get<User[]>("/users"),
    api.get<Location[]>("/locations"),
    api.get<CategoryInfo[]>("/categories"),
    api.get<Settings>("/settings"),
  ]);
  if (link.get().state === "online") await saveAccount({ user, categories, settings });
  return { user, users, locations, categories, settings };
}

/** How long to wait for the server before opening on the copy. */
const PATIENCE = 2500;
/** And when there is nothing to open in its place. */
const WITHOUT_COPY = 10_000;

export async function start(): Promise<State> {
  const held = await heldAccount();
  try {
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      throw new ApiError(0, "offline", "Offline");
    }
    const reply = await api.fetch<SignedInReply>(
      "/session",
      undefined,
      held ? PATIENCE : WITHOUT_COPY,
      false,
    );
    setCsrf(reply.csrf_token);
    link.set("online");
    return { at: "signed-in", ...(await loadShared(reply.user)) };
  } catch (error) {
    const expired = error instanceof ApiError && error.status === 401;
    if (held) {
      link.set(expired ? "expired" : "offline");
      return { at: "signed-in", ...(await loadShared(held.user)) };
    }
    if (!expired) {
      const offline = error instanceof ApiError && error.status === 0;
      if (offline) link.set("offline");
      return { at: "failed", message: messageOf(error), offline };
    }
  }
  link.set("online");
  const setup = await api.fetch<{ needed: boolean }>("/setup");
  return setup.needed ? { at: "setup" } : { at: "signed-out" };
}

const Context = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("Not signed in");
  return session;
}

export interface Gate {
  state: State;
  signedIn: (reply: SignedInReply) => Promise<void>;
  retry: () => void;
  /** Set when signing in again with the copy still there. */
  keepBrowsing?: () => void;
  waiting?: number;
}

export function SessionGate({
  signedOutView,
  children,
}: {
  signedOutView: (gate: Gate) => ReactNode;
  children: ReactNode;
}) {
  const [state, setState] = useState<State>({ at: "loading" });
  const [again, setAgain] = useState<{ waiting: number } | null>(null);
  const { version } = useLink();
  const seen = useRef(version);

  const retry = useCallback(() => {
    setState({ at: "loading" });
    start().then(setState, (error: unknown) =>
      setState({ at: "failed", message: messageOf(error), offline: false }),
    );
  }, []);

  useEffect(() => {
    onSignedOut(() => {
      setCsrf("");
      // With a copy the page stays, and offers to sign in.
      if (holding()) link.set("expired");
      else setState((now) => (now.at === "signed-in" ? { at: "signed-out" } : now));
    });
    retry();
  }, [retry]);

  // Nothing to show until the server is there: try again by itself when it is.
  const waiting = state.at === "failed" && state.offline;
  useEffect(() => (waiting ? watch({ back: retry }) : undefined), [waiting, retry]);

  const here = state.at === "signed-in";
  useEffect(() => (here ? startSync() : undefined), [here]);

  // The people and places may have changed, or now come from somewhere else.
  useEffect(() => {
    if (seen.current === version) return;
    seen.current = version;
    if (state.at !== "signed-in") return;
    void (async () => {
      const user = (await heldAccount())?.user ?? state.user;
      const fresh = await loadShared(user);
      setState((now) => (now.at === "signed-in" ? { at: "signed-in", ...fresh } : now));
    })().catch(() => {});
  }, [version, state]);

  const signedIn = useCallback(async (reply: SignedInReply) => {
    setCsrf(reply.csrf_token);
    if (holding()) {
      // The upload goes first; it says when the server is to be asked again.
      setAgain(null);
      await saveAccount({ ...(await heldAccount())!, user: reply.user });
      setState((now) => (now.at === "signed-in" ? { ...now, user: reply.user } : now));
      void run();
      return;
    }
    link.set("online");
    setState({ at: "signed-in", ...(await loadShared(reply.user)) });
  }, []);

  if (state.at !== "signed-in") return signedOutView({ state, signedIn, retry });
  if (again) {
    return signedOutView({
      state: { at: "signed-out" },
      signedIn,
      retry,
      keepBrowsing: () => setAgain(null),
      waiting: again.waiting,
    });
  }

  const { at: _, ...shared } = state;
  const session: Session = {
    ...shared,
    refresh: async () => {
      const fresh = await loadShared(shared.user);
      setState({ at: "signed-in", ...fresh });
    },
    signOut: async () => {
      await api.remove("/session");
      setCsrf("");
      await exclusive(forget);
      link.reset();
      syncStatus.reset();
      setState({ at: "signed-out" });
    },
    signInAgain: () => {
      void (async () => {
        const db = await database();
        setAgain({ waiting: db ? (await queued(db)).filter((e) => e.state !== "sent").length : 0 });
      })();
    },
  };
  return <Context.Provider value={session}>{children}</Context.Provider>;
}
