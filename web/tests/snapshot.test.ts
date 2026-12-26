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
