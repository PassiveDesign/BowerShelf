// What covers every type: a tile for each, a search of all of them, and what waits.
import { useEffect, useState, type FormEvent } from "react";

import { typePath } from "../addresses";
import { useLoad } from "../api/load";
import type { Duplicate, Home as HomeData, Scan, SearchGroups } from "../api/types";
import { moduleFor } from "../categories";
import { useLink } from "../local/link";
import { run, useSync } from "../local/sync";
import { BackupLine } from "../parts/Backups";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { ListRow } from "../parts/ListRow";
import { when } from "../parts/SyncBanner";
import { typesInOrder, usePlace } from "../place";
import { Link, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");
const titles = (count: number) => `${number.format(count)} ${count === 1 ? "title" : "titles"}`;

/** When the phone's copy was last brought up to date, and what is going on. */
function Synced() {
  const { state } = useLink();
  const { to } = usePlace();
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
      {waiting ? <Link to={to("/waiting")}>{number.format(waiting)} waiting to upload</Link> : null}
    </div>
  );
}

/** The first few saved barcodes, and how many records may be doubled. */
function Waiting() {
  const { to } = usePlace();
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
        <Link to={to("/needs")}>See what needs details</Link>
      </p>
    </section>
  );
}

/** A few of each type that match, with the way to all of them. */
function Results({ q }: { q: string }) {
  const { users, categories, user } = useSession();
  const { data, error } = useLoad<SearchGroups>(`/search?${new URLSearchParams({ q })}`);
  if (error) return <ErrorNote message={error.message} />;
  if (!data) return <p role="status">Searching…</p>;
  const found = data.groups.reduce((sum, group) => sum + group.total, 0);
  const groups = typesInOrder(categories, data.groups).flatMap((type) => {
    const group = data.groups.find((one) => one.category === type.key);
    return group ? [{ ...type, ...group }] : [];
  });
  const types = `${groups.length} ${groups.length === 1 ? "type" : "types"}`;
  return (
    <>
      <p role="status">
        {found ? `${number.format(found)} found in ${types}` : "Nothing matches"}
      </p>
      {groups.map((group) => (
        <section key={group.key} className="block">
          <h2>
            {group.label}: {number.format(group.total)} found
          </h2>
          <ul className="list">
            {group.items.map((item) => (
              <li key={item.id}>
                <ListRow
                  item={item}
                  module={moduleFor(item.category)}
                  label={group.label}
                  users={users}
                  me={user?.id}
                />
              </li>
            ))}
          </ul>
          <p>
            <Link to={typePath(group.key, "", { q })}>
              See all {number.format(group.total)} in {group.label}
            </Link>
          </p>
        </section>
      ))}
    </>
  );
}

export function Home({ query = new URLSearchParams() }: { query?: URLSearchParams }) {
  const { categories } = useSession();
  const { data, error } = useLoad<HomeData>("/home");
  const q = query.get("q")?.trim() ?? "";
  const [typed, setTyped] = useState(q);
  useEffect(() => setTyped(q), [q]);
  const counts = data?.counts ?? [];
  const empty = !!data && data.counts.length === 0 && data.wanted === 0;

  function search(event: FormEvent) {
    event.preventDefault();
    const words = typed.trim();
    navigate(words ? `/?${new URLSearchParams({ q: words })}` : "/");
  }

  return (
    <div className="page">
      <Heading>Home</Heading>
      <form className="search-row" role="search" onSubmit={search}>
        <input
          type="search"
          aria-label="Search your collection"
          placeholder="Do we own this?"
          maxLength={200}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <button type="submit">Search</button>
      </form>
      <div>
        <Link className="button-link" to="/scan">
          Scan a barcode
        </Link>
      </div>
      <ErrorNote message={error?.message} />
      {q ? <Results q={q} /> : null}
      {empty ? <p>Nothing on the shelves yet. Choose a type to add the first thing.</p> : null}
      <nav aria-label="Types">
        <ul className="types">
          {typesInOrder(categories, counts).map((type) => {
            const count = counts.find((one) => one.category === type.key)?.titles ?? 0;
            return (
              <li key={type.key}>
                <Link className="type-tile" to={typePath(type.key)}>
                  <b>{type.label}</b>{" "}
                  {/* The line is held before the number is known, so that nothing moves. */}
                  <span>{data ? titles(count) : "\u00a0"}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <p>
        <Link to="/wishlists">
          {data ? `Wishlists: ${number.format(data.wanted)} wanted` : "Wishlists"}
        </Link>
      </p>
      <Synced />
      <BackupLine />
      <Waiting />
    </div>
  );
}
