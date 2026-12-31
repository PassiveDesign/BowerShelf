// What the server would answer, worked out from the local copy. Where the server breaks a
// tie by ID, so does this; where it goes by row order, `first` stands for it (see snapshot).
import { ApiError } from "../api/client";
import type { CategoryInfo, Copy, CoverRef, Photo, Summary, TitleRecord } from "../api/types";
import { normalise } from "../scan/barcode";
import type { Account } from "./db";
import { fold, terms } from "./fold";
import { byId, compare, type Held, type Snapshot } from "./snapshot";

const RECENT = 8;
const VALUES = 200;

const invalid = (code: string, message: string) => new ApiError(422, code, message);

/** A record without what only the phone keeps. */
function plain<Record extends { first: number }>({ first: _, ...record }: Record) {
  return record;
}

/** As SQLite's NOCASE: only the letters A to Z. */
const nocase = (text: string) => text.replace(/[A-Z]+/g, (run) => run.toLowerCase());

/** The values `json_each` would list for a detail. */
function listed(value: unknown): unknown[] {
  if (value === undefined) return [];
  if (Array.isArray(value)) return value;
  if (typeof value === "object" && value !== null) return Object.values(value);
  return [value];
}

/** As `CAST(value AS TEXT)`. */
function asText(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === "boolean") return value ? "1" : "0";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

const has = (details: Record<string, unknown>, path: string, value: string) =>
  listed(details[path]).some((item) => asText(item) === value);

type Filter = CategoryInfo["filters"][number] & { value: string };

/** As the server's: whether a title allows what is asked for; null where it does not say. */
export function fits(filter: Filter, details: Record<string, unknown>): boolean | null {
  if (!filter.match || filter.match === "equals") return has(details, filter.path, filter.value);
  const number = Number(filter.value);
  const low = details[filter.path] as number | null | undefined;
  if (filter.match === "at_most") return low === null || low === undefined ? null : low <= number;
  const high = details[filter.upper ?? ""] as number | null | undefined;
  if (low === null || low === undefined || high === null || high === undefined) return null;
  return low <= number && high >= number;
}

type Value = string | number | null;

/** SQLite's order: nothing, then numbers, then text without regard to ASCII case. */
function compareValues(a: Value, b: Value): number {
  if (a === null || b === null) return a === b ? 0 : a === null ? -1 : 1;
  if (typeof a === "number") return typeof b === "number" ? a - b : -1;
  return typeof b === "number" ? 1 : compare(nocase(a), nocase(b));
}

/** The value at `field` or `field[0]` of the details. */
function extract(details: Record<string, unknown>, path: string): Value {
  const [field = "", index] = path.split("[");
  let value = details[field];
  if (index !== undefined) value = Array.isArray(value) ? value[Number.parseInt(index, 10)] : null;
  if (typeof value === "number" || typeof value === "string") return value;
  return asText(value);
}

const copiesOf = (held: Snapshot, titleId: string) => held.copiesOf.get(titleId) ?? [];
const entriesOf = (held: Snapshot, titleId: string) => held.entriesOf.get(titleId) ?? [];

function photosOfTitle(held: Snapshot, titleId: string): Held<Photo>[] {
  return copiesOf(held, titleId).flatMap((copy) => held.photosOf.get(copy.id) ?? []);
}

/** The chosen photo, then the vendor's picture, then the oldest photo. */
export function coverOf(held: Snapshot, title: TitleRecord): CoverRef | null {
  const photos = photosOfTitle(held, title.id).sort(
    (a, b) => compare(a.created_at, b.created_at) || a.first - b.first,
  );
  if (photos.some((photo) => photo.id === title.cover_photo_id)) {
    return { type: "photo", id: title.cover_photo_id! };
  }
  const stored = held.coverOf.get(title.id);
  if (stored) {
    const source = stored.source ?? "";
    const service = source.replace(/:album$/, "");
    return { type: "cover", id: stored.id, source: service, album: service !== source };
  }
  return photos.length ? { type: "photo", id: photos[0]!.id } : null;
}

function lowest(held: Snapshot, titleId: string): { cents: number; currency: string } | null {
  let found: { cents: number; currency: string } | null = null;
  for (const copy of copiesOf(held, titleId)) {
    if (copy.price_cents !== null && (!found || copy.price_cents < found.cents)) {
      found = { cents: copy.price_cents, currency: copy.currency! };
    }
  }
  return found;
}

