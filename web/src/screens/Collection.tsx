// One type's collection: search, filters and sorting, all kept in the address.
import { useEffect, useMemo, useState } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { ListItem, Page, Unsorted } from "../api/types";
import { moduleFor } from "../categories";
import type { CategoryModule } from "../categories/contract";
import { pagesFor, type Pages } from "../lib/pages";
import { starWords } from "../lib/stars";
import { Dialog } from "../parts/Dialog";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { ListRow } from "../parts/ListRow";
import { Recent } from "../parts/Recent";
import { RunningImport } from "../parts/RunningImport";
import { NO_STATUS } from "../parts/StatusChoice";
import { VirtualList } from "../parts/VirtualList";
import { carried } from "../pick/address";
import { arrivedByBack, Link, navigate } from "../router";
import { useSession } from "../session";
import { unsortedPath } from "./SortOut";

const number = new Intl.NumberFormat("en-AU");
const DETAIL = "f.";
const SORTS = [
  { key: "name", label: "Name" },
  { key: "created_at", label: "Date added" },
  { key: "year", label: "Year" },
  { key: "price", label: "Price paid" },
];

// Newest, latest and best first is what these are usually for.
const NEWEST_FIRST = ["created_at", "last_played", "rating"];

type Set = (changes: Record<string, string>) => void;

/** What the server is asked: this type's, narrowed by what the address says. */
export function apiQuery(type: string, query: URLSearchParams): URLSearchParams {
  const asked = new URLSearchParams({ category: type });
  for (const name of ["q", "owner", "sort", "order"]) {
    const value = query.get(name);
    if (value) asked.set(name, value);
  }
  const location = query.get("location");
  if (location) asked.set("location_id", location);
  const rated = query.get("rated");
  if (rated) asked.set("rated", rated);
  // "status" says owned or wanted, so mine has another name in the address.
  const mine = query.get("mine");
  if (mine) asked.set("play_status", mine);
  const status = query.get("status") ?? "owned";
  if (status === "owned") asked.set("owned", "true");
  if (status === "wanted") asked.set("wishlist", "any");
  for (const [name, value] of query) {
    if (name.startsWith(DETAIL) && value) {
      asked.append("filter", `${name.slice(DETAIL.length)}:${value}`);
    }
  }
  return asked;
}

export const activeCount = (query: URLSearchParams) =>
  [...query.keys()].filter(
    (name) =>
      ["owner", "location", "status", "rated", "mine"].includes(name) || name.startsWith(DETAIL),
  ).length;

/** What Clear empties: everything but the search text. */
export const clearing = (query: URLSearchParams): Record<string, string> =>
  Object.fromEntries(
    [...query.keys()].filter((name) => name !== "q").map((name) => [name, ""]),
  );

