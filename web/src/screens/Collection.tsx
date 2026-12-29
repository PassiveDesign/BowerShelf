// The whole collection: category tabs, search, filters and sorting, all kept in the address.
import { useEffect, useId, useMemo, useState } from "react";

import { api, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { ListItem, Page } from "../api/types";
import { moduleFor } from "../categories";
import type { CategoryModule } from "../categories/contract";
import { pagesFor, type Pages } from "../lib/pages";
import { Dialog } from "../parts/Dialog";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { ListRow } from "../parts/ListRow";
import { panelId, tabId, Tabs } from "../parts/Tabs";
import { VirtualList } from "../parts/VirtualList";
import { arrivedByBack, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");
const DETAIL = "f.";
const SORTS = [
  { key: "name", label: "Name" },
  { key: "created_at", label: "Date added" },
  { key: "year", label: "Year" },
  { key: "price", label: "Price paid" },
];

type Set = (changes: Record<string, string>) => void;

/** What the server is asked, from what the address says. */
export function apiQuery(query: URLSearchParams): URLSearchParams {
  const asked = new URLSearchParams();
  for (const name of ["q", "category", "owner", "sort", "order"]) {
    const value = query.get(name);
    if (value) asked.set(name, value);
  }
  const location = query.get("location");
  if (location) asked.set("location_id", location);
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
    (name) => ["owner", "location", "status"].includes(name) || name.startsWith(DETAIL),
  ).length;

/** What choosing a tab changes: the category, and what only the old one understands. */
export function tabChange(query: URLSearchParams, category: string): Record<string, string> {
  const changes: Record<string, string> = { category };
  for (const name of query.keys()) if (name.startsWith(DETAIL)) changes[name] = "";
  // A category's own sort means nothing in another.
  if (!SORTS.some((sort) => sort.key === query.get("sort"))) changes.sort = "";
  return changes;
}

/** The address as this page can use it: a category that is not here counts as all of them. */
export function usable(query: URLSearchParams, categories: readonly { key: string }[]) {
  const category = query.get("category");
  if (!category || categories.some((item) => item.key === category)) return query;
  const next = new URLSearchParams(query);
  for (const name of Object.keys(tabChange(query, ""))) next.delete(name);
  return next;
}

/** What Clear empties: everything but the search text and the tab. */
export const clearing = (query: URLSearchParams): Record<string, string> =>
  Object.fromEntries(
    [...query.keys()].filter((name) => name !== "q" && name !== "category").map((name) => [name, ""]),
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

function Filters({ query, set }: { query: URLSearchParams; set: Set }) {
  const { users, locations } = useSession();
  const category = query.get("category") ?? "";
  const module = moduleFor(category);
  const sorts = [...SORTS, ...(module?.sorts ?? [])];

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
        (value) => set({ sort: value, order: value === "created_at" ? "desc" : "" }),
      )}
      {select("Order", "order", [
        { value: "", label: "Ascending" },
        { value: "desc", label: "Descending" },
      ])}
    </>
  );
}

function Results({ pages, showPrice }: { pages: Pages<ListItem>; showPrice: boolean }) {
  const { users, categories } = useSession();
  const [, redraw] = useState(0);
  useEffect(() => pages.subscribe(() => redraw((turn) => turn + 1)), [pages]);
  const total = pages.total;
  return (
    <>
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
      {total === 0 ? <Empty title="Nothing matches" /> : null}
      <VirtualList pages={pages} label="Titles">
        {(item) => (
          <ListRow
            item={item}
            module={moduleFor(item.category)}
            label={categories.find((one) => one.key === item.category)?.label ?? item.category}
            users={users}
            showPrice={showPrice}
          />
        )}
      </VirtualList>
    </>
  );
}

export function Collection({ query }: { query: URLSearchParams }) {
  const [filtering, setFiltering] = useState(false);
  const inAddress = query.get("q") ?? "";
  const [typed, setTyped] = useState(inAddress);
  useEffect(() => setTyped(inAddress), [inAddress]);
  const { categories } = useSession();
  const id = useId();
  const shown = usable(query, categories);
  const chosen = shown.get("category") ?? "";
  const tabs = [
    { key: "", label: "All" },
    ...categories.map(({ key, label }) => ({ key, label })),
  ];

  const set: Set = (changes) => {
    const next = new URLSearchParams(window.location.search);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    const text = next.toString();
    navigate(text ? `/collection?${text}` : "/collection", { replace: true });
  };

  useEffect(() => {
    if (typed === inAddress) return;
    const timer = window.setTimeout(() => set({ q: typed }), 250);
    return () => window.clearTimeout(timer);
  }, [typed]);

  const asked = apiQuery(shown).toString();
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
  const count = activeCount(shown);
  const clear = () => set(clearing(query));

  return (
    <div className="page">
      <Heading>Collection</Heading>
      <Tabs
        id={id}
        label="Categories"
        tabs={tabs}
        chosen={chosen}
        // Choosing the tab already chosen is not a change, so it clears nothing.
        onChoose={(key) => {
          if (key !== chosen) set(tabChange(query, key));
        }}
      />
      <div
        role="tabpanel"
        id={panelId(id)}
        aria-labelledby={tabId(id, tabs.findIndex((tab) => tab.key === chosen))}
        className="tab-panel"
      >
        {shown !== query ? (
          <p className="muted">That category is not here, so everything is shown</p>
        ) : null}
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
        </div>
        <div className="filters on-page">
          <Filters query={shown} set={set} />
          {count ? (
            <button type="button" onClick={clear}>
              Clear
            </button>
          ) : null}
        </div>
        <Results key={asked} pages={pages} showPrice={shown.get("sort") === "price"} />
      </div>
      {filtering ? (
        <Dialog title="Filters" onClose={() => setFiltering(false)}>
          <div className="filters">
            <Filters query={shown} set={set} />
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
