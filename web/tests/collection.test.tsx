// @vitest-environment jsdom
// One type's collection: what the server is asked, and what Clear empties.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { activeCount, apiQuery, clearing, Collection } from "../src/screens/Collection";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  users: [],
  locations: [],
  categories: [{ key: "first", label: "First", filters: [], sorts: [] }],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const address = (text: string) => new URLSearchParams(text);

let page: ReturnType<typeof drawing>;
let asked: string[];
let total: number;

beforeEach(() => {
  asked = [];
  total = 0;
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    asked.push(path);
    return { items: [], total } as never;
  });
  page = drawing();
});

afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const draw = (type: string, query = "") =>
  page.draw(createElement(Collection, { type, query: address(query) }));

describe("a type's collection", () => {
  it("asks for its own type whatever the address says", () => {
    const sent = apiQuery("first", address("category=second&q=x"));
    expect(sent.getAll("category")).toEqual(["first"]);
    expect(sent.get("owned")).toBe("true");
  });

  it("Clear keeps the search", () => {
    expect(clearing(address("q=x&owner=shared&sort=year"))).toEqual({ owner: "", sort: "" });
  });

  it("a sort is not a filter", () => {
    expect(activeCount(address("sort=year&order=desc"))).toBe(0);
    expect(activeCount(address("owner=shared&f.genre=Jazz"))).toBe(2);
  });

  it("names the type when there is nothing", async () => {
    await draw("first");
    expect(page.text()).toContain("Nothing in First yet");
    await draw("first", "q=zz");
    expect(page.text()).toContain("Nothing in First matches");
  });

  it("says when there is no such type", async () => {
    await draw("nowhere");
    expect(page.text()).toContain("There is no type like that here");
  });

  it("lists a type this app does not know", async () => {
    total = 1;
    await draw("elsewhere");
    expect(page.text()).toContain("1 title");
    expect(page.text()).not.toContain("There is no type");
  });
});
