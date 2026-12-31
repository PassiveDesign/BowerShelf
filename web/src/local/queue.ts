// Things added on this phone, kept until the server confirms each one (hard problems 4 and 9).
import { ApiError } from "../api/client";
import type { Addition, AdditionResult } from "../api/types";
import type { Db, Problem, Queued } from "./db";

export type NewEntry = Pick<Queued, "id" | "type" | "data" | "user_id" | "label" | "tried">;

export type Post = (entries: Addition[]) => Promise<{ results: AdditionResult[] }>;

export const MAX_ENTRIES = 50;
export const MAX_CHARACTERS = 500_000;

/** The server refuses a lone surrogate, so none is ever queued. */
function clean(value: unknown): unknown {
  if (typeof value === "string") return value.replace(/[\ud800-\udfff]/gu, "\ufffd");
  if (Array.isArray(value)) return value.map(clean);
  if (typeof value === "object" && value !== null) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, clean(item)]));
  }
  return value;
}

/** The time as the server writes it. */
export const stamp = (moment: Date = new Date()): string =>
  moment.toISOString().replace(/\.\d{3}Z$/, "Z");

/** Returns once the entry is on the disk. The same ID replaces what was there. */
export async function enqueue(db: Db, entry: NewEntry): Promise<void> {
  const tx = db.transaction("queue", "readwrite", { durability: "strict" });
  const before = await tx.store.index("id").get(entry.id);
  const queued: Queued = {
    ...entry,
    data: clean(entry.data) as Queued["data"],
    label: clean(entry.label) as string,
    queued_at: before?.queued_at ?? stamp(),
    state: "waiting",
    problem: null,
    ...(before ? { order: before.order } : {}),
    ...(entry.tried || before?.tried ? { tried: true } : {}),
  };
  await tx.store.put(queued);
  await tx.done;
}

/** Everything queued, in the order it was added. */
export function queued(db: Db): Promise<Queued[]> {
  return db.getAll("queue");
}

async function change(db: Db, id: string, changes: Partial<Queued>): Promise<void> {
  const tx = db.transaction("queue", "readwrite");
  const entry = await tx.store.index("id").get(id);
  if (entry) await tx.store.put({ ...entry, ...changes });
  await tx.done;
}

export function retry(db: Db, id: string): Promise<void> {
  return change(db, id, { state: "waiting", problem: null });
}

/** Only for a person pressing Discard: nothing else drops an unsent entry. */
export async function discard(db: Db, id: string): Promise<void> {
  const tx = db.transaction("queue", "readwrite");
  const key = await tx.store.index("id").getKey(id);
  if (key !== undefined) await tx.store.delete(key);
  await tx.done;
}

/**
 * Take back what was added by mistake. Only what was never sent can simply go: of what was
 * tried, the server may have it already, and it would come back with the next download.
 * Call with no sync going on.
 */
export async function withdraw(db: Db, id: string): Promise<"gone" | "maybe-sent"> {
  const tx = db.transaction("queue", "readwrite");
  const entry = await tx.store.index("id").get(id);
  const sent = !entry || entry.tried || entry.state === "sent";
  if (!sent) await tx.store.delete(entry.order!);
  await tx.done;
  return sent ? "maybe-sent" : "gone";
}

/**
 * After the server says to start again, it may be a restored one, without what was sent
 * since its backup. Sending again is safe: the server knows each by its ID.
 */
export async function resend(db: Db): Promise<boolean> {
  const tx = db.transaction("queue", "readwrite");
  const sent = (await tx.store.getAll()).filter((entry) => entry.state === "sent");
  for (const entry of sent) await tx.store.put({ ...entry, state: "waiting" });
  await tx.done;
  return sent.length > 0;
}

/** Call only after a download that started once these were confirmed has finished. */
export async function forgetSent(db: Db, ids: readonly string[]): Promise<void> {
  const tx = db.transaction("queue", "readwrite");
  for (const id of ids) {
    const entry = await tx.store.index("id").get(id);
    if (entry?.state === "sent") await tx.store.delete(entry.order!);
  }
  await tx.done;
}

const wire = ({ type, id, data }: Queued): Addition => ({ type, id, data });

/** The next request: up to the limits, leaving out what waits for its title. */
function batch(pending: Queued[], blocked: ReadonlySet<string>): Queued[] {
  const chosen: Queued[] = [];
  let size = 0;
  for (const entry of pending) {
    if (blocked.has(String(entry.data.title_id))) continue;
    size += JSON.stringify(wire(entry)).length;
    if (chosen.length && (chosen.length >= MAX_ENTRIES || size > MAX_CHARACTERS)) break;
    chosen.push(entry);
  }
  return chosen;
}

const tooMuch = (error: unknown): error is ApiError =>
  error instanceof ApiError && (error.status === 413 || error.status === 422);

/**
 * Send one person's waiting entries, in order. An entry changes state only when the
 * server says so; a request that fails as a whole changes nothing and is thrown.
 */
export async function send(db: Db, userId: string, post: Post): Promise<void> {
  const all = await queued(db);
  let pending = all.filter((entry) => entry.user_id === userId && entry.state === "waiting");
  const blocked = new Set(
    all.filter((entry) => entry.type === "title" && entry.state === "refused").map((e) => e.id),
  );

  async function settle(entry: Queued, result: AdditionResult | undefined): Promise<void> {
    if (result?.status === "added" || result?.status === "already") {
      await change(db, entry.id, { state: "sent", problem: null });
      return;
    }
    if (result?.status === "refused") {
      const problem: Problem = {
        code: result.code ?? "refused",
        message: result.message ?? "The server would not take it",
        errors: result.errors,
      };
      await change(db, entry.id, { state: "refused", problem });
    }
    // Refused or failed, its copies and wishes wait for it.
    if (entry.type === "title") blocked.add(entry.id);
  }

  async function deliver(entries: Queued[]): Promise<void> {
    // Written before the request leaves: a reply that is lost must not hide that it did.
    for (const entry of entries) await change(db, entry.id, { tried: true });
    const { results } = await post(entries.map(wire));
    for (const entry of entries) {
      await settle(
        entry,
        results.find((result) => result.id === entry.id),
      );
    }
  }

  for (;;) {
    const entries = batch(pending, blocked);
    if (!entries.length) return;
    pending = pending.filter((entry) => !entries.includes(entry));
    try {
      await deliver(entries);
    } catch (error) {
      if (!tooMuch(error)) throw error;
      // One of them spoils the request: find it by sending each alone.
      for (const entry of entries) {
        if (blocked.has(String(entry.data.title_id))) continue;
        try {
          await deliver([entry]);
        } catch (alone) {
          if (!tooMuch(alone)) throw alone;
          await settle(entry, {
            id: entry.id,
            status: "refused",
            code: alone.code,
            message: alone.message,
            errors: alone.errors,
            notes: [],
            possible_duplicates: [],
          });
        }
      }
    }
  }
}
