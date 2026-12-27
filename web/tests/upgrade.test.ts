// A phone that last ran v0.4.1 opens this version with everything it held. The file holds the
// stores exactly as v0.4.1 wrote them.
import "fake-indexeddb/auto";

import { openDB } from "idb";
import { afterEach, describe, expect, it, vi } from "vitest";

import { closeCopy, current, database, heldAccount, local } from "../src/local/copy";
import { link } from "../src/local/link";
import { queued } from "../src/local/queue";
import { run, syncStatus } from "../src/local/sync";
import old from "./offline-0.4.1.json";

vi.mock("../src/local/reader", () => ({ keepReader: vi.fn(async () => true) }));

async function asWritten(): Promise<void> {
  const db = await openDB("bowershelf", 1, {
    upgrade(fresh) {
      fresh.createObjectStore("meta");
      fresh.createObjectStore("records", { keyPath: ["generation", "type", "id"] });
      const queue = fresh.createObjectStore("queue", { keyPath: "order", autoIncrement: true });
      queue.createIndex("id", "id", { unique: true });
    },
  });
  for (const [key, value] of Object.entries(old.meta)) await db.put("meta", value, key);
  for (const record of old.records) await db.put("records", record);
  for (const entry of old.queue) await db.put("queue", entry);
  db.close();
}

afterEach(async () => {
  vi.unstubAllGlobals();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
  link.reset();
  syncStatus.reset();
});

describe("a copy from v0.4.1", () => {
  it("keeps every record and what is waiting", async () => {
    await asWritten();
    const db = (await database())!;
    expect(db.version).toBe(1);
    const held = (await current())!;
    expect([...held.titles.values()].map((title) => title.name).sort()).toEqual([
      "Blue Hour",
      "Card One",
      "Waiting Record",
    ]);
    expect([...held.copies.keys()].sort()).toEqual(["c1", "qc1"]);
    expect([...held.entries.keys()]).toEqual(["w1"]);
    expect(held.scans.map((scan) => scan.id)).toEqual(["s1"]);
    expect(held.users.map((user) => user.id)).toEqual(["u1"]);
    expect((await queued(db)).map((entry) => [entry.id, entry.state])).toEqual([["q1", "waiting"]]);
  });

  it("answers its screens with a category list that lacks the new ones", async () => {
    await asWritten();
    expect((await heldAccount())!.categories.map((category) => category.key)).toEqual([
      "magic",
      "vinyl",
    ]);
    expect(await local.read("/home")).toBeTruthy();
    expect(await local.read("/titles?category=vinyl")).toMatchObject({ total: 2 });
    expect(await local.read("/titles/t1")).toMatchObject({ name: "Blue Hour" });
  });

  it("shows the new label after a sync", async () => {
    await asWritten();
    const user = old.meta.account.user;
    const categories = old.meta.account.categories.map((category) =>
      category.key === "magic" ? { ...category, label: "MTG" } : category,
    );
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0]!;
      if (path === "/session") return json({ user, csrf_token: "c" });
      if (path === "/sync/additions") {
        const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
        return json({ results: entries.map(({ id }) => ({ id, status: "added", errors: [] })) });
      }
      if (path === "/sync") {
        return json({ changes: [], next: "a:6", has_more: false, remaining: 0 });
      }
      if (path === "/categories") return json(categories);
      return json(path === "/settings" ? old.meta.account.settings : {});
    });
    await run();
    const labels = (await heldAccount())!.categories.map((category) => category.label);
    expect(labels).toContain("MTG");
    expect(labels).not.toContain("Magic cards");
  });
});
