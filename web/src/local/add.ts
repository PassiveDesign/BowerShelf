// Adding: sent at once when the server is in reach, and queued on the phone when not.
import { api, ApiError, type FieldError } from "../api/client";
import type { AdditionResult } from "../api/types";
import type { CategoryModule, Details } from "../categories/contract";
import { BarcodeError, normalise } from "../scan/barcode";
import { askToKeep, database, heldAccount, holding } from "./copy";
import { link } from "./link";
import { enqueue, queued, type NewEntry } from "./queue";
import { countQueue, run } from "./sync";

/** How long one addition waits for the server before it is queued instead. */
const PATIENCE = 6000;

export const SAVED_HERE = "Saved on this phone. It uploads when BowerShelf is in reach";

/**
 * "added" when the server has it, "waiting" when it is on this phone only. Either way the
 * same entry with the same IDs is what is sent, however often it has to be tried.
 */
export async function add(entry: NewEntry): Promise<"added" | "waiting"> {
  const db = await database();
  const all = db ? await queued(db) : [];
  const titleId = String(entry.data.title_id ?? "");
  // Behind a queued title, or replacing a queued entry: it goes through the queue.
  const inQueue = all.some(
    (held) => held.id === entry.id || (held.id === titleId && held.state !== "sent"),
  );

  let tried = false;
  if (!db || (link.get().state === "online" && !inQueue)) {
    try {
      tried = true;
      const { type, id, data } = entry;
      const { results } = await api.post<{ results: AdditionResult[] }>(
        "/sync/additions",
        { user_id: entry.user_id, entries: [{ type, id, data }] },
        { wait: PATIENCE },
      );
      const result = results[0]!;
      if (result.status === "added" || result.status === "already") return "added";
      const message = result.message ?? "That could not be added";
      if (result.status === "failed") throw new ApiError(500, "failed", message);
      throw new ApiError(422, result.code ?? "refused", message, result.errors);
    } catch (error) {
      if (!(error instanceof ApiError) || !db) throw error;
      await heldAccount();
      const ended = error.status === 401 && holding();
      if (error.status !== 0 && !ended) throw error;
      // A lost connection is already known to the client.
      if (ended) link.set("expired");
    }
  }

  await enqueue(db, tried ? { ...entry, tried } : entry);
  askToKeep();
  if (link.get().state === "online") {
    await run();
  } else {
    await countQueue();
  }
  link.bump();
  const left = (await queued(db)).find((held) => held.id === entry.id);
  // Refused again: it stays under "Waiting to upload", and the form says why.
  if (left?.state === "refused" && left.problem) {
    const { code, message, errors } = left.problem;
    throw new ApiError(422, code, message, errors);
  }
  return !left || left.state === "sent" ? "added" : "waiting";
}

const empty = (value: unknown) =>
  value === undefined ||
  value === null ||
  value === "" ||
  (Array.isArray(value) && value.length === 0);

export interface Filled {
  name: string;
  year: number | string | null;
  barcodes: string[];
  details: Details;
}

/**
 * What can be checked without the server, so that a mistake is put right now and not
 * after reconnecting. The server checks everything again.
 */
export function offlineErrors(
  module: CategoryModule,
  title: Filled,
  copy: { details: Details } | null,
  wish: { link: string | null } | null,
): FieldError[] {
  const errors: FieldError[] = [];
  const wrong = (field: string, message: string) => errors.push({ field, message });
  if (!title.name) wrong("name", "This is needed");
  if (title.year !== null && !(typeof title.year === "number" && title.year <= 9999)) {
    wrong("year", "A year is a number up to 9999");
  }
  for (const code of title.barcodes) {
    try {
      normalise(code);
    } catch (error) {
      if (!(error instanceof BarcodeError)) throw error;
      wrong("barcodes", error.message);
    }
  }
  const required = [
    ...module.titleFields.map((spec) => [spec, title.details] as const),
    ...(copy ? module.copyFields.map((spec) => [spec, copy.details] as const) : []),
  ];
  for (const [spec, details] of required) {
    if (spec.required && empty(details[spec.key])) wrong(spec.key, "This is needed");
  }
  if (wish?.link) {
    let usable = false;
    try {
      const url = new URL(wish.link);
      usable = ["http:", "https:"].includes(url.protocol) && !!url.hostname;
    } catch {
      usable = false;
    }
    if (!usable) wrong("link", "A link starts with http:// or https://");
  }
  return errors;
}
