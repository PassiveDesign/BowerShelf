// @vitest-environment jsdom
// A type's wishlist, and the combined one.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { modules } from "../src/categories";
import { ToastProvider } from "../src/parts/Toast";
import { Wishlists } from "../src/screens/Wishlists";
import { drawing } from "./drawn";

const [first, second] = [modules[0]!, modules[1]!];
const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [] as { id: string; display_name: string }[],
  categories: [] as { key: string; label: string }[],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const wish = (id: string, category: string) => ({
  id,
  title_id: id,
  priority: 2,
  target_price_cents: null,
  link: null,
  notes: null,
  title: { id, category, name: `Wanted ${id}`, year: null, details: {}, copies: [], cover: null },
});

let page: ReturnType<typeof drawing>;
let items: unknown[];

beforeEach(() => {
  session.users = [
    { id: "u1", display_name: "First" },
    { id: "u2", display_name: "Second" },
  ];
  session.categories = [first, second].map(({ key, label }) => ({ key, label }));
  items = [wish("b", second.key), wish("a", first.key)];
  vi.spyOn(api, "get").mockImplementation(async () => ({ items }) as never);
  window.history.replaceState(null, "", "/");
  page = drawing();
});

afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const draw = (type?: string, query = "") =>
  page.draw(
    createElement(
      ToastProvider,
      null,
      createElement(Wishlists, { type, query: new URLSearchParams(query) }),
    ),
  );
const tabs = () => [...page.box.querySelectorAll('[role="tab"]')];

describe("a type's wishlist", () => {
  it("shows only its type", async () => {
    await draw(first.key);
    expect(page.text()).toContain("Wanted a");
    expect(page.text()).not.toContain("Wanted b");
    expect(page.box.querySelector("h1")!.textContent).toBe("Wishlist");
  });

  it("keeps the type when the person changes", async () => {
    await draw(first.key);
    await page.press(tabs()[1]);
    expect(window.location.pathname + window.location.search).toBe(
      `/t/${first.key}/wishlist?user=u2`,
    );
  });

  it("names the type when there is nothing", async () => {
    items = [];
    await draw(first.key);
    expect(page.text()).toContain(`Nothing wanted in ${first.label}`);
    await draw(first.key, "user=u2");
    expect(page.text()).toContain(`Second has nothing in ${first.label} on their list.`);
  });

  it("has one tab with one person and two with two", async () => {
    await draw(first.key);
    expect(tabs()).toHaveLength(2);
    session.users = [session.users[0]!];
    await draw(first.key);
    expect(tabs()).toHaveLength(1);
  });
});

describe("the combined wishlist", () => {
  it("groups by type in order", async () => {
    await draw();
    expect([...page.box.querySelectorAll("h2")].map((h) => h.textContent)).toEqual([
      first.label,
      second.label,
    ]);
    expect(page.box.querySelector("h1")!.textContent).toBe("Wishlists");
  });
});
