// Queued additions show at once, over the copy.
import { describe, expect, it } from "vitest";

import type { Queued, Stored } from "../src/local/db";
import { snapshot } from "../src/local/snapshot";

const stored = (type: string, id: string, data: object | null, first = 1): Stored => ({
  generation: 1,
  type,
  id,
  first,
  version: 1,
  data: data as Stored["data"],
});

let order = 0;
const queuedEntry = (type: Queued["type"], id: string, data: object): Queued => ({
  order: ++order,
  id,
  type,
  data: data as Queued["data"],
  user_id: "me",
  label: id,
  queued_at: "2026-02-03T04:05:06Z",
  state: "waiting",
  problem: null,
});

const TITLE = {
  category: "c",
  name: "  Held  ",
  barcodes: ["036000291452"],
  details: {},
  copies: [
    { id: "c1", owner: "shared", price_cents: 500 },
    { id: "c2", owner: "me" },
  ],
  wishlist: { id: "w1" },
};

describe("the queue over the copy", () => {
  it("adds titles with their copies and wish, marked as waiting", () => {
    const held = snapshot([], [queuedEntry("title", "t1", TITLE)], "NZD");
    const title = held.titles.get("t1")!;
    expect(title).toMatchObject({
      name: "Held",
      version: 0,
      waiting: true,
      created_at: "2026-02-03T04:05:06Z",
      barcodes: ["0036000291452"],
    });
    expect(held.byBarcode.get("0036000291452")).toEqual(new Set(["t1"]));
    const [first, second] = held.copiesOf.get("t1")!;
    expect(first).toMatchObject({ id: "c1", price_cents: 500, currency: "NZD", quantity: 1 });
    expect(second).toMatchObject({ id: "c2", price_cents: null, currency: null });
    // Row order: the queue's, after anything the server numbered.
    expect([title.first, first!.first, second!.first]).toEqual([2 ** 52, 2 ** 52 + 1, 2 ** 52 + 2]);
    expect(held.entries.get("w1")).toMatchObject({ user_id: "me", priority: 2, waiting: true });
  });

  it("gives way to the record the server has, even a deleted one", () => {
    const records = [
      stored("title", "t1", { ...TITLE, name: "From the server" }),
      stored("copy", "c1", null),
    ];
    const held = snapshot(records, [queuedEntry("title", "t1", TITLE)]);
    expect(held.titles.get("t1")!.name).toBe("From the server");
    expect(held.titles.get("t1")!.waiting).toBeUndefined();
    expect([...held.copies.keys()]).toEqual(["c2"]);
  });

  it("adds a copy and a wish to a title, and nothing to a title that is not there", () => {
    const records = [stored("title", "t1", { ...TITLE, barcodes: [] })];
    const held = snapshot(records, [
      queuedEntry("copy", "c9", { title_id: "t1", owner: "shared" }),
      queuedEntry("wishlist", "w9", { title_id: "t1", priority: 1 }),
      queuedEntry("copy", "c8", { title_id: "gone", owner: "shared" }),
    ]);
    expect([...held.copies.keys()]).toEqual(["c9"]);
    expect([...held.entries.keys()]).toEqual(["w9"]);
  });

  it("shows a saved scan, and hides one that a queued addition completes", () => {
    const scan = { code: "96385074", owner: "shared", note: null, title_id: null };
    const records = [stored("scan", "s1", { ...scan, created_at: "2026-01-01T00:00:00Z" })];
    const saved = queuedEntry("scan", "s2", scan);
    expect(snapshot(records, [saved]).scans.map((item) => item.id)).toEqual(["s1", "s2"]);
    const done = queuedEntry("title", "t1", { ...TITLE, scan_id: "s1" });
    expect(snapshot(records, [saved, done]).scans.map((item) => item.id)).toEqual(["s2"]);
  });
});

describe("plays over the copy", () => {
  const title = stored("title", "t", { category: "c", name: "Held", barcodes: [], details: {} });
  const sent = stored("play", "p1", {
    title_id: "t",
    played_on: "2026-01-05",
    user_ids: ["you"],
    created_at: "2026-01-05T00:00:00Z",
  });

  it("shows a waiting play at once, the newest first", () => {
    const waiting = queuedEntry("play", "p2", {
      title_id: "t",
      played_on: "2026-02-01",
      user_ids: ["you", "me"],
    });
    const held = snapshot([title, sent], [waiting]);
    expect(held.playsOf.get("t")!.map((play) => play.id)).toEqual(["p2", "p1"]);
    expect(held.playsOf.get("t")![0]).toMatchObject({ waiting: true, user_ids: ["me", "you"] });
  });

  it("does not show one the server has twice", () => {
    const again = queuedEntry("play", "p1", { title_id: "t", played_on: "2026-01-05" });
    expect(snapshot([title, sent], [again]).playsOf.get("t")).toHaveLength(1);
  });

  it("keeps the app a play came from, and one the feed gave without", () => {
    const named = stored("play", "p3", {
      title_id: "t",
      played_on: "2026-01-09",
      user_ids: ["you"],
      app: "Tiebreaker",
      created_at: "2026-01-09T00:00:00Z",
    });
    const plays = snapshot([title, sent, named], []).playsOf.get("t")!;
    expect(plays.map((play) => [play.id, play.app])).toEqual([
      ["p3", "Tiebreaker"],
      ["p1", undefined],
    ]);
  });

  it("shows nothing for a queued kind it does not know", () => {
    const unknown = queuedEntry("hologram" as Queued["type"], "h", { title_id: "t" });
    const held = snapshot([title], [unknown]);
    expect([held.scans.length, held.playsOf.size, held.copies.size]).toEqual([0, 0, 0]);
  });
});
