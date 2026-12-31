// A phone that last ran an earlier version opens this one with everything it held. Each file
// holds the stores exactly as that version wrote them.
import "fake-indexeddb/auto";

import { openDB } from "idb";
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { closeCopy, current, database, heldAccount, local } from "../src/local/copy";
import { link } from "../src/local/link";
import { queued } from "../src/local/queue";
import { run, syncStatus } from "../src/local/sync";
import { Import } from "../src/screens/Import";
import old from "./offline-0.4.1.json";
import last from "./offline-1.0.0.json";
import latest from "./offline-1.1.0.json";
import released from "./offline-1.2.0.json";
import previous from "./offline-1.3.0.json";
import beforePlays from "./offline-1.4.0.json";

vi.mock("../src/local/reader", () => ({ keepReader: vi.fn(async () => true) }));

const session = vi.hoisted(() => ({ now: {} }));
vi.mock("../src/session", () => ({ useSession: () => session.now }));

interface Written {
  meta: Record<string, unknown>;
  records: object[];
  queue: object[];
}

async function asWritten(file: Written = old): Promise<void> {
  const db = await openDB("bowershelf", 1, {
    upgrade(fresh) {
      fresh.createObjectStore("meta");
      fresh.createObjectStore("records", { keyPath: ["generation", "type", "id"] });
      const queue = fresh.createObjectStore("queue", { keyPath: "order", autoIncrement: true });
      queue.createIndex("id", "id", { unique: true });
    },
  });
  for (const [key, value] of Object.entries(file.meta)) await db.put("meta", value, key);
  for (const record of file.records) await db.put("records", record);
  for (const entry of file.queue) await db.put("queue", entry);
  db.close();
}

afterEach(async () => {
  vi.unstubAllGlobals();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
  link.reset();
  syncStatus.reset();
});

const VERSIONS = [
  {
    version: "v0.4.1",
    file: old,
    titles: ["Blue Hour", "Card One", "Waiting Record"],
    copies: ["c1", "qc1"],
    queued: "q1",
    categories: ["magic", "vinyl"],
    vinyl: 2,
    title: "t1",
  },
  {
    version: "v1.0.0",
    file: last,
    titles: [
      "Blue Hour",
      "Card One",
      "Invented Towers",
      "Quest One",
      "Silver Afternoon",
      "Volume One",
      "Waiting Game",
    ],
    copies: [
      "c-board_game",
      "c-book",
      "c-cd",
      "c-magic",
      "c-video_game",
      "c-vinyl",
      "qc1",
    ],
    queued: "q1",
    categories: ["vinyl", "cd", "book", "video_game", "board_game", "magic"],
    vinyl: 1,
    title: "t-vinyl",
  },
];

// The same collection as v1.1.0 writes it, with a stored cover for the record.
const PICTURED = { ...VERSIONS[1]!, version: "v1.1.0", file: latest };
// As v1.2.0 writes it, with an addition it was refused beside the one still waiting.
const BEFORE_TYPES = {
  ...VERSIONS[1]!,
  version: "v1.2.0",
  file: released,
  copies: ["c-board_game", "c-book", "c-cd", "c-magic", "c-video_game", "c-vinyl", "qc1", "qc2"],
  titles: [...VERSIONS[1]!.titles.filter((name) => name !== "Waiting Game"), "Refused Disc", "Waiting Game"].sort(),
  refused: "q2",
};

// As v1.3.0 writes it: a stored cover, and nothing yet that says how to pick.
const BEFORE_PICKING = { ...BEFORE_TYPES, version: "v1.3.0", file: previous };

describe.each([...VERSIONS, PICTURED, BEFORE_TYPES, BEFORE_PICKING])("a copy from $version", (was) => {
  it("keeps every record and what is waiting", async () => {
    await asWritten(was.file);
    const db = (await database())!;
    expect(db.version).toBe(1);
    const held = (await current())!;
    expect([...held.titles.values()].map((title) => title.name).sort()).toEqual(was.titles);
    expect([...held.copies.keys()].sort()).toEqual(was.copies);
    expect([...held.entries.keys()]).toEqual(["w1"]);
    expect(held.scans.map((scan) => scan.id)).toEqual(["s1"]);
    expect(held.users.map((user) => user.id)).toEqual(["u1"]);
    expect((await queued(db)).map((entry) => [entry.id, entry.state])).toEqual([
      [was.queued, "waiting"],
      ...("refused" in was ? [[was.refused, "refused"]] : []),
    ]);
  });

  it("answers its screens with its own category list", async () => {
    await asWritten(was.file);
    const account = (await heldAccount())!;
    expect(account.categories.map((category) => category.key)).toEqual(was.categories);
    expect(await local.read("/home")).toBeTruthy();
    expect(await local.read("/titles?category=vinyl")).toMatchObject({ total: was.vinyl });
    expect(await local.read(`/titles/${was.title}`)).toMatchObject({ name: "Blue Hour" });
  });

  // Accounts kept by v1.1.0 already name the collections that can be asked for.
  const named = [PICTURED, BEFORE_TYPES, BEFORE_PICKING].includes(was as typeof PICTURED);
  it.skipIf(named)("draws the Import page with no collections offered", async () => {
    await asWritten(was.file);
    const account = (await heldAccount())!;
    expect(account.categories.some((category) => category.accounts)).toBe(false);
    session.now = { ...account, users: [], locations: [] };
    const page = createElement(Import, { type: "magic" });
    expect(renderToString(page)).toContain("Moxfield");
  });
});

