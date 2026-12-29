// @vitest-environment jsdom
// "Which type is it?": nothing is chosen for the person, and nothing is lost.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { modules } from "../src/categories";
import { placeOf, PlaceContext } from "../src/place";
import { Choose } from "../src/screens/Choose";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({ categories: [] as { key: string; label: string }[] }));
vi.mock("../src/session", () => ({ useSession: () => session }));
vi.mock("../src/local/copy", () => ({ database: async () => ({}) }));
vi.mock("../src/local/queue", () => ({
  queued: async () => [{ id: "w1", data: { category: modules[2]!.key } }],
}));

session.categories = modules.map(({ key, label }) => ({ key, label }));
const taking = modules.filter((module) => module.barcodes);

let page: ReturnType<typeof drawing>;
beforeEach(() => {
  window.history.replaceState(null, "", "/add");
  page = drawing();
});
afterEach(() => page.done());

const draw = (query: string, type: string | null = null) =>
  page.draw(
    createElement(
      PlaceContext.Provider,
      { value: placeOf(type, session.categories as never) },
      createElement(Choose, { query: new URLSearchParams(query) }),
    ),
  );

describe("which type is it", () => {
  it("offers every type that takes barcodes", async () => {
    await draw("barcode=123");
    expect(page.links().map(([label]) => label)).toEqual(taking.map((module) => module.label));
  });

  it("puts the type it was opened from first", async () => {
    const from = taking.at(-1)!;
    await draw("barcode=123", from.key);
    expect(page.links()[0]![0]).toBe(from.label);
    expect(page.links()).toHaveLength(taking.length);
  });

  it("loses nothing on the way to the form", async () => {
    const query = "barcode=123&owner=shared&note=Blue&scan=s1&etched=A";
    await draw(query);
    for (const [, href] of page.links()) expect(href).toMatch(new RegExp(`/add\\?${query}$`));
  });

  it("sends a refused addition to its own type", async () => {
    await draw("waiting=w1");
    await page.draw(null);
    expect(window.location.pathname + window.location.search).toBe(
      `/t/${modules[2]!.key}/add?waiting=w1`,
    );
  });
});
