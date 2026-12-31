// The stored records and the queue, arranged for answering what a screen asks.
import type {
  Copy,
  Details,
  Duplicate,
  Entry,
  Location,
  Photo,
  Play,
  Playtime,
  Rating,
  Scan,
  Status,
  TitleRecord,
  User,
} from "../api/types";
import { fromScan } from "../scan/barcode";
import type { Queued, Stored } from "./db";

/** `first` stands for the server's row order. It is never part of an answer. */
export type Held<Record> = Record & { first: number };

export type StoredFlag = Omit<Duplicate, "first" | "second">;

export interface Cover {
  id: string;
  title_id: string;
  source?: string; // ends in ":album" for the album's cover
}

export interface Snapshot {
  titles: Map<string, Held<TitleRecord>>;
  copies: Map<string, Held<Copy>>;
  copiesOf: Map<string, Held<Copy>[]>; // by title
  entries: Map<string, Held<Entry>>;
  entriesOf: Map<string, Held<Entry>[]>; // by title
  photosOf: Map<string, Held<Photo>[]>; // by copy
  coverOf: Map<string, Cover>; // by title
  playsOf: Map<string, Play[]>; // by title, the newest first
  ratingsOf: Map<string, Rating[]>; // by title, by person
  statusesOf: Map<string, Status[]>; // by title, by person
  playtimesOf: Map<string, Playtime[]>; // by title, by person
  locations: Map<string, Location>;
  users: User[];
  scans: Scan[];
  duplicates: StoredFlag[];
  byBarcode: Map<string, Set<string>>; // code to title ids
}

/** Text in the order of its code points, as SQLite compares it. */
export function compare(a: string, b: string): number {
  const length = Math.min(a.length, b.length);
  for (let index = 0; index < length; ) {
    const left = a.codePointAt(index)!;
    const right = b.codePointAt(index)!;
    if (left !== right) return left - right;
    index += left > 0xffff ? 2 : 1;
  }
  return a.length - b.length;
}

export const byId = <Record extends { created_at: string; id: string }>(a: Record, b: Record) =>
  compare(a.created_at, b.created_at) || compare(a.id, b.id);

const byRow = <Record extends { created_at: string; first: number }>(a: Record, b: Record) =>
  compare(a.created_at, b.created_at) || a.first - b.first;

const WAITING_FIRST = 2 ** 52; // after anything the server numbered

function grouped<Record>(items: Iterable<Record>, key: (item: Record) => string) {
  const groups = new Map<string, Record[]>();
  for (const item of items) {
    const group = groups.get(key(item));
    if (group) group.push(item);
    else groups.set(key(item), [item]);
  }
  return groups;
}

type Data = Record<string, unknown>;

/** A queued record in the server's form, as far as the phone can know it. */
function overlay(queue: readonly Queued[], known: ReadonlySet<string>, currency: string) {
  const titles: Held<TitleRecord>[] = [];
  const copies: Held<Copy>[] = [];
  const entries: Held<Entry>[] = [];
  const scans: Scan[] = [];
  const plays: Play[] = [];
  const completed = new Set<string>(); // scans that an addition will clear
  let number = 0;

  const made = (entry: Queued, id: string) => ({
    id,
    version: 0,
    created_at: entry.queued_at,
    updated_at: entry.queued_at,
    deleted_at: null,
    waiting: true,
  });
  const priced = (data: Data, key: string) => ({
    [key]: (data[key] as number | null | undefined) ?? null,
    currency: (data.currency as string | null | undefined) ?? (data[key] != null ? currency : null),
  });
  const copy = (entry: Queued, data: Data, id: string, titleId: string) => {
    if (known.has(id)) return;
    copies.push({
      ...made(entry, id),
      title_id: titleId,
      owner: String(data.owner),
      location_id: (data.location_id as string | null | undefined) ?? null,
      quantity: (data.quantity as number | undefined) ?? 1,
      ...(priced(data, "price_cents") as { price_cents: number | null; currency: string | null }),
      purchase_date: (data.purchase_date as string | null | undefined) ?? null,
      bought_from: (data.bought_from as string | null | undefined) ?? null,
      notes: (data.notes as string | null | undefined) ?? null,
      details: (data.details as Details | undefined) ?? {},
      first: WAITING_FIRST + number++,
    });
  };
  const wish = (entry: Queued, data: Data, id: string, titleId: string) => {
    if (known.has(id)) return;
    entries.push({
      ...made(entry, id),
      title_id: titleId,
      user_id: entry.user_id,
      priority: (data.priority as Entry["priority"] | undefined) ?? 2,
      ...(priced(data, "target_price_cents") as {
        target_price_cents: number | null;
        currency: string | null;
      }),
      link: (data.link as string | null | undefined) ?? null,
      notes: (data.notes as string | null | undefined) ?? null,
      first: WAITING_FIRST + number++,
    });
  };

  for (const entry of queue) {
    const data = entry.data;
    if (typeof data.scan_id === "string") completed.add(data.scan_id);
    if (entry.type === "title") {
      if (!known.has(entry.id)) {
        const codes = ((data.barcodes as string[] | undefined) ?? []).map(
          (code) => fromScan("", code) ?? code,
        );
        titles.push({
          ...made(entry, entry.id),
          category: String(data.category),
          name: String(data.name ?? "").trim(),
          year: (data.year as number | null | undefined) ?? null,
          barcodes: [...new Set(codes)].sort(),
          details: (data.details as Details | undefined) ?? {},
          cover_photo_id: null,
          first: WAITING_FIRST + number++,
        });
      }
      for (const item of (data.copies as Data[] | undefined) ?? []) {
        copy(entry, item, String(item.id), entry.id);
      }
      const wanted = data.wishlist as Data | null | undefined;
      if (wanted) wish(entry, wanted, String(wanted.id), entry.id);
    } else if (entry.type === "copy") {
      copy(entry, data, entry.id, String(data.title_id));
    } else if (entry.type === "wishlist") {
      wish(entry, data, entry.id, String(data.title_id));
    } else if (entry.type === "play") {
      if (known.has(entry.id)) continue;
      plays.push({
        ...made(entry, entry.id),
        title_id: String(data.title_id),
        played_on: String(data.played_on ?? entry.queued_at.slice(0, 10)),
        user_ids: [...((data.user_ids as string[] | undefined) ?? [entry.user_id])].sort(),
      });
    } else if (entry.type === "scan" && !known.has(entry.id)) {
      scans.push({
        ...made(entry, entry.id),
        user_id: entry.user_id,
        code: fromScan("", String(data.code)) ?? String(data.code),
        owner: String(data.owner),
        note: (data.note as string | null | undefined) ?? null,
        title_id: null,
      });
    }
  }
  return { titles, copies, entries, scans, plays, completed };
}