export function summary(held: Snapshot, title: TitleRecord): Summary {
  const copies = copiesOf(held, title.id);
  return {
    copies: copies.length,
    quantity: copies.reduce((sum, copy) => sum + copy.quantity, 0),
    owners: [...new Set(copies.map((copy) => copy.owner))],
    location_ids: [...new Set(copies.flatMap((copy) => copy.location_id ?? []))],
    lowest_price: lowest(held, title.id),
    wanted_by: [...entriesOf(held, title.id)].sort(byId).map((entry) => entry.user_id),
    cover: coverOf(held, title),
    last_played: lastPlayed(held, title.id),
    ratings: (held.ratingsOf.get(title.id) ?? []).flatMap(({ user_id, half_stars }) =>
      half_stars === null ? [] : [{ user_id, half_stars }],
    ),
    statuses: (held.statusesOf.get(title.id) ?? []).flatMap(({ user_id, status }) =>
      status === null ? [] : [{ user_id, status }],
    ),
  };
}

const item = (held: Snapshot, title: Held<TitleRecord>) => ({
  ...plain(title),
  summary: summary(held, title),
});

function searchText(
  held: Snapshot,
  title: TitleRecord,
  category: CategoryInfo | undefined,
): string {
  const texts: unknown[] = [title.name];
  for (const field of category?.people ?? []) texts.push(...listed(title.details[field]));
  texts.push(...title.barcodes);
  for (const copy of copiesOf(held, title.id)) texts.push(copy.notes);
  for (const entry of entriesOf(held, title.id)) texts.push(entry.notes);
  return fold(texts.filter(Boolean).join("\n"));
}

const unfinished = () =>
  new ApiError(0, "offline", "Connect once so that this phone can finish updating");

/** The `filter=key:value` of a question, checked as the server checks them. */
function asked(category: CategoryInfo | undefined, query: URLSearchParams): Filter[] {
  return query.getAll("filter").map((text) => {
    const colon = text.indexOf(":");
    const spec = category?.filters.find((one) => one.key === text.slice(0, colon));
    if (colon < 0 || !spec) {
      // An account kept by an older version may not have heard of this filter yet.
      if (colon >= 0 && category && category.pick === undefined) throw unfinished();
      throw invalid("unknown_filter", "There is no such filter");
    }
    const value = text.slice(colon + 1);
    if (spec.match && spec.match !== "equals" && !/^[1-9][0-9]{0,5}$/.test(value)) {
      throw invalid("bad_filter", "That filter needs a whole number");
    }
    return { ...spec, value };
  });
}

/** The newest of the plays recorded here and the dates a service gave. */
const lastPlayed = (held: Snapshot, titleId: string) =>
  (held.playtimesOf.get(titleId) ?? []).reduce(
    (latest, { last_played_on: day }) =>
      day && (latest === null || day > latest) ? day : latest,
    held.playsOf.get(titleId)?.[0]?.played_on ?? null,
  );

/** The signed-in person's rating, in half stars, or null. */
const ratingOf = (held: Snapshot, account: Account, titleId: string) =>
  held.ratingsOf.get(titleId)?.find((one) => one.user_id === account.user.id)?.half_stars ?? null;

const statusOf = (held: Snapshot, account: Account, titleId: string) =>
  held.statusesOf.get(titleId)?.find((one) => one.user_id === account.user.id);

/** The `rated` and `play_status` of a question, checked as the server checks them. */
function mine(category: CategoryInfo | undefined, query: URLSearchParams) {
  const rated = query.get("rated");
  if (rated !== null && !/^([1-9]|10)$/.test(rated)) {
    throw invalid("bad_filter", "A rating is from 1 to 10 half stars");
  }
  const status = query.get("play_status");
  if (status !== null) {
    if (query.get("category") === null) {
      throw invalid("category_required", "That filter needs a type");
    }
    // An account kept by an older version does not know which words there are.
    if (category && category.statuses === undefined) throw unfinished();
    const words = category?.statuses?.map((one) => one.key) ?? [];
    if (!words.length || (status !== "none" && !words.includes(status))) {
      throw invalid("unknown_status", "There is no such status");
    }
  }
  return { rated: rated === null ? null : Number(rated), status };
}

