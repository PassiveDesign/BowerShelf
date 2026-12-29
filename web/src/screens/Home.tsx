import { useState, type FormEvent } from "react";

import { useLoad } from "../api/load";
import type { Duplicate, Home as HomeData, Scan } from "../api/types";
import { moduleFor } from "../categories";
import { useLink } from "../local/link";
import { run, useSync } from "../local/sync";
import { BackupLine } from "../parts/Backups";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { ListRow } from "../parts/ListRow";
import { when } from "../parts/SyncBanner";
import { Link, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");

/** When the phone's copy was last brought up to date, and what is going on. */
function Synced() {
  const { state } = useLink();
  const { busy, upToDate, readerMissing, error, syncedAt, waiting } = useSync();
  const now = busy
    ? "Syncing…"
    : error
      ? error
      : state === "offline"
        ? "Offline"
        : state === "expired"
          ? "Sign in to sync"
          : readerMissing
            ? "The barcode reader could not be stored. It is tried again at the next sync"
            : upToDate
            ? "Up to date"
            : "";
  return (
    <div className="actions">
      <span role="status">{now}</span>
      {syncedAt ? <span className="muted">Last synced {when(syncedAt)}</span> : null}
      <button type="button" disabled={busy} onClick={() => void run()}>
        {error || readerMissing ? "Try again" : "Sync now"}
      </button>
      {waiting ? <Link to="/waiting">{number.format(waiting)} waiting to upload</Link> : null}
    </div>
  );
}

/** The first few saved barcodes, and how many records may be doubled. */
function Waiting() {
  const scans = useLoad<{ items: Scan[] }>("/scans").data?.items ?? [];
  const flags = useLoad<{ items: Duplicate[] }>("/duplicates").data?.items.length ?? 0;
  if (!scans.length && !flags) return null;
  return (
    <section className="block">
      <h2>Needs details</h2>
      <ul className="list">
        {scans.slice(0, 3).map((scan) => (
          <li key={scan.id}>
            {scan.code}
            {scan.note ? ` · ${scan.note}` : ""}
          </li>
        ))}
      </ul>
      {flags ? (
        <p>
          {number.format(flags)} possible {flags === 1 ? "duplicate" : "duplicates"}
        </p>
      ) : null}
      <p>
        <Link to="/needs">See what needs details</Link>
      </p>
    </section>
  );
}

export function Home() {
  const { users, categories } = useSession();
  const { data, error } = useLoad<HomeData>("/home");
  const [query, setQuery] = useState("");
  const label = (key: string) => categories.find((item) => item.key === key)?.label ?? key;

  function search(event: FormEvent) {
    event.preventDefault();
    navigate(`/collection?${new URLSearchParams({ q: query })}`);
  }

  return (
    <div className="page">
      <Heading>Home</Heading>
      <form className="search-row" role="search" onSubmit={search}>
        <input
          type="search"
          aria-label="Search your collection"
          placeholder="Do we own this?"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit">Search</button>
      </form>
      <div>
        <Link className="button-link" to="/scan">
          Scan a barcode
        </Link>
      </div>
      <ErrorNote message={error?.message} />
      <Synced />
      <BackupLine />
      <Waiting />
      {data && data.recent.length === 0 && data.wanted === 0 ? (
        <Empty title="Nothing on the shelves yet">
          <p>Add the first thing by hand. It can be something you own or something you want.</p>
          <Link className="button-link primary" to="/add">
            Add something
          </Link>
        </Empty>
      ) : null}
      {data && data.counts.length > 0 ? (
        <section className="block">
          <h2>By category</h2>
          <div className="actions">
            {data.counts.map((count) => (
              <Link
                key={count.category}
                className="button-link"
                to={`/collection?${new URLSearchParams({ category: count.category })}`}
              >
                {label(count.category)}: {number.format(count.titles)}
              </Link>
            ))}
          </div>
        </section>
      ) : null}
      {data && data.wanted > 0 ? (
        <p>
          <Link to="/wishlists">{number.format(data.wanted)} wanted</Link>
        </p>
      ) : null}
      {data && data.recent.length > 0 ? (
        <section className="block">
          <h2>Recently added</h2>
          <ul className="list">
            {data.recent.map((item) => (
              <li key={item.id}>
                <ListRow
                  item={item}
                  module={moduleFor(item.category)}
                  label={label(item.category)}
                  users={users}
                />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
