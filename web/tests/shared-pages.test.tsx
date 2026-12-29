// @vitest-environment jsdom
// The pages that cover every type keep the menu's type, and say which type a thing is in.
import { createElement, type ComponentType } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { modules } from "../src/categories";
import { ToastProvider } from "../src/parts/Toast";
import { placeOf, PlaceContext } from "../src/place";
import { About } from "../src/screens/About";
import { Bin } from "../src/screens/Bin";
import { LocationPage } from "../src/screens/LocationPage";
import { Locations } from "../src/screens/Locations";
import { More } from "../src/screens/More";
import { Needs } from "../src/screens/Needs";
import { Waiting } from "../src/screens/Waiting";
import { drawing } from "./drawn";

const scanned = modules.find((module) => module.barcodes)!;
const unscanned = modules.find((module) => !module.barcodes)!;
const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [{ id: "u1", display_name: "First" }],
  locations: [{ id: "l1", name: "Attic" }],
  settings: { version: "0" },
  categories: [] as { key: string; label: string; lookups: unknown[] }[],
  refresh: async () => {},
}));
vi.mock("../src/session", () => ({ useSession: () => session }));
vi.mock("../src/local/copy", () => ({
  database: async () => ({}),
  current: async () => ({
    titles: new Map([["t1", { id: "t1", category: "kept" }]]),
    byBarcode: new Map(),
  }),
}));
vi.mock("../src/local/queue", () => ({
  queued: async () => [
    {
      id: "q1",
      type: "copy",
      data: { title_id: "t1" },
      user_id: "u1",
      label: "Waiting Copy",
      state: "waiting",
      problem: null,
    },
  ],
}));

session.categories = [
  { key: scanned.key, label: scanned.label, lookups: [] },
  { key: unscanned.key, label: unscanned.label, lookups: [] },
  { key: "kept", label: "Kept things", lookups: [] },
];
const lookup = scanned.lookups?.[0]?.key ?? "none";

const replies: [string, unknown][] = [
  ["/bin", { total: 1, items: [{ deletion_id: "d", type: "title", name: "Gone", detail: "",
    category: "kept", deleted_at: "2026-01-01T00:00:00Z", expires_at: "2026-02-01T00:00:00Z" }] }],
  ["/copies", { total: 1, items: [{ id: "c", owner: "u1", quantity: 1, details: {},
    title: { id: "t1", name: "Shelved", category: "kept" } }] }],
  ["/lookups", [{ key: lookup, label: "A service", notice: "" }]],
  ["/locations/counts", { l1: 1, none: 0 }],
  ["/scans", { items: [] }],
  ["/duplicates", { items: [{ id: "f", kind: "title", first: { id: "a", title_id: "a",
    name: "Twice", category: "kept", owner: null }, second: { id: "b", title_id: "b",
    name: "Twice", category: "kept", owner: null } }] }],
];

let page: ReturnType<typeof drawing>;
beforeEach(() => {
  vi.spyOn(api, "get").mockImplementation(
    async (path: string) => replies.find(([start]) => path.startsWith(start))?.[1] as never,
  );
  page = drawing();
});
afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const draw = <Props extends object>(screen: ComponentType<Props>, type: string | null, props?: Props) =>
  page.draw(
    createElement(
      PlaceContext.Provider,
      { value: placeOf(type, session.categories as never) },
      createElement(ToastProvider, null, createElement(screen, props ?? ({} as Props))),
    ),
  );
const hrefs = () => page.links().map(([, href]) => href);

describe("shared pages", () => {
  it("links keep the type", async () => {
    await draw(More, scanned.key);
    for (const href of hrefs()) expect(href).toMatch(new RegExp(`^/t/${scanned.key}/`));
    await draw(Locations, scanned.key);
    expect(hrefs()).toEqual([`/t/${scanned.key}/locations/l1`, `/t/${scanned.key}/locations/none`]);
  });

  it("More offers Scan only to a type with barcodes", async () => {
    await draw(More, scanned.key);
    expect(hrefs()[0]).toBe(`/t/${scanned.key}/scan`);
    await draw(More, unscanned.key);
    expect(hrefs()).not.toContain(`/t/${unscanned.key}/scan`);
    await draw(More, null);
    expect(hrefs()).not.toContain("/scan");
    expect(hrefs()).not.toContain("/import");
  });

  it("each shared page names the type", async () => {
    await draw(Bin, null);
    expect(page.text()).toContain("Kept things · Title");
    await draw(LocationPage, null, { id: "l1" });
    expect(page.text()).toContain("Kept things · First");
    await draw(Needs, null);
    expect(page.text()).toContain("Kept things: Twice");
    await draw(Waiting, null);
    expect(page.text()).toContain("Kept things · Copy");
    await draw(About, null);
    expect(page.text()).toContain(`For ${scanned.label}`);
  });
});