/** The titles that meet everything a question asks, in no order. */
function matching(
  held: Snapshot,
  account: Account,
  query: URLSearchParams,
  filters: readonly Filter[],
): Held<TitleRecord>[] {
  const chosen = query.get("category");
  const owner = query.get("owner");
  const location = query.get("location_id");
  const wishlist = query.get("wishlist");
  const owned = query.get("owned");
  const wanted = terms(query.get("q") ?? "");
  let barcode = query.get("barcode");
  if (barcode !== null) {
    try {
      barcode = normalise(barcode);
    } catch (error) {
      throw invalid("bad_barcode", (error as Error).message);
    }
  }
  const ofCopy = filters.filter((filter) => filter.scope === "copy");
  const { rated, status } = mine(
    account.categories.find((one) => one.key === chosen),
    query,
  );

  return [...held.titles.values()].filter((title) => {
    if (chosen !== null && title.category !== chosen) return false;
    if (barcode !== null && !title.barcodes.includes(barcode)) return false;
    const copies = copiesOf(held, title.id);
    if (
      (owner !== null || location !== null || ofCopy.length) &&
      !copies.some(
        (copy) =>
          (owner === null || copy.owner === owner) &&
          (location === null || copy.location_id === location) &&
          ofCopy.every((filter) => has(copy.details, filter.path, filter.value)),
      )
    ) {
      return false;
    }
    if (!filters.every((filter) => filter.scope !== "title" || fits(filter, title.details))) {
      return false;
    }
    if (owned !== null && copies.length > 0 !== (owned === "true")) return false;
    if (rated !== null && (ratingOf(held, account, title.id) ?? 0) < rated) return false;
    if (status !== null) {
      const said = statusOf(held, account, title.id)?.status ?? null;
      if (status === "none" ? said !== null : said !== status) return false;
    }
    if (
      wishlist !== null &&
      !entriesOf(held, title.id).some((e) => wishlist === "any" || e.user_id === wishlist)
    ) {
      return false;
    }
    if (wanted.length) {
      const own = account.categories.find((one) => one.key === title.category);
      const text = searchText(held, title, own);
      if (!wanted.every((term) => text.includes(term))) return false;
    }
    return true;
  });
}

function picking(account: Account, query: URLSearchParams) {
  const category = account.categories.find((one) => one.key === query.get("category"));
  if (!category) throw invalid("unknown_category", "There is no such type");
  if (category.pick === undefined) throw unfinished();
  if (category.pick === null) throw invalid("no_picker", "There is no picker for that type");
  return { category, pick: category.pick };
}

/** Whether a title has a detail that keeps it from ever being picked. */
const apart = (title: TitleRecord, leavesOut: string) =>
  !!leavesOut && listed(title.details[leavesOut]).some((value) => value !== null && value !== "");

/** As the server's `store.pickable`. */
function pickTitles(held: Snapshot, account: Account, query: URLSearchParams) {
  const { category, pick } = picking(account, query);
  const filters = asked(category, query);
  const ranges = filters.filter((filter) => filter.match && filter.match !== "equals");
  const rest = filters.filter((filter) => !ranges.includes(filter));
  const owned = new URLSearchParams(query);
  owned.set("owned", "true");
  const ids: string[] = [];
  let skipped = 0;
  let leftOut = 0;
  for (const title of matching(held, account, owned, rest)) {
    const found = ranges.map((filter) => fits(filter, title.details));
    if (found.includes(false)) continue;
    const lacking = found.includes(null);
    if (apart(title, pick.leaves_out)) leftOut += lacking ? 0 : 1;
    else if (lacking) skipped += 1;
    else ids.push(title.id);
  }
  ids.sort(compare);
  const last_played = ids.map((id) => lastPlayed(held, id));
  return { ids, last_played, skipped, left_out: leftOut };
}

