export type Details = Record<string, unknown>;

export interface User {
  id: string;
  username: string;
  display_name: string;
  is_admin: boolean;
  version: number;
}

interface Versioned {
  id: string;
  version: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

interface Queueable extends Versioned {
  /** Added on this phone and not on the server yet. */
  waiting?: boolean;
}

export interface Location extends Versioned {
  name: string;
}

export interface Copy extends Queueable {
  title_id: string;
  owner: string; // a user id, or "shared"
  location_id: string | null;
  quantity: number;
  price_cents: number | null;
  currency: string | null;
  purchase_date: string | null;
  bought_from: string | null;
  notes: string | null;
  details: Details;
}

export interface Photo extends Versioned {
  copy_id: string;
  width: number;
  height: number;
}

export interface Entry extends Queueable {
  title_id: string;
  user_id: string;
  priority: 1 | 2 | 3;
  target_price_cents: number | null;
  currency: string | null;
  link: string | null;
  notes: string | null;
  /** Never present on your own list. */
  marked_by?: string | null;
}

/** What stands for a title: a photo of a copy, or a picture stored from a vendor. */
export interface CoverRef {
  type: "photo" | "cover";
  source?: string; // of a stored cover: the service it came from
  album?: boolean; // of the album, not of this very release
  id: string;
}

export interface TitleRecord extends Queueable {
  category: string;
  name: string;
  year: number | null;
  barcodes: string[];
  details: Details;
  cover_photo_id: string | null;
}

/** That a title was played or read through, on one day. */
export interface Play extends Queueable {
  title_id: string;
  played_on: string; // YYYY-MM-DD
  user_ids: string[];
  /** The app that sent it. Missing in a copy kept by an older version. */
  app?: string | null;
}

/** A key another program signs in with. The key itself is not among these. */
export interface AppKey {
  id: string;
  name: string;
  user_id: string; // who made it
  permissions: ("read" | "record")[];
  created_at: string;
  last_used_at: string | null;
}

export interface NewAppKey extends AppKey {
  key: string; // in the answer that made it, and nowhere after
}

/** One person's rating of a title; `half_stars` null once taken back. */
export interface Rating extends Versioned {
  title_id: string;
  user_id: string;
  half_stars: number | null; // 1 to 10
}

/** One person's status of a title; null once cleared. */
export interface Status extends Versioned {
  title_id: string;
  user_id: string;
  status: string | null;
  set_at: string;
}

/** What a service says about one person's playing of one of its games. */
export interface Playtime extends Versioned {
  title_id: string;
  user_id: string;
  source: string; // "steam"
  ref: string; // the service's id
  minutes: number;
  last_played_on: string | null;
  grew_at: string | null; // when an import last found more than before
}

export interface Title extends TitleRecord {
  cover: CoverRef | null;
  copies: Copy[];
  photos: Photo[];
  wishlist: Entry[];
  plays: Play[];
  /** Those taken back too: a save names the version it was made against. */
  ratings: Rating[];
  statuses: Status[];
  playtimes: Playtime[];
}

export interface Summary {
  copies: number;
  quantity: number;
  owners: string[];
  location_ids: string[];
  lowest_price: { cents: number; currency: string } | null;
  wanted_by: string[];
  cover: CoverRef | null;
  last_played: string | null;
  ratings: { user_id: string; half_stars: number }[];
  statuses: { user_id: string; status: string }[];
}

export interface ListItem extends TitleRecord {
  summary: Summary;
}

export interface Page<Item> {
  items: Item[];
  total: number;
}

export interface WishItem extends Entry {
  title: {
    id: string;
    name: string;
    category: string;
    year: number | null;
    details: Details;
    copies: Copy[];
    cover: CoverRef | null;
  };
}

/** A barcode saved to be looked up later. */
export interface Scan extends Queueable {
  user_id: string;
  code: string;
  owner: string;
  note: string | null;
  title_id: string | null;
}

/** One of the two records behind a flag. `owner` is null for a title. */
export interface Side {
  id: string;
  title_id: string;
  name: string;
  category: string;
  owner: string | null;
}

/** Two records that may be the same thing. */
export interface Duplicate extends Versioned {
  kind: "title" | "copy";
  first_id: string;
  second_id: string;
  first: Side;
  second: Side;
}

export interface CategoryInfo {
  key: string;
  label: string;
  allows_stacks: boolean;
  filters: {
    key: string;
    label: string;
    scope: "title" | "copy";
    path: string;
    /** Missing in an account kept by an older version, which had only "equals". */
    match?: "equals" | "spans" | "at_most";
    upper?: string;
  }[];
  sorts: { key: string; label: string; path: string }[];
  /** How one can be picked at random. Missing in an account kept by an older version. */
  pick?: { filters: string[]; leaves_out: string } | null;
  /** What playing one is called. Missing in an account kept by an older version. */
  plays?: { button: string; last: string; times: [string, string] } | null;
  /** Missing in an account kept by an older version. */
  statuses?: { key: string; label: string; meaning: string; unplayed: boolean }[];
  /** A copy detail that means the copy is in no location. Missing in an older kept account. */
  no_place?: string;
  /** Title details that name creators, for search. */
  people: string[];
  lookups: {
    key: string;
    label: string;
    inputs: string[];
    compare?: boolean;
    scans?: string[] | null;
    by_title?: boolean;
    /** Whether this service's pictures may be shown. Missing in an older kept account. */
    pictures?: boolean;
  }[];
  /** Missing in an account kept by an older version. */
  stores_covers?: boolean;
  imports: { key: string; label: string; hint: string }[];
  /** Collections asked for by name. Missing in an account kept by an older version. */
  accounts?: {
    key: string;
    label: string;
    hint: string;
    service: string;
    account_label: string;
    /** It lists somebody's own games, to be brought in again and again. */
    library?: boolean;
    /** What a person is told before it starts. */
    statement?: string[];
    /** Offered only where the service has its key. */
    only_with_key?: boolean;
    configured?: boolean;
  }[];
}

/** Every title that can be picked, by ID. */
export interface PickTitles {
  ids: string[];
  /** When each was last played, in the order of `ids`. */
  last_played?: (string | null)[];
  skipped: number; // lack what a chosen filter needs
  left_out: number; // never picked, though they match
}

/** Owned titles without a status of mine, and those in my Backlog played since. */
export interface Unsorted {
  ids: string[];
  again: string[];
}

export interface PickOffers {
  owners: string[];
  location_ids: string[];
  filters: Record<string, string[]>;
}

export interface Candidate {
  ref: string;
  name: string;
  detail: string;
  link: string;
  image: string | null;
  /** The vendor's names for what it is, such as a format. */
  formats?: string[];
  /** In a scan's answer: the categories that take it for their own. */
  categories?: string[];
}

export interface LookupTrouble {
  code: string;
  message: string;
  seconds: number | null;
}

/** What one service said about a scanned code. */
export interface ScanFound {
  lookup: string;
  label: string;
  categories: string[];
  candidates: Candidate[];
  more: boolean;
  problem: LookupTrouble | null;
}

export interface Remembered {
  category: string;
  name: string;
  lookup: string | null;
  ref: string | null;
  title_id: string | null;
}

export interface ShopAnswer {
  asked: boolean;
  label: string;
  title: string;
  categories?: string[]; // whose thing the shop says it is; empty when it does not say
  problem: LookupTrouble | null;
}

/** A category that is searched by name when a code means nothing to it. */
export interface ByTitle {
  category: string;
  lookup: string;
  label: string;
}

export interface ShopReply {
  shop: ShopAnswer | null;
  by_title: ByTitle[];
}

export interface ScanReply extends ShopReply {
  code: string;
  remembered: Remembered[];
  found: ScanFound[];
}

export interface Code {
  text: string;
  where: string;
  kind: string;
}

/** What tells one candidate from another. */
export interface Comparison {
  ref: string;
  year: number | null;
  date: string;
  country: string;
  format: string;
  companies: [string, string][]; // role, name
  codes: Code[];
  notes: string;
}

export interface SearchReply {
  candidates: Candidate[];
  more: boolean;
}

export interface Draft {
  name: string;
  year: number | null;
  barcodes: string[];
  details: Details;
}

export interface FetchReply {
  ref: string;
  link: string;
  draft: Draft;
  image: string | null;
}

export interface Service {
  key: string;
  label: string;
  needs: string[];
  configured: boolean;
  state: "no_key" | "unused" | "ok" | "busy" | "refused" | "failed";
  notice: string;
  page?: string;
  stores_covers?: boolean | null; // null: there is no setting for it
}

export interface CoverCounts {
  waiting: number;
  not_found: number;
  /** Missing from a server of an earlier version, as is `unreachable`. */
  failed?: number;
  unreachable?: { key: string; label: string }[];
}

export interface ImportRow {
  line: number;
  name: string;
  detail: string;
}

export interface ImportPreview {
  digest: string;
  currency: string;
  counts: Record<
    | "rows"
    | "cards"
    | "titles"
    | "new"
    | "same"
    | "changed"
    | "removed"
    | "missing"
    | "unmatched",
    number
  >;
  new: (ImportRow & {
    quantity: number;
    price_cents: number | null;
    have: number;
    similar: boolean;
    /** An account's preview: a game of this name is here with no id to match. */
    namesake?: boolean;
  })[];
  changed: (ImportRow & { from: number; to: number })[];
  removed: (ImportRow & { quantity: number })[];
  missing: { name: string; detail: string; quantity: number }[];
  unmatched: (ImportRow & { reason: string })[];
  unmatched_csv: string;
  earlier: { owner: string; at: string }[];
}

export interface ImportDone {
  batch_id: string;
  titles_added: number;
  added: number;
  changed?: number; // of a file, or of an account that counts copies
  // Of a library.
  joined?: number;
  backlog?: number;
  refreshed?: number;
  unmatched?: number;
}

/** An account's import, as the server works on it. */
export interface ImportJob {
  id: string;
  category: string;
  importer: string;
  owner: string;
  location_id: string | null;
  state: "asking" | "details" | "ready" | "failed" | "done";
  done: number;
  total: number;
  /** Seconds of a wait the service asked for. */
  pause: number;
  code: string;
  message: string;
  result: ImportDone | null;
}

export interface AccountPreview extends ImportPreview {
  notes: string[];
  /** Rows that asking again could pick up. */
  again: number;
}

/** One game of a library's preview that is not simply there already. */
export interface LibraryRow {
  line: number;
  name: string;
  match: string; // the name it is known by, or ""
  minutes: number | null;
  last_played: string | null;
  reason: string;
  options: { id: string; label: string }[];
}

export type LibrarySection =
  "new" | "joined" | "choose" | "unmatched" | "apart" | "left_out" | "removed";

export type LibraryPreview = Record<LibrarySection, LibraryRow[]> & {
  counts: Record<LibrarySection | "rows" | "same" | "missing", number>;
  missing: { name: string }[];
  /** No game has any time or date. */
  untimed: boolean;
  notes: string[];
  again: number;
  digest: string;
};

export interface Settings {
  version: string;
  currency: string;
  photo_max_bytes: number;
}

export interface BackupStatus {
  running: boolean;
  last: {
    name: string;
    kind: "nightly" | "asked" | "upgrade";
    made_at: string;
    bytes: number;
    titles: number;
    copies: number;
    pictures: number;
  } | null;
  kept: number;
  damaged: string[];
  problem: { at: string; message: string } | null;
  attention: "" | "failed" | "old" | "none";
  next_at: string;
  time_zone: string;
}

export interface ExportInfo {
  titles: number;
  photos: number;
  bytes: number;
  busy: boolean;
  categories: { key: string; label: string; titles: number }[];
}

export interface Home {
  recent: ListItem[];
  counts: { category: string; titles: number; quantity: number }[];
  wanted: number;
}

export interface BinItem {
  deletion_id: string;
  type: "title" | "copy" | "wishlist" | "photo" | "location" | "scan" | "play";
  name: string;
  detail: string;
  /** Of the title it is about; null for a place or a saved barcode. */
  category: string | null;
  deleted_at: string;
  expires_at: string;
}

/** What a search of every type finds: a few of each, with how many there are. */
export interface SearchGroups {
  groups: { category: string; total: number; items: ListItem[] }[];
}

/** The newest of one type. */
export interface Recent {
  items: ListItem[];
}

/** One item of the sync feed. */
export interface Change {
  seq: number;
  type: string;
  id: string;
  op: "upsert" | "delete";
  version: number;
  data: Record<string, unknown> | null;
}

export interface SyncPage {
  changes: Change[];
  next: string;
  has_more: boolean;
  remaining: number;
}

export type AdditionType = "title" | "copy" | "wishlist" | "scan" | "play";

export interface Addition {
  type: AdditionType;
  id: string;
  data: Record<string, unknown>;
}

export interface FieldProblem {
  field: string;
  message: string;
}

export interface AdditionResult {
  id: string;
  status: "added" | "already" | "refused" | "failed";
  code: string | null;
  message: string | null;
  errors: FieldProblem[];
  notes: string[];
  possible_duplicates: string[];
}

export interface LocatedCopy extends Copy {
  title: { id: string; name: string; category: string };
}
