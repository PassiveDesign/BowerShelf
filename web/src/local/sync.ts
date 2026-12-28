// Upload what was added here, then download what changed. Runs while the app is open:
// nothing is promised in the background.
import { useSyncExternalStore } from "react";

import { api, ApiError, messageOf, onWrite, setCsrf } from "../api/client";
import type { AdditionResult, CategoryInfo, Settings, User } from "../api/types";
import { askToKeep, current, database, heldAccount, holding, saveAccount } from "./copy";
import { meta } from "./db";
import { download } from "./feed";
import { link } from "./link";
import { keepPictures } from "./pictures";
import { forgetSent, queued, resend, send } from "./queue";
import { cameBack, reachable, watch } from "./reach";
import { keepReader } from "./reader";

export interface Status {
  busy: boolean;
  upToDate: boolean;
  error: string;
  progress: { done: number; total: number } | null; // of the first download
  syncedAt: string;
  waiting: number; // queued and not yet confirmed
  refused: number;
  picturesFull: boolean;
  readerMissing: boolean; // needed for scanning offline, and not stored yet
}

const IDLE: Status = {
  busy: false,
  upToDate: false,
  error: "",
  progress: null,
  syncedAt: "",
  waiting: 0,
  refused: 0,
  picturesFull: false,
  readerMissing: false,
};
let status = IDLE;
const listeners = new Set<() => void>();

function report(changes: Partial<Status>): void {
  status = { ...status, ...changes };
  for (const listener of listeners) listener();
}

export const syncStatus = {
  get: (): Status => status,
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  reset: () => report(IDLE),
};

export function useSync(): Status {
  return useSyncExternalStore(syncStatus.subscribe, syncStatus.get, () => IDLE);
}

/** Read the queue again, for the counts shown. */
export async function countQueue(): Promise<void> {
  const db = await database();
  if (!db) return;
  const entries = await queued(db);
  report({
    waiting: entries.filter((entry) => entry.state === "waiting").length,
    refused: entries.filter((entry) => entry.state === "refused").length,
    syncedAt: (await meta(db, "current"))?.synced_at ?? "",
  });
}

async function once(): Promise<void> {
  const db = await database();
  if (!db) return;
  await countQueue();
  if (link.get().state !== "online" && !(await reachable())) return;
  const session = await api.fetch<{ user: User; csrf_token: string }>("/session", undefined, 5000);
  setCsrf(session.csrf_token);
  const user = session.user;

  const before = (await queued(db)).filter((entry) => entry.state === "waiting").length;
  await send(db, user.id, (entries) =>
    api.post<{ results: AdditionResult[] }>(
      "/sync/additions",
      { user_id: user.id, entries },
      { quiet: true, wait: 30_000 },
    ),
  );
  // Only now: a page showing a queued title must not ask the server too early.
  const away = link.get().state === "offline";
  link.set("online");
  if (away) cameBack();
  await countQueue();
  if (status.waiting < before) link.bump();

  const sent = (await queued(db)).filter((entry) => entry.state === "sent").map((e) => e.id);
  const first = !(await meta(db, "current"));
  const complete = await download(
    db,
    (since) => api.fetch(`/sync?since=${encodeURIComponent(since)}&limit=500`, undefined, 30_000),
    user.id,
    (done, remaining) => report({ progress: { done, total: done + remaining } }),
    async () => {
      // What was sent may be missing from the server now: it goes again in another run.
      if (await resend(db)) again = true;
    },
  );
  report({ progress: null });
  if (!complete) return;
  if (first) askToKeep();
  const [categories, settings] = await Promise.all([
    api.fetch<CategoryInfo[]>("/categories"),
    api.fetch<Settings>("/settings"),
  ]);
  await saveAccount({ user, categories, settings });
  await forgetSent(db, sent);
  await countQueue();
  const reader = await keepReader();
  const held = await current();
  const pictures = held ? await keepPictures(held) : true;
  const upToDate = reader && link.get().state === "online";
  report({ upToDate, readerMissing: !reader, picturesFull: !pictures });
}

async function guarded(): Promise<void> {
  report({ busy: true, upToDate: false, readerMissing: false, error: "" });
  try {
    await once();
  } catch (error) {
    report({ progress: null });
    if (error instanceof ApiError && error.status === 401) {
      await heldAccount();
      if (holding()) link.set("expired");
    } else if (error instanceof ApiError && error.status === 0) {
      // A lost connection is already known. This is a server that was only too slow.
      if (link.get().state === "online") report({ error: error.message });
    } else {
      report({ error: error instanceof Error ? error.message : messageOf(error) });
    }
  }
  await countQueue();
  report({ busy: false });
}

/** Run `work` with no sync going on, here or in another tab. */
export async function exclusive<T>(work: () => Promise<T>): Promise<T> {
  await running;
  const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
  if (!locks) return work();
  return (await locks.request("bowershelf-sync", work)) as T;
}

let running: Promise<void> | null = null;
let again = false;

/** One at a time. A call during a run brings one more run after it. */
export function run(): Promise<void> {
  if (running) {
    again = true;
    return running;
  }
  running = (async () => {
    do {
      again = false;
      const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
      if (locks) await locks.request("bowershelf-sync", guarded);
      else await guarded();
    } while (again);
    running = null;
  })();
  return running;
}

const AFTER_WRITE = 500;
const FOR_COVERS = 20_000; // covers are fetched by the server a little later
const WHILE_WAITING = 30_000;

/** Sync now and whenever there may be something to do. Returns how to stop. */
export function startSync(): () => void {
  let soon: number | undefined;
  let later: number | undefined;
  const stopWatching = watch({ back: () => void run() });
  // Something still to upload, or a sync that failed. Not while the server is away.
  const every = window.setInterval(() => {
    const due = status.waiting > 0 || status.error !== "";
    if (due && link.get().state === "online" && document.visibilityState === "visible") {
      void run();
    }
  }, WHILE_WAITING);
  const stopWrites = onWrite(() => {
    window.clearTimeout(soon);
    window.clearTimeout(later);
    soon = window.setTimeout(() => void run(), AFTER_WRITE);
    later = window.setTimeout(() => void run(), AFTER_WRITE + FOR_COVERS);
  });
  void run();
  return () => {
    stopWrites();
    stopWatching();
    window.clearInterval(every);
    window.clearTimeout(soon);
    window.clearTimeout(later);
  };
}