describe("a copy from v1.2.0", () => {
  it("answers the pages of a type and the search by type", async () => {
    await asWritten(released);
    expect(await local.read("/recent?category=vinyl")).toMatchObject({
      items: [{ name: "Blue Hour" }],
    });
    expect(await local.read("/search?q=blue")).toMatchObject({
      groups: [{ category: "vinyl", total: 1 }],
    });
  });

  it("uploads the queue of v1.2.0", async () => {
    await asWritten(released);
    const sent: string[] = [];
    const user = released.meta.account.user;
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0]!;
      if (path === "/session") return json({ user, csrf_token: "c" });
      if (path === "/sync/additions") {
        const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
        sent.push(...entries.map((entry) => entry.id));
        return json({ results: entries.map(({ id }) => ({ id, status: "added", errors: [] })) });
      }
      if (path === "/sync") {
        return json({ changes: [], next: "a:16", has_more: false, remaining: 0 });
      }
      if (path === "/categories") return json(released.meta.account.categories);
      return json(path === "/settings" ? released.meta.account.settings : {});
    });
    await run();
    expect(sent).toEqual(["q1"]);
    expect((await queued((await database())!)).map((entry) => entry.id)).toEqual(["q2"]);
  });
});

describe("a copy from v1.3.0", () => {
  it("asks to connect once before it can pick", async () => {
    await asWritten(previous);
    for (const path of [
      "/pick/titles?category=vinyl",
      "/pick/offers?category=vinyl",
      "/titles?category=board_game&filter=players:2",
      "/titles?category=board_game&filter=time:60",
    ]) {
      await expect(local.read(path), path).rejects.toMatchObject({
        status: 0,
        message: "Connect once so that this phone can finish updating",
      });
    }
    expect(await local.read("/titles?category=vinyl&filter=genre:Jazz")).toBeTruthy();
  });

  it("uploads the queue of v1.3.0", async () => {
    await asWritten(previous);
    const sent: string[] = [];
    const user = previous.meta.account.user;
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0]!;
      if (path === "/session") return json({ user, csrf_token: "c" });
      if (path === "/sync/additions") {
        const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
        sent.push(...entries.map((entry) => entry.id));
        return json({ results: entries.map(({ id }) => ({ id, status: "added", errors: [] })) });
      }
      if (path === "/sync") {
        return json({ changes: [], next: "a:16", has_more: false, remaining: 0 });
      }
      if (path === "/categories") return json(previous.meta.account.categories);
      return json(path === "/settings" ? previous.meta.account.settings : {});
    });
    await run();
    expect(sent).toEqual(["q1"]);
    expect((await queued((await database())!)).map((entry) => entry.id)).toEqual(["q2"]);
  });
});

describe("a copy from v1.1.0", () => {
  it("shows its stored cover, which is not called an album cover", async () => {
    await asWritten(latest);
    expect(await local.read("/titles/t-vinyl")).toMatchObject({
      cover: { type: "cover", id: "k-vinyl", source: "coverartarchive", album: false },
    });
  });
});

describe("a copy from v0.4.1, synced", () => {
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

describe("a copy from v1.4.0", () => {
  const user = beforePlays.meta.account.user;

  it("keeps every record and what is waiting", async () => {
    await asWritten(beforePlays);
    const db = (await database())!;
    expect(db.version).toBe(1);
    const held = (await current())!;
    expect([...held.titles.values()].map((title) => title.name).sort()).toEqual(
      [...VERSIONS[1]!.titles.filter((name) => name !== "Waiting Game"), "Refused Disc", "Waiting Game"].sort(),
    );
    expect([...held.copies.keys()].sort()).toEqual(BEFORE_TYPES.copies);
    expect([...held.entries.keys()]).toEqual(["w1"]);
    expect(held.scans.map((scan) => scan.id)).toEqual(["s1"]);
    expect((await queued(db)).map((entry) => [entry.id, entry.state])).toEqual([
      ["q1", "waiting"],
      ["q2", "refused"],
    ]);
    expect(await db.get("meta", "picks:u1:vinyl")).toEqual({
      shown: { "t-vinyl": 1 },
      last: "t-vinyl",
    });
  });

  it("uploads the queue of v1.4.0", async () => {
    await asWritten(beforePlays);
    const sent: string[] = [];
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0]!;
      if (path === "/session") return json({ user, csrf_token: "c" });
      if (path === "/sync/additions") {
        const { entries } = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
        sent.push(...entries.map((entry) => entry.id));
        return json({ results: entries.map(({ id }) => ({ id, status: "added", errors: [] })) });
      }
      if (path === "/sync") return json({ changes: [], next: "a:21", has_more: false, remaining: 0 });
      if (path === "/categories") return json(beforePlays.meta.account.categories);
      return json(path === "/settings" ? beforePlays.meta.account.settings : {});
    });
    await run();
    expect(sent).toEqual(["q1"]);
    expect((await queued((await database())!)).map((entry) => entry.id)).toEqual(["q2"]);
  });

  it("shows the plays that v1.4.0 had stored", async () => {
    await asWritten(beforePlays);
    expect(await local.read("/titles/t-vinyl")).toMatchObject({
      plays: [{ id: "p1", played_on: "2025-11-02" }],
      ratings: [{ user_id: "u1", half_stars: 9 }],
    });
    expect(await local.read("/titles/t-video_game")).toMatchObject({
      plays: [{ id: "p2" }],
      statuses: [{ user_id: "u1", status: "active" }],
    });
  });
});
