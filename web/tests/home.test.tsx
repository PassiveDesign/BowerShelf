// @vitest-environment jsdom
// Home: a tile for every type, a search grouped by type, and the way to the wishlists.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { modules } from "../src/categories";
import { Home } from "../src/screens/Home";
import { drawing } from "./drawn";

const known = modules.map((module) => ({ key: module.key, label: module.label }));
const last = known.at(-1)!;
const session = vi.hoisted(() => ({ users: [], categories: [] as { key: string; label: string }[] }));
vi.mock("../src/session", () => ({ useSession: () => session }));

const item = (id: string, category: string) => ({
  id,
  category,
  name: `Thing ${id}`,
  year: null,
  details: {},
  summary: { owners: [], quantity: 1, wanted_by: [], cover: null, lowest_price: null, ratings: [], statuses: [] },
});

let page: ReturnType<typeof drawing>;
let home: { counts: { category: string; titles: number }[]; wanted: number; recent: unknown[] };
let groups: unknown[];

beforeEach(() => {
  session.categories = [{ key: "stamps", label: "Stamps" }, ...known];
  home = {
    counts: [
      { category: "coins", titles: 2 },
      { category: known[0]!.key, titles: 1 },
      { category: last.key, titles: 214 },
    ],
    wanted: 12,
    recent: [item("r", known[0]!.key)],
  };
  groups = [];
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/home") return home as never;
    if (path.startsWith("/search")) return { groups } as never;
    if (path === "/scans") return { items: [{ id: "s", code: "123", note: null }] } as never;
    if (path === "/duplicates") return { items: [] } as never;
    if (path === "/backups") return { attention: "none" } as never;
    return undefined as never;
  });
  page = drawing();
});

afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const draw = (query = "") =>
  page.draw(createElement(Home, { query: new URLSearchParams(query) }));
const tiles = () =>
  [...page.box.querySelectorAll('nav[aria-label="Types"] a')].map((tile) => [
    tile.querySelector("b")!.textContent,
    tile.querySelector("span")!.textContent,
  ]);

describe("Home", () => {
  it("shows a tile for every type, empty ones too", async () => {
    await draw();
    expect(tiles()).toHaveLength(known.length + 2);
    expect(tiles()).toContainEqual([known[1]!.label, "0 titles"]);
  });

  it("puts the types in order, then any other", async () => {
    await draw();
    expect(tiles().map(([label]) => label)).toEqual([
      ...known.map((type) => type.label),
      "Stamps",
      "coins",
    ]);
  });

  it("names a tile with its count", async () => {
    await draw();
    expect(tiles()).toContainEqual([known[0]!.label, "1 title"]);
    expect(tiles()).toContainEqual([last.label, "214 titles"]);
    const link = page.box.querySelector(`a[href="/t/${last.key}"]`)!;
    expect(link.textContent).toBe(`${last.label} 214 titles`);
  });

  it("a type this app does not know has a tile", async () => {
    await draw();
    expect(page.links()).toContainEqual(["coins 2 titles", "/t/coins"]);
    expect(page.links()).toContainEqual(["Stamps 0 titles", "/t/stamps"]);
  });

  it("keeps search, scan, sync, uploads, backup and needs details", async () => {
    await draw();
    expect(page.box.querySelector('input[type="search"]')).not.toBeNull();
    for (const words of ["Scan a barcode", "Sync now", "There is no backup yet", "Needs details"]) {
      expect(page.text()).toContain(words);
    }
  });

  it("has no recently added", async () => {
    await draw();
    expect(page.text()).not.toContain("Recently added");
    expect(page.text()).not.toContain("Thing r");
  });

  it("says when the shelves are empty", async () => {
    home = { counts: [], wanted: 0, recent: [] };
    await draw();
    expect(page.text()).toContain("Nothing on the shelves yet");
  });

  it("links to the combined wishlist, also with nothing wanted", async () => {
    await draw();
    expect(page.links()).toContainEqual(["Wishlists: 12 wanted", "/wishlists"]);
    home = { ...home, wanted: 0 };
    page.done();
    page = drawing();
    await draw();
    expect(page.links()).toContainEqual(["Wishlists: 0 wanted", "/wishlists"]);
  });

  it("groups results by type with a link to all of them", async () => {
    groups = [
      { category: last.key, total: 214, items: [item("b", last.key)] },
      { category: known[0]!.key, total: 50, items: [item("a", known[0]!.key)] },
    ];
    await draw("q=thing");
    expect(page.text()).toContain("264 found in 2 types");
    expect([...page.box.querySelectorAll("h2")].slice(0, 2).map((h) => h.textContent)).toEqual([
      `${known[0]!.label}: 50 found`,
      `${last.label}: 214 found`,
    ]);
    expect(page.links()).toContainEqual([
      `See all 214 in ${last.label}`,
      `/t/${last.key}?q=thing`,
    ]);
  });

  it("says when nothing matches", async () => {
    await draw("q=thing");
    expect(page.text()).toContain("Nothing matches");
  });
});
