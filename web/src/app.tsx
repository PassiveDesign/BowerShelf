import { Fragment, useLayoutEffect, useState, type ReactNode } from "react";

import { moved, placed, typePath } from "./addresses";

import { EmptyPage } from "./parts/EmptyPage";
import { SyncBanner } from "./parts/SyncBanner";
import { ToastProvider } from "./parts/Toast";
import { PlaceContext, placeOf } from "./place";
import { Link, match, navigate, useRoute } from "./router";
import { About } from "./screens/About";
import { Add } from "./screens/Add";
import { Bin } from "./screens/Bin";
import { Choose } from "./screens/Choose";
import { Collection } from "./screens/Collection";
import { Home } from "./screens/Home";
import { Import } from "./screens/Import";
import { LocationPage } from "./screens/LocationPage";
import { Locations } from "./screens/Locations";
import { More } from "./screens/More";
import { moduleFor } from "./categories";
import { Needs } from "./screens/Needs";
import { Picker } from "./screens/Picker";
import { Scan } from "./screens/Scan";
import { Settings } from "./screens/Settings";
import { Setup } from "./screens/Setup";
import { SignIn } from "./screens/SignIn";
import { SortOut } from "./screens/SortOut";
import { TitlePage } from "./screens/TitlePage";
import { Waiting } from "./screens/Waiting";
import { Wishlists } from "./screens/Wishlists";
import { SessionGate, useSession, type Gate } from "./session";

const HOME = [
  ["/", "Home"],
  ["/scan", "Scan"],
  ["/more", "More"],
] as const;

const inType = (type: string) =>
  [
    ["/", "Home"],
    [typePath(type), "Collection"],
    [typePath(type, "add"), "Add"],
    [typePath(type, "wishlist"), "Wishlist"],
    [typePath(type, "more"), "More"],
  ] as const;

function Links({ path, type }: { path: string; type?: string }) {
  return (type === undefined ? HOME : inType(type)).map(([to, label]) => (
    <Link key={to} to={to} aria-current={path === to ? "page" : undefined}>
      {label}
    </Link>
  ));
}

/** The three rows of the page: top bar with its notice, the view and the bottom tabs. */
export function Frame({
  path,
  type,
  notice,
  children,
}: {
  path?: string;
  type?: { key: string; label: string };
  notice?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <header className="top">
        <span className="logo">
          Bower<span>Shelf</span>
        </span>
        {type ? <span className="type-name">{type.label}</span> : null}
        {path === undefined ? null : (
          <nav className="top-links" aria-label="Pages">
            <Links path={path} type={type?.key} />
          </nav>
        )}
        {notice}
      </header>
      <main>{children}</main>
      {path === undefined ? null : (
        <nav className="bottom-tabs" aria-label="Pages">
          <Links path={path} type={type?.key} />
        </nav>
      )}
    </>
  );
}

const nothing = (
  <EmptyPage title="There is nothing here">
    <Link to="/">Go to the home page</Link>
  </EmptyPage>
);

/** `page` is the path without the type it may be inside. */
function screen(page: string, type: string | null, query: URLSearchParams): ReactNode {
  if (type !== null) {
    if (page === "/") return <Collection type={type} query={query} />;
    if (page === "/add") return <Add key={query.toString()} type={type} query={query} />;
    if (page === "/wishlist") return <Wishlists type={type} query={query} />;
    if (page === "/import") return <Import type={type} />;
    if (page === "/choose") return <Choose key={query.toString()} query={query} />;
    if (page === "/p/pick" && moduleFor(type)?.picker) {
      return <Picker type={type} query={query} />;
    }
    if (page === "/p/statuses" && moduleFor(type)?.statuses) {
      return <SortOut type={type} query={query} />;
    }
  } else {
    if (page === "/") return <Home query={query} />;
    if (page === "/add") return <Choose key={query.toString()} query={query} />;
    if (page === "/wishlists") return <Wishlists query={query} />;
    const title = match("/title/:id", page);
    if (title) return <TitlePage key={title.id} id={title.id!} />;
  }
  if (match("/locations", page)) return <Locations />;
  const location = match("/locations/:id", page);
  if (location) return <LocationPage key={location.id} id={location.id!} />;
  if (match("/waiting", page)) return <Waiting />;
  if (match("/scan", page)) return <Scan query={query} />;
  if (match("/needs", page)) return <Needs />;
  if (match("/bin", page)) return <Bin />;
  if (match("/more", page)) return <More />;
  if (match("/settings", page)) return <Settings />;
  if (match("/about", page)) return <About />;
  return nothing;
}

export function SignedOut({ gate }: { gate: Gate }) {
  const { state } = gate;
  return (
    <Frame>
      {state.at === "loading" ? <EmptyPage title="Loading…" /> : null}
      {state.at === "failed" && state.offline ? (
        <EmptyPage title="This phone has no copy yet">
          <p>
            BowerShelf cannot be reached. Connect once, sign in, and keep the app open until Home
            says <b>Up to date</b>. After that it opens without a connection.
          </p>
          <button type="button" onClick={gate.retry}>
            Try again
          </button>
        </EmptyPage>
      ) : null}
      {state.at === "failed" && !state.offline ? (
        <EmptyPage title="BowerShelf did not answer">
          <p>{state.message}</p>
          <button type="button" onClick={gate.retry}>
            Try again
          </button>
        </EmptyPage>
      ) : null}
      {state.at === "setup" ? <Setup gate={gate} /> : null}
      {state.at === "signed-out" ? <SignIn gate={gate} /> : null}
    </Frame>
  );
}

export function Pages() {
  const route = useRoute();
  const { categories } = useSession();
  // An address of an earlier version is replaced, so that Back is not trapped.
  const to = moved(route.path, route.query);
  useLayoutEffect(() => {
    if (to !== null) navigate(to, { replace: true });
  }, [to]);
  const { type: addressed, page } = placed(route.path);

  // A title's address has no type: its page says it once loaded. Until then the menu is that
  // of the page before.
  const id = addressed === null ? match("/title/:id", page)?.id : undefined;
  const [told, setTold] = useState<Record<string, string>>({});
  const [last, setLast] = useState<string | null>(null);
  const type = id === undefined ? addressed : (told[id] ?? last);
  if (to === null && type !== last) setLast(type);
  const belongs = (own: string) => {
    if (id !== undefined) {
      setTold((before) => (before[id] === own ? before : { ...before, [id]: own }));
    }
  };

  const place = placeOf(type, categories, belongs);
  return (
    <PlaceContext.Provider value={place}>
      <Frame
        path={route.path}
        type={type === null ? undefined : { key: type, label: place.label }}
        notice={<SyncBanner />}
      >
        {/* Another page is always mounted anew, so that its heading can take the focus. */}
        <Fragment key={route.path}>
          {to === null ? screen(page, addressed, route.query) : null}
        </Fragment>
      </Frame>
    </PlaceContext.Provider>
  );
}

export function App() {
  return (
    <ToastProvider>
      <SessionGate signedOutView={(gate) => <SignedOut gate={gate} />}>
        <Pages />
      </SessionGate>
    </ToastProvider>
  );
}