function DetailFilter({
  category,
  filter,
  value,
  onChange,
}: {
  category: string;
  filter: CategoryModule["filters"][number];
  value: string;
  onChange: (value: string) => void;
}) {
  const used = useLoad<{ value: string; count: number }[]>(
    `/categories/${encodeURIComponent(category)}/values/${filter.key}`,
  );
  const offered =
    filter.options ?? (used.data ?? []).map((item) => ({ value: item.value, label: item.value }));
  const listed = !value || offered.some((option) => option.value === value);
  return (
    <label>
      {filter.label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Any</option>
        {listed ? null : <option value={value}>{value}</option>}
        {offered.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function Filters({
  type: category,
  query,
  set,
}: {
  type: string;
  query: URLSearchParams;
  set: Set;
}) {
  const { users, locations } = useSession();
  const module = moduleFor(category);
  const sorts = [
    ...SORTS,
    ...(module?.plays ? [{ key: "last_played", label: module.plays.last }] : []),
    { key: "rating", label: "My rating" },
    ...(module?.sorts ?? []),
  ];

  const select = (
    label: string,
    name: string,
    choices: { value: string; label: string }[],
    onChange: (value: string) => void = (value) => set({ [name]: value }),
  ) => (
    <label>
      {label}
      <select value={query.get(name) ?? ""} onChange={(event) => onChange(event.target.value)}>
        {choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <>
      {select("Status", "status", [
        { value: "", label: "Owned" },
        { value: "wanted", label: "Wanted" },
        { value: "both", label: "Both" },
      ])}
      {select("Owner", "owner", [
        { value: "", label: "Anyone" },
        { value: "shared", label: "Shared" },
        ...users.map((user) => ({ value: user.id, label: user.display_name })),
      ])}
      {select("Location", "location", [
        { value: "", label: "Anywhere" },
        ...locations.map((location) => ({ value: location.id, label: location.name })),
      ])}
      {select("My rating at least", "rated", [
        { value: "", label: "Any" },
        ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((halves) => ({
          value: String(halves),
          label: starWords(halves),
        })),
      ])}
      {module?.statuses
        ? select("My status", "mine", [
            { value: "", label: "Any" },
            ...module.statuses.map((status) => ({ value: status.key, label: status.label })),
            { value: "none", label: NO_STATUS },
          ])
        : null}
      {module?.filters.map((filter) => (
        <DetailFilter
          key={`${category}-${filter.key}`}
          category={category}
          filter={filter}
          value={query.get(DETAIL + filter.key) ?? ""}
          onChange={(value) => set({ [DETAIL + filter.key]: value })}
        />
      ))}
      {select(
        "Sort by",
        "sort",
        sorts.map((sort) => ({ value: sort.key === "name" ? "" : sort.key, label: sort.label })),
        // Newest first is what "date added" is usually for.
        (value) => set({ sort: value, order: NEWEST_FIRST.includes(value) ? "desc" : "" }),
      )}
      {select("Order", "order", [
        { value: "", label: "Ascending" },
        { value: "desc", label: "Descending" },
      ])}
    </>
  );
}

function Results({
  type,
  label,
  pages,
  query,
}: {
  type: string;
  label: string;
  pages: Pages<ListItem>;
  query: URLSearchParams;
}) {
  const { users, user } = useSession();
  const [, redraw] = useState(0);
  useEffect(() => pages.subscribe(() => redraw((turn) => turn + 1)), [pages]);
  const total = pages.total;
  const narrowed = !!query.get("q") || activeCount(query) > 0;
  return (
    <>
      {/* The newest belong to the list as it stands, not to a search of it. */}
      {!narrowed && total ? <Recent type={type} /> : null}
      <p className="muted" role="status">
        {total === null
          ? "Loading…"
          : `${number.format(total)} ${total === 1 ? "title" : "titles"}`}
      </p>
      {pages.error ? (
        <div>
          <ErrorNote message={messageOf(pages.error)} />
          <button type="button" onClick={() => pages.retry()}>
            Try again
          </button>
        </div>
      ) : null}
      {total === 0 ? (
        <Empty title={narrowed ? `Nothing in ${label} matches` : `Nothing in ${label} yet`}>
          {!narrowed && moduleFor(type) ? (
            <Link className="button-link primary" to={typePath(type, "add")}>
              Add to {label}
            </Link>
          ) : null}
        </Empty>
      ) : null}
      <VirtualList pages={pages} label="Titles">
        {(item) => (
          <ListRow
            item={item}
            module={moduleFor(item.category)}
            label={label}
            users={users}
            me={user?.id}
            showPrice={query.get("sort") === "price"}
          />
        )}
      </VirtualList>
    </>
  );
}

/** The way to the quick screen, while any game is left for it. */
function ToGoThrough({ type, query }: { type: string; query: URLSearchParams }) {
  const { data } = useLoad<Unsorted>(unsortedPath(type, query));
  const count = data?.ids.length ?? 0;
  const again = data?.again.length ?? 0;
  if (!count && !again) return null;
  const words = count
    ? `${number.format(count)} ${count === 1 ? "game has" : "games have"} no status`
    : `${number.format(again)} in your Backlog ${again === 1 ? "was" : "were"} played since`;
  const kept = carried(query, query.get("q") ?? "");
  kept.delete("mine");
  return (
    <p>
      {words}. <Link to={typePath(type, "p/statuses", kept)}>Go through them</Link>
    </p>
  );
}

export function Collection({ type, query }: { type: string; query: URLSearchParams }) {
  const [filtering, setFiltering] = useState(false);
  const inAddress = query.get("q") ?? "";
  const [typed, setTyped] = useState(inAddress);
  useEffect(() => setTyped(inAddress), [inAddress]);
  const { categories } = useSession();
  const label = categories.find((one) => one.key === type)?.label ?? type;
  const module = moduleFor(type);

  const set: Set = (changes) => {
    const next = new URLSearchParams(window.location.search);
    next.delete("category"); // the path says the type
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    navigate(typePath(type, "", next), { replace: true });
  };

  useEffect(() => {
    if (typed === inAddress) return;
    const timer = window.setTimeout(() => set({ q: typed }), 250);
    return () => window.clearTimeout(timer);
  }, [typed]);

  const asked = apiQuery(type, query).toString();
  const pages = useMemo(
    () =>
      pagesFor<ListItem>(
        asked,
        (offset, limit, signal) =>
          api.get<Page<ListItem>>(`/titles?${asked}&offset=${offset}&limit=${limit}`, signal),
        arrivedByBack(),
      ),
    [asked],
  );
  const count = activeCount(query);
  const clear = () => set(clearing(query));
  const [, redraw] = useState(0);
  useEffect(() => pages.subscribe(() => redraw((turn) => turn + 1)), [pages]);
  // Neither known here nor holding anything: no type at all.
  const known = categories.some((one) => one.key === type);
  const refused = pages.error instanceof ApiError && pages.error.code === "unknown_category";
  const missing = !known && !inAddress && !count && (pages.total === 0 || refused);

  // The heading is the same element either way, so that the focus stays on it.
  const heading = <Heading>{missing ? "There is no type like that here" : "Collection"}</Heading>;
  if (missing) {
    return (
      <div className="page">
        {heading}
        <Link to="/">Go to the home page</Link>
      </div>
    );
  }
  return (
    <div className="page">
      {heading}
      <RunningImport type={type} />
      <div className="search-row" role="search">
        <input
          type="search"
          aria-label="Search your collection"
          placeholder="Name, person, barcode or note"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <button type="button" className="filter-toggle" onClick={() => setFiltering(true)}>
          Filters{count ? ` (${count})` : ""}
        </button>
        {module?.picker ? (
          <Link className="button-link" to={typePath(type, "p/pick", carried(query, typed))}>
            Pick one for me
          </Link>
        ) : null}
      </div>
      <div className="filters on-page">
        <Filters type={type} query={query} set={set} />
        {count ? (
          <button type="button" onClick={clear}>
            Clear
          </button>
        ) : null}
      </div>
      {module?.statuses ? <ToGoThrough type={type} query={query} /> : null}
      <Results key={asked} type={type} label={label} pages={pages} query={query} />
      {filtering ? (
        <Dialog title="Filters" onClose={() => setFiltering(false)}>
          <div className="filters">
            <Filters type={type} query={query} set={set} />
          </div>
          <div className="dialog-actions">
            <button type="button" onClick={clear}>
              Clear
            </button>
            <button type="button" className="primary" onClick={() => setFiltering(false)}>
              Done
            </button>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}
