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
  categories: ["first", "video_game", "book", "magic"].map((key) => ({
    key,
    label: key === "first" ? "First" : key,
    filters: [],
    sorts: [],
  })),
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const address = (text: string) => new URLSearchParams(text);

let page: ReturnType<typeof drawing>;
let asked: string[];
let total: number;
let unsorted: { ids: string[]; again: string[] };

beforeEach(() => {
  asked = [];
  total = 0;
  unsorted = { ids: [], again: [] };
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    asked.push(path);
    if (path.startsWith("/unsorted")) return unsorted as never;
    return (path.startsWith("/categories/") ? [] : { items: [], total }) as never;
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

describe("finding by what was played and said", () => {
  it("asks the server with the address's words", () => {
    const sent = apiQuery("video_game", address("rated=8&mine=none&sort=last_played&order=desc"));
    expect(sent.get("rated")).toBe("8");
    expect(sent.get("play_status")).toBe("none");
    expect(sent.get("owned")).toBe("true");
    expect(sent.get("sort")).toBe("last_played");
  });

  it("counts and clears both filters", () => {
    expect(activeCount(address("rated=2&mine=active"))).toBe(2);
    expect(clearing(address("rated=2&mine=active&q=x"))).toEqual({ rated: "", mine: "" });
  });

  const offered = (label: string) => {
    const found = [...page.box.querySelectorAll("label")].find(
      (one) => one.firstChild?.textContent === label,
    );
    return [...(found?.querySelectorAll("option") ?? [])].map((one) => one.textContent);
  };

  it("offers my status only where the type has statuses", async () => {
    await draw("video_game");
    expect(offered("Sort by")).toContain("Last played");
    expect(offered("Sort by")).toContain("My rating");
    expect(offered("My rating at least").slice(0, 3)).toEqual(["Any", "Half a star", "1 star"]);
    expect(offered("My status")).toEqual([
      "Any",
      "Backlog",
      "Active",
      "Shelved",
      "Finished",
      "Abandoned",
      "No status",
    ]);
    await draw("book");
    expect(offered("Sort by")).toContain("Last read");
    expect(offered("My status")).toEqual([]);
    await draw("magic");
    expect(offered("Sort by")).not.toContain("Last played");
    expect(offered("Sort by")).toContain("My rating");
  });
});

describe("the way to the quick screen", () => {
  it("is there while games have no status, with the filters", async () => {
    await draw("video_game");
    expect(page.text()).not.toContain("Go through them");
    unsorted = { ids: ["a", "b"], again: [] };
    await draw("video_game", "owner=shared&mine=active&sort=year");
    expect(page.text()).toContain("2 games have no status. Go through them");
    expect(page.links()).toContainEqual(["Go through them", "/t/video_game/p/statuses?owner=shared"]);
    expect(asked).toContain("/unsorted?category=video_game&owner=shared");
  });

  it("is there for those played since", async () => {
    unsorted = { ids: [], again: ["c"] };
    await draw("video_game");
    expect(page.text()).toContain("1 in your Backlog was played since");
  });

  it("is not asked for where there are no statuses", async () => {
    await draw("book");
    expect(asked.filter((path) => path.startsWith("/unsorted"))).toEqual([]);
  });
});