/** As the server's `store.offers`. */
function pickOffers(held: Snapshot, account: Account, query: URLSearchParams) {
  const { category, pick } = picking(account, query);
  const live = [...held.titles.values()].filter(
    (title) =>
      title.category === category.key &&
      copiesOf(held, title.id).length &&
      !apart(title, pick.leaves_out),
  );
  const copies = live.flatMap((title) => copiesOf(held, title.id));
  const sorted = (values: (string | null)[]) =>
    [...new Set(values.filter((value): value is string => value !== null))].sort(compare);
  const wanted = category.filters.filter(
    (spec) => pick.filters.includes(spec.key) && (!spec.match || spec.match === "equals"),
  );
  return {
    owners: sorted(copies.map((copy) => copy.owner)),
    location_ids: sorted(copies.map((copy) => copy.location_id)),
    filters: Object.fromEntries(
      wanted.map((spec) => {
        const sources: { details: Record<string, unknown> }[] =
          spec.scope === "title" ? live : copies;
        const values = sources.flatMap((source) => listed(source.details[spec.path]).map(asText));
        return [spec.key, sorted(values)];
      }),
    ),
  };
}

function titles(held: Snapshot, account: Account, query: URLSearchParams) {
  const chosen = query.get("category");
  const category = account.categories.find((one) => one.key === chosen);
  const found = matching(held, account, query, asked(category, query));

  const sort = query.get("sort") ?? "name";
  const way = query.get("order") === "desc" ? -1 : 1;
  type Title = Held<TitleRecord>;
  let order: (a: Title, b: Title) => number;
  const missingLast = (value: (title: Title) => number | null) => (a: Title, b: Title) => {
    const left = value(a);
    const right = value(b);
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    return (left - right) * way;
  };
  if (sort === "name") order = (a, b) => way * compare(nocase(a.name), nocase(b.name));
  else if (sort === "created_at") order = (a, b) => way * compare(a.created_at, b.created_at);
  else if (sort === "year") order = missingLast((title) => title.year);
  else if (sort === "price") order = missingLast((t) => lowest(held, t.id)?.cents ?? null);
  else if (sort === "rating") order = missingLast((t) => ratingOf(held, account, t.id));
  else if (sort === "last_played") {
    if (category && category.plays === undefined) throw unfinished();
    if (!category?.plays) throw invalid("unknown_sort", "There is no such sort");
    // Never played is longest ago: "" comes before every date.
    order = (a, b) => way * compare(lastPlayed(held, a.id) ?? "", lastPlayed(held, b.id) ?? "");
  }
  else {
    const spec = category?.sorts.find((one) => one.key === sort);
    if (!spec) throw invalid("unknown_sort", "There is no such sort");
    order = (a, b) =>
      way * compareValues(extract(a.details, spec.path), extract(b.details, spec.path));
  }
  // The ID settles a tie, ascending even when the sort is descending.
  found.sort((a, b) => order(a, b) || compare(a.id, b.id));

  const offset = Number(query.get("offset") ?? 0);
  const limit = Number(query.get("limit") ?? 50);
  return {
    items: found.slice(offset, offset + limit).map((title) => item(held, title)),
    total: found.length,
  };
}

/** As the server's `store.unsorted`: which games wait for a status, and which were played since. */
function unsorted(held: Snapshot, account: Account, query: URLSearchParams) {
  const category = account.categories.find((one) => one.key === query.get("category"));
  if (!category) throw invalid("unknown_category", "There is no such type");
  if (category.statuses === undefined) throw unfinished();
  if (!category.statuses.length) throw invalid("no_statuses", "This type has no statuses");
  const asking = new URLSearchParams(query);
  asking.set("owned", "true");
  asking.delete("play_status");
  const found = matching(held, account, asking, asked(category, asking)).sort(
    (a, b) => compare(nocase(a.name), nocase(b.name)) || compare(a.id, b.id),
  );
  const unplayed = category.statuses.find((one) => one.unplayed)?.key;
  const playedSince = (title: TitleRecord) => {
    const said = statusOf(held, account, title.id);
    return (
      !!unplayed &&
      said?.status === unplayed &&
      ((held.playsOf.get(title.id) ?? []).some(
        (play) =>
          play.user_ids.includes(account.user.id) && compare(play.created_at, said.set_at) > 0,
      ) ||
        (held.playtimesOf.get(title.id) ?? []).some(
          (one) =>
            one.user_id === account.user.id &&
            !!one.grew_at &&
            compare(one.grew_at, said.set_at) > 0,
        ))
    );
  };
  return {
    ids: found
      .filter((title) => (statusOf(held, account, title.id)?.status ?? null) === null)
      .map((title) => title.id),
    again: found.filter(playedSince).map((title) => title.id),
  };
}