export function snapshot(
  records: readonly Stored[],
  queue: readonly Queued[] = [],
  currency = "AUD",
): Snapshot {
  const found: Record<string, Held<Data & { id: string }>[]> = {};
  for (const record of records) {
    if (!record.data) continue;
    (found[record.type] ??= []).push({ ...record.data, id: record.id, first: record.first });
  }
  const of = <Type>(type: string) => (found[type] ?? []) as unknown as Held<Type>[];
  const plain = <Type>(type: string) =>
    of<Type>(type).map(({ first: _, ...record }) => record as unknown as Type);

  // A deleted record is still known: its queued twin must not bring it back.
  const added = overlay(queue, new Set(records.map((record) => record.id)), currency);
  const titles = new Map(
    [...of<TitleRecord>("title"), ...added.titles].map((title) => [title.id, title]),
  );
  const copies = [...of<Copy>("copy"), ...added.copies].filter((c) => titles.has(c.title_id));
  const entries = [...of<Entry>("wishlist"), ...added.entries].filter((e) =>
    titles.has(e.title_id),
  );
  const byBarcode = new Map<string, Set<string>>();
  for (const title of titles.values()) {
    for (const code of title.barcodes) {
      byBarcode.set(code, (byBarcode.get(code) ?? new Set()).add(title.id));
    }
  }
  const copiesOf = grouped(copies, (copy) => copy.title_id);
  for (const group of copiesOf.values()) group.sort(byId);
  const entriesOf = grouped(entries, (entry) => entry.title_id);
  for (const group of entriesOf.values()) {
    group.sort((a, b) => a.priority - b.priority || byId(a, b));
  }
  const photosOf = grouped(of<Photo>("photo"), (photo) => photo.copy_id);
  for (const group of photosOf.values()) group.sort(byRow);

  const playsOf = grouped(
    [...plain<Play>("play"), ...added.plays].filter((play) => titles.has(play.title_id)),
    (play) => play.title_id,
  );
  for (const group of playsOf.values()) {
    group.sort((a, b) => compare(b.played_on, a.played_on) || byId(b, a));
  }
  const byPerson = <Record extends { title_id: string; user_id: string }>(records: Record[]) => {
    const groups = grouped(records, (record) => record.title_id);
    for (const group of groups.values()) group.sort((a, b) => compare(a.user_id, b.user_id));
    return groups;
  };

  return {
    titles,
    playsOf,
    ratingsOf: byPerson(plain<Rating>("rating")),
    statusesOf: byPerson(plain<Status>("status")),
    playtimesOf: byPerson(
      plain<Playtime>("playtime").sort(
        (a, b) => compare(a.source, b.source) || compare(a.ref, b.ref),
      ),
    ),
    copies: new Map(copies.map((copy) => [copy.id, copy])),
    copiesOf,
    entries: new Map(entries.map((entry) => [entry.id, entry])),
    entriesOf,
    photosOf,
    coverOf: new Map(plain<Cover>("cover").map((cover) => [cover.title_id, cover])),
    locations: new Map(plain<Location>("location").map((location) => [location.id, location])),
    users: plain<User>("user").sort((a, b) => compare(a.username, b.username)),
    scans: [...plain<Scan>("scan"), ...added.scans]
      .filter((scan) => scan.title_id === null && !added.completed.has(scan.id))
      .sort(byId),
    duplicates: plain<StoredFlag>("duplicate").sort(byId),
    byBarcode,
  };
}
