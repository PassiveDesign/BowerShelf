// Who is signed in, and the small lists every screen needs.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import { api, ApiError, messageOf, onSignedOut, setCsrf } from "./api/client";
import type { CategoryInfo, Location, Settings, User } from "./api/types";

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
}

export type State =
  | { at: "loading" }
  | { at: "failed"; message: string }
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
  return { user, users, locations, categories, settings };
}

async function start(): Promise<State> {
  try {
    const reply = await api.get<SignedInReply>("/session");
    setCsrf(reply.csrf_token);
    return { at: "signed-in", ...(await loadShared(reply.user)) };
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) {
      return { at: "failed", message: messageOf(error) };
    }
  }
  const setup = await api.get<{ needed: boolean }>("/setup");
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
}

export function SessionGate({
  signedOutView,
  children,
}: {
  signedOutView: (gate: Gate) => ReactNode;
  children: ReactNode;
}) {
  const [state, setState] = useState<State>({ at: "loading" });

  const retry = useCallback(() => {
    setState({ at: "loading" });
    start().then(setState, (error: unknown) =>
      setState({ at: "failed", message: messageOf(error) }),
    );
  }, []);

  useEffect(() => {
    onSignedOut(() => {
      setCsrf("");
      setState((now) => (now.at === "signed-in" ? { at: "signed-out" } : now));
    });
    retry();
  }, [retry]);

  const signedIn = useCallback(async (reply: SignedInReply) => {
    setCsrf(reply.csrf_token);
    setState({ at: "signed-in", ...(await loadShared(reply.user)) });
  }, []);

  if (state.at !== "signed-in") return signedOutView({ state, signedIn, retry });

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
      setState({ at: "signed-out" });
    },
  };
  return <Context.Provider value={session}>{children}</Context.Provider>;
}

export function personName(users: User[], id: string): string {
  if (id === "shared") return "Shared";
  return users.find((user) => user.id === id)?.display_name ?? "Someone";
}
