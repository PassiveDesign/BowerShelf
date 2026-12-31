// @vitest-environment jsdom
// The menu, the type's name and the page's title, outside a type and inside one.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { Pages } from "../src/app";
import { modules } from "../src/categories";
import { navigate } from "../src/router";
import { drawing } from "./drawn";

const first = modules[0]!;
const second = modules[1]!;
const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [{ id: "u1", display_name: "First" }],
  locations: [],
  settings: { currency: "AUD", version: "0" },
  categories: [] as unknown[],
}));
vi.mock("../src/session", () => ({ useSession: () => session, SessionGate: () => null }));
vi.mock("../src/parts/SyncBanner", () => ({ SyncBanner: () => null, when: () => "" }));

const title = {
  id: "t1",
  category: second.key,
  name: "Blue Hour",
  year: null,
  barcodes: [],
  details: {},
  cover_photo_id: null,
  cover: null,
  copies: [],
  photos: [],
  wishlist: [],
  plays: [],
  ratings: [],
  statuses: [],
};

let page: ReturnType<typeof drawing>;

beforeEach(() => {
  session.categories = [first, second].map(({ key, label }) => ({
    key,
    label,
    filters: [],
    sorts: [],
    lookups: [],
    imports: [],
  }));
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/titles/t1") return title as never;
    if (path === "/home") return { counts: [], wanted: 0, recent: [] } as never;
    if (path.includes("/values/")) return [] as never;
    return { items: [], total: 0 } as never;
  });
  window.history.replaceState(null, "", "/");
  page = drawing();
});

afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

async function at(path: string) {
  await page.draw(createElement(Pages));
  await act(async () => navigate(path));
  await act(async () => {});
}
const menu = () => page.links(".bottom-tabs").map(([label]) => label);
const open = () =>
  [...page.box.querySelectorAll('.bottom-tabs [aria-current="page"]')].map((a) => a.textContent);

describe("the frame", () => {
  it("has Home, Scan and More outside a type", async () => {
    await at("/more");
    expect(menu()).toEqual(["Home", "Scan", "More"]);
    expect(page.box.querySelector(".type-name")).toBeNull();
  });

  it("has the five pages of a type inside one", async () => {
    await at(`/t/${first.key}`);
    expect(page.links(".bottom-tabs")).toEqual([
      ["Home", "/"],
      ["Collection", `/t/${first.key}`],
      ["Add", `/t/${first.key}/add`],
      ["Wishlist", `/t/${first.key}/wishlist`],
      ["More", `/t/${first.key}/more`],
    ]);
  });

  it("shows the type's name in the bar and in the page's title", async () => {
    await at(`/t/${first.key}`);
    expect(page.box.querySelector(".type-name")!.textContent).toBe(first.label);
    expect(document.title).toBe(`Collection · ${first.label} · BowerShelf`);
  });

  it("marks the page that is open", async () => {
    await at(`/t/${first.key}/wishlist`);
    expect(open()).toEqual(["Wishlist"]);
    await at("/");
    expect(open()).toEqual(["Home"]);
  });

  it("keeps a type's menu on a shared page", async () => {
    await at(`/t/${first.key}/bin`);
    expect(menu()).toContain("Collection");
    expect(page.box.querySelector("h1")!.textContent).toBe("Bin");
  });

  it("a title's page has the menu of its own type", async () => {
    await at(`/t/${first.key}`);
    await at("/title/t1");
    expect(page.box.querySelector(".type-name")!.textContent).toBe(second.label);
    expect(page.links(".bottom-tabs")).toContainEqual(["Collection", `/t/${second.key}`]);
    expect(document.title).toBe(`Blue Hour · ${second.label} · BowerShelf`);
  });

  it("replaces an old address", async () => {
    window.history.replaceState(null, "", `/collection?category=${first.key}&q=a`);
    await page.draw(createElement(Pages));
    expect(window.location.pathname + window.location.search).toBe(`/t/${first.key}?q=a`);
  });
});
