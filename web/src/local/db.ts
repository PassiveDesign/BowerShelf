// What the phone keeps: a copy of the collection, and the things waiting to upload.
import { openDB, type DBSchema, type IDBPDatabase } from "idb";

import type { AdditionType, CategoryInfo, FieldProblem, Settings, User } from "../api/types";
import type { Memory } from "../pick/round";

/** The complete copy that screens read. */
export interface Current {
  generation: number;
  cursor: string;
  synced_at: string;
}

/** A full download on its way, beside the current copy. */
export interface Staging {
  generation: number;
  cursor: string;
  received: number;
}

/** Who was signed in, and what a screen needs that is not in the feed. */
export interface Account {
  user: User;
  categories: CategoryInfo[];
  settings: Settings;
}

interface Meta {
  current: Current;
  staging: Staging;
  account: Account;
  [key: `picks:${string}`]: Memory; // what the picker has shown; see pick/memory.ts
}

/** The same, where there is no database. */
export const picksInMemory = new Map<string, Memory>();

export interface Stored {
  generation: number;
  type: string;
  id: string;
  /** The feed number of the record's first item. It stands for the server's row order. */
  first: number;
  version: number;
  data: Record<string, unknown> | null; // null once deleted, kept so that `first` survives
}

export interface Problem {
  code: string;
  message: string;
  errors: FieldProblem[];
}

export interface Queued {
  order?: number;
  id: string;
  type: AdditionType;
  data: Record<string, unknown>;
  user_id: string; // who added it: only their session may send it
  label: string;
  queued_at: string;
  state: "waiting" | "refused" | "sent";
  /** Set just before the first attempt to send it: it may be on the server since. */
  tried?: boolean;
  problem: Problem | null;
}

interface Schema extends DBSchema {
  meta: { key: keyof Meta; value: Meta[keyof Meta] };
  records: { key: [number, string, string]; value: Stored };
  queue: { key: number; value: Queued; indexes: { id: string } };
}

export type Db = IDBPDatabase<Schema>;

/** The database, or null where there is none: the app then works online only. */
export async function open(name = "bowershelf"): Promise<Db | null> {
  if (typeof indexedDB === "undefined") return null;
  try {
    const db: Db = await openDB<Schema>(name, 1, {
      upgrade(fresh) {
        fresh.createObjectStore("meta");
        fresh.createObjectStore("records", { keyPath: ["generation", "type", "id"] });
        const queue = fresh.createObjectStore("queue", { keyPath: "order", autoIncrement: true });
        queue.createIndex("id", "id", { unique: true });
      },
      // A newer version of the app wants to change the database: get out of its way.
      blocking() {
        db.close();
      },
    });
    return db;
  } catch {
    return null;
  }
}

export async function meta<Name extends keyof Meta>(
  db: Db,
  name: Name,
): Promise<Meta[Name] | undefined> {
  return (await db.get("meta", name)) as Meta[Name] | undefined;
}

export async function setMeta<Name extends keyof Meta>(
  db: Db,
  name: Name,
  value: Meta[Name],
): Promise<void> {
  await db.put("meta", value, name);
}

/** Every record of one copy. Arrays sort after strings, so `[n, []]` ends it. */
export const generationRange = (generation: number): IDBKeyRange =>
  IDBKeyRange.bound([generation], [generation, []]);

/** The records of the complete copy, or undefined when there is none yet. */
export async function currentRecords(db: Db): Promise<Stored[] | undefined> {
  const tx = db.transaction(["meta", "records"]);
  const current = (await tx.objectStore("meta").get("current")) as Current | undefined;
  if (!current) return undefined;
  return tx.objectStore("records").getAll(generationRange(current.generation));
}

/** Delete the copy and who it belonged to. The queue stays. */
export async function forgetCopy(db: Db): Promise<void> {
  const tx = db.transaction(["meta", "records"], "readwrite");
  await tx.objectStore("meta").clear();
  await tx.objectStore("records").clear();
  await tx.done;
}
