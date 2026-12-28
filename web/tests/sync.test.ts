// One sync: upload, then say the server is in reach, then download, then forget.
import "fake-indexeddb/auto";

import { afterEach, describe, expect, it, vi } from "vitest";

import { closeCopy, database, holding } from "../src/local/copy";
import { link } from "../src/local/link";
import { enqueue, queued } from "../src/local/queue";
import { keepReader } from "../src/local/reader";
import { run, syncStatus } from "../src/local/sync";

vi.mock("../src/local/reader", () => ({ keepReader: vi.fn(async () => true) }));

const user = { id: "u1", username: "first", display_name: "First", is_admin: true, version: 1 };

afterEach(async () => {
  vi.unstubAllGlobals();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
  link.reset();
  syncStatus.reset();
});

const add = async (id: string) =>
  enqueue((await database())!, { id, type: "title", data: {}, user_id: user.id, label: id });

const states = async () =>
  (await queued((await database())!)).map((entry) => `${entry.id}:${entry.state}`);

/** A server that records what it is asked, and in which state the app was then. */
function server(options: { refuse?: boolean; during?: () => Promise<void> } = {}) {
  const asked: string[] = [];
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = url.replace("/api/v1", "").split("?")[0]!;
    asked.push(`${path} ${link.get().state}`);
    if (path === "/api/health") return json({ status: "ok" });
    if (path === "/session") return json({ user, csrf_token: "c" });
    if (path === "/sync/additions") {
      if (options.refuse) {
        return json({ detail: { code: "not_signed_in", message: "Sign in first" } }, 401);
      }
      const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
      await options.during?.();
      return json({ results: entries.map(({ id }) => ({ id, status: "added" })) });
    }
    if (path === "/sync") {
      // Confirmed entries are still queued while the download runs.
      asked.push((await states()).join(","));
      const change = { seq: 1, type: "user", id: user.id, op: "upsert", version: 1, data: user };
      return json({ changes: [change], next: "a:1", has_more: false, remaining: 0 });
    }
    return json(path === "/categories" ? [] : { currency: "AUD" });
  });
  return asked;
}

describe("sync", () => {
  it("uploads, goes online, downloads and only then forgets", async () => {
    link.set("offline");
    await add("a");
    const asked = server();
    await run();
    expect(asked).toEqual([
      "/api/health offline",
      "/session offline",
      "/sync/additions offline",
      "/sync online",
      "a:sent",
      "/categories online",
      "/settings online",
    ]);
    expect(await states()).toEqual([]);
    expect(syncStatus.get()).toMatchObject({ upToDate: true, waiting: 0, error: "" });
    expect(holding()).toBe(true);
  });

  it("keeps the queue when the session ends half way", async () => {
    server();
    await run(); // a copy is held from here
    await add("a");
    const asked = server({ refuse: true });
    await run();
    expect(asked.some((line) => line.startsWith("/sync "))).toBe(false);
    expect(await states()).toEqual(["a:waiting"]);
    expect(link.get().state).toBe("expired");
    expect(syncStatus.get().upToDate).toBe(false);
  });

  it("is not up to date until the reader is stored", async () => {
    vi.mocked(keepReader).mockResolvedValueOnce(false);
    server();
    await run();
    expect(syncStatus.get()).toMatchObject({ upToDate: false, readerMissing: true, error: "" });
    await run();
    expect(syncStatus.get()).toMatchObject({ upToDate: true, readerMissing: false });
  });

  it("runs once more for a write during a run", async () => {
    await add("a");
    let second: Promise<void> | undefined;
    const asked = server({
      during: async () => {
        if (second) return;
        await add("b");
        second = run();
      },
    });
    await run();
    await second;
    expect(asked.filter((line) => line.startsWith("/sync/additions"))).toHaveLength(2);
    expect(await states()).toEqual([]);
  });

  it("reaches a restored server exactly once", async () => {
    server();
    await run(); // a copy is held from here
    await add("a");
    // The server has it, and then is put back to before: its cursor is refused once.
    const held = new Set<string>();
    let restored = false;
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    const posted: string[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0]!;
      if (path === "/api/health") return json({ status: "ok" });
      if (path === "/session") return json({ user, csrf_token: "c" });
      if (path === "/sync/additions") {
        const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
        const results = entries.map(({ id }) => {
          const status = held.has(id) ? "already" : "added";
          held.add(id);
          posted.push(`${id} ${status}`);
          return { id, status };
        });
        return json({ results });
      }
      if (path === "/sync") {
        if (!restored) {
          restored = true;
          held.clear(); // the backup was from before the addition
          return json({ detail: { code: "resync_required", message: "Start again" } }, 410);
        }
        const change = { seq: 1, type: "user", id: user.id, op: "upsert", version: 1, data: user };
        return json({ changes: [change], next: "b:1", has_more: false, remaining: 0 });
      }
      return json(path === "/categories" ? [] : { currency: "AUD" });
    });
    await run();
    expect(posted).toEqual(["a added", "a added"]);
    expect([...held]).toEqual(["a"]);
    expect(await states()).toEqual([]);
  });
});
