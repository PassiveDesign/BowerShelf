// The one database of this phone, and reading the copy in it.
import type { Local } from "../api/client";
import { answer } from "./answers";
import {
  currentRecords,
  forgetCopy,
  meta,
  open,
  picksInMemory,
  setMeta,
  type Account,
  type Db,
} from "./db";
import { queued } from "./queue";
import { snapshot, type Snapshot } from "./snapshot";

export const PICTURES = "bowershelf-pictures";

let opened: Promise<Db | null> | undefined;
let held = false;
let kept: { key: string; snapshot: Snapshot } | undefined;

export const database = (): Promise<Db | null> => (opened ??= open());

/** Whether there was a complete copy when last looked. */
export const holding = (): boolean => held;

/** Who the copy was made for. It counts only with a complete copy. */
export async function heldAccount(): Promise<Account | undefined> {
  const db = await database();
  const account = db && (await meta(db, "current")) ? await meta(db, "account") : undefined;
  held = !!account;
  return account;
}

export async function saveAccount(account: Account): Promise<void> {
  const db = await database();
  if (!db) return;
  await setMeta(db, "account", account);
  await heldAccount();
}

/** Ask the browser not to clear what is kept. It may say no. */
export function askToKeep(): void {
  if (typeof navigator !== "undefined") void navigator.storage?.persist?.().catch(() => {});
}

/** Delete the copy and its pictures, on signing out. The queue stays. */
export async function forget(): Promise<void> {
  const db = await database();
  if (db) await forgetCopy(db);
  picksInMemory.clear();
  if (typeof caches !== "undefined") await caches.delete(PICTURES);
  held = false;
  kept = undefined;
}

/** The copy with the queue over it, built again only when either changed. */
export async function current(): Promise<Snapshot | undefined> {
  const db = await database();
  const state = db && (await meta(db, "current"));
  if (!db || !state) return undefined;
  const queue = await queued(db);
  const key = JSON.stringify([state.generation, state.cursor, queue]);
  if (kept?.key !== key) {
    const records = await currentRecords(db);
    if (!records) return undefined;
    const currency = (await meta(db, "account"))?.settings.currency;
    kept = { key, snapshot: snapshot(records, queue, currency) };
  }
  return kept.snapshot;
}

const HANDLED =
  /^\/(home|search|recent|users|locations(\/counts)?|categories(\/[^/]+\/values\/[^/]+)?|settings|titles(\/[^/]+(\/live-image)?)?|wishlist|copies|scans|duplicates|unsorted|pick\/(titles|offers))(\?|$)/;

export const local: Local = {
  handles: (path) => HANDLED.test(path),
  ready: async () => !!(await heldAccount()),
  async read(path) {
    const account = await heldAccount();
    const copy = account && (await current());
    return copy ? answer(path, copy, account) : undefined;
  },
  async queuedTitle(id) {
    const db = await database();
    return !!db && (await queued(db)).some((entry) => entry.type === "title" && entry.id === id);
  },
};

/** For tests: close the database so that the next call opens it anew. */
export async function closeCopy(): Promise<void> {
  (await opened)?.close();
  opened = undefined;
  held = false;
  kept = undefined;
}