const owned = (held: Snapshot) =>
  [...held.titles.values()].filter((title) => copiesOf(held, title.id).length);

/** The newest of one category, or of all. */
function recent(held: Snapshot, category?: string) {
  const found = owned(held).filter(
    (title) => category === undefined || title.category === category,
  );
  const newest = new Map(
    found.map((title) => {
      const copies = copiesOf(held, title.id);
      return [
        title.id,
        {
          at: copies.reduce((at, c) => (compare(c.created_at, at) > 0 ? c.created_at : at), ""),
          first: Math.max(...copies.map((copy) => copy.first)),
        },
      ];
    }),
  );
  return found
    .sort((a, b) => {
      const left = newest.get(a.id)!;
      const right = newest.get(b.id)!;
      return compare(right.at, left.at) || right.first - left.first;
    })
    .slice(0, RECENT)
    .map((title) => item(held, title));
}

function home(held: Snapshot) {
  const counts = new Map<string, { category: string; titles: number; quantity: number }>();
  for (const title of owned(held)) {
    const count = counts.get(title.category) ?? {
      category: title.category,
      titles: 0,
      quantity: 0,
    };
    count.titles += 1;
    count.quantity += summary(held, title).quantity;
    counts.set(title.category, count);
  }
  return {
    recent: recent(held),
    counts: [...counts.values()].sort((a, b) => compare(a.category, b.category)),
    wanted: held.entries.size,
  };
}

const SHOWN = 5;

function searchByType(held: Snapshot, account: Account, query: URLSearchParams) {
  const q = query.get("q") ?? "";
  if (!terms(q).length) return { groups: [] };
  const found = titles(
    held,
    account,
    new URLSearchParams({ q, owned: "true", limit: String(held.titles.size) }),
  ).items;
  const groups = new Map<string, { category: string; total: number; items: typeof found }>();
  for (const one of found) {
    const group = groups.get(one.category) ?? { category: one.category, total: 0, items: [] };
    group.total += 1;
    if (group.items.length < SHOWN) group.items.push(one);
    groups.set(one.category, group);
  }
  return { groups: [...groups.values()].sort((a, b) => compare(a.category, b.category)) };
}

function title(held: Snapshot, id: string) {
  const found = held.titles.get(id);
  if (!found) throw new ApiError(404, "not_found", "There is no such title");
  const copies = copiesOf(held, id);
  return {
    ...plain(found),
    cover: coverOf(held, found),
    copies: copies.map(plain),
    photos: photosOfTitle(held, id).map(plain),
    wishlist: entriesOf(held, id).map(plain),
    plays: held.playsOf.get(id) ?? [],
    ratings: held.ratingsOf.get(id) ?? [],
    statuses: held.statusesOf.get(id) ?? [],
    playtimes: held.playtimesOf.get(id) ?? [],
  };
}

function wishlist(held: Snapshot, user: string) {
  const items = [...held.entries.values()]
    .filter((entry) => entry.user_id === user)
    .sort((a, b) => a.priority - b.priority || byId(a, b))
    .map((entry) => {
      const found = held.titles.get(entry.title_id)!;
      return {
        ...plain(entry),
        title: {
          id: found.id,
          name: found.name,
          category: found.category,
          year: found.year,
          details: found.details,
          copies: copiesOf(held, found.id).map(plain),
          cover: coverOf(held, found),
        },
      };
    });
  return { items };
}

const locationsByName = (held: Snapshot) =>
  [...held.locations.values()].sort(
    (a, b) => compare(nocase(a.name), nocase(b.name)) || compare(a.id, b.id),
  );

/** As the server's `_somewhere`: a copy that is nowhere and has no location is left out. */
function somewhere(held: Snapshot, account: Account, copy: Copy) {
  if (copy.location_id !== null) return true;
  const kind = held.titles.get(copy.title_id)?.category;
  const detail = account.categories.find((one) => one.key === kind)?.no_place;
  return !detail || copy.details[detail] === null || copy.details[detail] === undefined;
}

