import type { ReactNode } from "react";

import { Empty } from "./parts/Empty";
import { SyncBanner } from "./parts/SyncBanner";
import { ToastProvider } from "./parts/Toast";
import { Link, match, useRoute, type Route } from "./router";
import { About } from "./screens/About";
import { Add } from "./screens/Add";
import { Bin } from "./screens/Bin";
import { Collection } from "./screens/Collection";
import { Home } from "./screens/Home";
import { Import } from "./screens/Import";
import { LocationPage } from "./screens/LocationPage";
import { Locations } from "./screens/Locations";
import { More } from "./screens/More";
import { Needs } from "./screens/Needs";
import { Scan } from "./screens/Scan";
import { Settings } from "./screens/Settings";
import { Setup } from "./screens/Setup";
import { SignIn } from "./screens/SignIn";
import { TitlePage } from "./screens/TitlePage";
import { Waiting } from "./screens/Waiting";
import { Wishlists } from "./screens/Wishlists";
import { SessionGate, type Gate } from "./session";

const PAGES = [
  { to: "/", label: "Home" },
  { to: "/collection", label: "Collection" },
  { to: "/add", label: "Add" },
  { to: "/wishlists", label: "Wishlists" },
  { to: "/more", label: "More" },
];

function Links({ path }: { path: string }) {
  return PAGES.map((page) => (
    <Link key={page.to} to={page.to} aria-current={path === page.to ? "page" : undefined}>
      {page.label}
    </Link>
  ));
}

/** The three rows of the page: top bar with its notice, the view and the bottom tabs. */
export function Frame({
  path,
  notice,
  children,
}: {
  path?: string;
  notice?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <header className="top">
        <span className="logo">
          Bower<span>Shelf</span>
        </span>
        {path === undefined ? null : (
          <nav className="top-links" aria-label="Pages">
            <Links path={path} />
          </nav>
        )}
        {notice}
      </header>
      <main>{children}</main>
      {path === undefined ? null : (
        <nav className="bottom-tabs" aria-label="Pages">
          <Links path={path} />
        </nav>
      )}
    </>
  );
}

function screen(route: Route): ReactNode {
  if (match("/", route.path)) return <Home />;
  if (match("/collection", route.path)) return <Collection query={route.query} />;
  if (match("/add", route.path)) return <Add key={route.query.toString()} query={route.query} />;
  if (match("/import", route.path)) return <Import query={route.query} />;
  const title = match("/title/:id", route.path);
  if (title) return <TitlePage key={title.id} id={title.id!} />;
  if (match("/wishlists", route.path)) return <Wishlists query={route.query} />;
  if (match("/locations", route.path)) return <Locations />;
  const location = match("/locations/:id", route.path);
  if (location) return <LocationPage key={location.id} id={location.id!} />;
  if (match("/waiting", route.path)) return <Waiting />;
  if (match("/scan", route.path)) return <Scan query={route.query} />;
  if (match("/needs", route.path)) return <Needs />;
  if (match("/bin", route.path)) return <Bin />;
  if (match("/more", route.path)) return <More />;
  if (match("/settings", route.path)) return <Settings />;
  if (match("/about", route.path)) return <About />;
  return (
    <Empty title="There is nothing here">
      <Link to="/">Go to the home page</Link>
    </Empty>
  );
}

function SignedOut({ gate }: { gate: Gate }) {
  const { state } = gate;
  return (
    <Frame>
      {state.at === "loading" ? <Empty title="Loading…" /> : null}
      {state.at === "failed" && state.offline ? (
        <Empty title="This phone has no copy yet">
          <p>
            BowerShelf cannot be reached. Connect once, sign in, and keep the app open until Home
            says <b>Up to date</b>. After that it opens without a connection.
          </p>
          <button type="button" onClick={gate.retry}>
            Try again
          </button>
        </Empty>
      ) : null}
      {state.at === "failed" && !state.offline ? (
        <Empty title="BowerShelf did not answer">
          <p>{state.message}</p>
          <button type="button" onClick={gate.retry}>
            Try again
          </button>
        </Empty>
      ) : null}
      {state.at === "setup" ? <Setup gate={gate} /> : null}
      {state.at === "signed-out" ? <SignIn gate={gate} /> : null}
    </Frame>
  );
}

function Pages() {
  const route = useRoute();
  return (
    <Frame path={route.path} notice={<SyncBanner />}>
      {screen(route)}
    </Frame>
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
