import type { ReactNode } from "react";

import { Empty } from "./parts/Empty";
import { ToastProvider } from "./parts/Toast";
import { Link, match, useRoute, type Route } from "./router";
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

/** The four rows of the page: top bar, banners, the view and the bottom tabs. */
export function Frame({ path, children }: { path?: string; children: ReactNode }) {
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
      </header>
      <div className="banners" />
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
  if (match("/", route.path)) return <Empty title="BowerShelf" />;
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
      {state.at === "failed" ? (
        <Empty title="BowerShelf did not answer">
          <p>{state.message}</p>
          <button type="button" onClick={gate.retry}>
            Try again
          </button>
        </Empty>
      ) : null}
      {state.at === "setup" || state.at === "signed-out" ? <Empty title="Sign in" /> : null}
    </Frame>
  );
}

function Pages() {
  const route = useRoute();
  return <Frame path={route.path}>{screen(route)}</Frame>;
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