function copiesIn(held: Snapshot, account: Account, query: URLSearchParams) {
  const asked = query.get("location_id");
  const place = asked === "none" ? null : asked;
  const found = [...held.copies.values()]
    .filter((copy) => copy.location_id === place && somewhere(held, account, copy))
    .map((copy) => ({ copy, title: held.titles.get(copy.title_id)! }))
    .sort(
      (a, b) =>
        compare(nocase(a.title.name), nocase(b.title.name)) ||
        compare(a.title.id, b.title.id) ||
        compare(a.copy.created_at, b.copy.created_at) ||
        a.copy.first - b.copy.first,
    );
  const offset = Number(query.get("offset") ?? 0);
  const limit = Number(query.get("limit") ?? 50);
  return {
    items: found.slice(offset, offset + limit).map(({ copy, title }) => ({
      ...plain(copy),
      title: { id: title.id, name: title.name, category: title.category },
    })),
    total: found.length,
  };
}

function locationCounts(held: Snapshot, account: Account) {
  const counts: Record<string, number> = { none: 0 };
  for (const copy of held.copies.values()) {
    if (!somewhere(held, account, copy)) continue;
    const place = copy.location_id ?? "none";
    counts[place] = (counts[place] ?? 0) + copy.quantity;
  }
  return counts;
}

function values(held: Snapshot, account: Account, key: string, filterKey: string) {
  const spec = account.categories
    .find((one) => one.key === key)
    ?.filters.find((one) => one.key === filterKey);
  if (!spec) throw new ApiError(404, "not_found", "There is no such filter");
  const used = new Map<string, Set<string>>(); // value to the titles that have it
  for (const found of held.titles.values()) {
    if (found.category !== key) continue;
    const sources = spec.scope === "title" ? [found] : copiesOf(held, found.id);
    for (const source of sources) {
      for (const value of listed(source.details[spec.path])) {
        const text = asText(value);
        if (text !== null) used.set(text, (used.get(text) ?? new Set()).add(found.id));
      }
    }
  }
  return [...used]
    .map(([value, ids]) => ({ value, count: ids.size }))
    .sort((a, b) => b.count - a.count || compare(a.value, b.value))
    .slice(0, VALUES);
}

function duplicates(held: Snapshot) {
  const side = (kind: "title" | "copy", id: string) => {
    const copy = kind === "copy" ? held.copies.get(id) : undefined;
    const found = held.titles.get(kind === "copy" ? (copy?.title_id ?? "") : id);
    if (!found || (kind === "copy" && !copy)) return undefined;
    const { name, category } = found;
    return { id, title_id: found.id, name, category, owner: copy?.owner ?? null };
  };
  const items = held.duplicates.flatMap((flag) => {
    const first = side(flag.kind, flag.first_id);
    const second = side(flag.kind, flag.second_id);
    return first && second ? [{ ...flag, first, second }] : [];
  });
  return { items };
}

/** What the server would say for this path, or undefined when only the server can. */
export function answer(path: string, held: Snapshot, account: Account): unknown {
  const url = new URL(path, "http://local");
  const query = url.searchParams;
  const parts = url.pathname.split("/").slice(1).map(decodeURIComponent);
  const [first, second, third, fourth] = parts;
  if (parts.length === 1) {
    if (first === "home") return home(held);
    if (first === "search") return searchByType(held, account, query);
    if (first === "recent") return { items: recent(held, query.get("category") ?? "") };
    if (first === "users") return held.users;
    if (first === "locations") return locationsByName(held);
    if (first === "categories") return account.categories;
    if (first === "settings") return account.settings;
    if (first === "titles") return titles(held, account, query);
    if (first === "wishlist") return wishlist(held, query.get("user") ?? account.user.id);
    if (first === "copies") return copiesIn(held, account, query);
    if (first === "scans") return { items: held.scans };
    if (first === "duplicates") return duplicates(held);
    if (first === "unsorted") return unsorted(held, account, query);
  }
  if (first === "locations" && second === "counts" && parts.length === 2) {
    return locationCounts(held, account);
  }
  if (first === "pick" && second === "titles" && parts.length === 2) {
    return pickTitles(held, account, query);
  }
  if (first === "pick" && second === "offers" && parts.length === 2) {
    return pickOffers(held, account, query);
  }
  if (first === "titles" && parts.length === 2) return title(held, second!);
  if (first === "titles" && third === "live-image" && parts.length === 3) return null;
  if (first === "categories" && third === "values" && parts.length === 4) {
    return values(held, account, second!, fourth!);
  }
  return undefined;
}
