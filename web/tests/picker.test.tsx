// @vitest-environment jsdom
// The page that picks one: what it asks, what it shows and says, and what it remembers.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import type { PickOffers, PickTitles, Title } from "../src/api/types";
import { modules } from "../src/categories";
import { forget } from "../src/local/copy";
import { today } from "../src/lib/days";
import { link } from "../src/local/link";
import { recall } from "../src/pick/memory";
import { Collection } from "../src/screens/Collection";
import { Picker } from "../src/screens/Picker";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [{ id: "u1", display_name: "First" }],
  locations: [{ id: "l1", name: "Shelf A" }],
  categories: [
    { key: "vinyl", label: "Vinyl", filters: [], sorts: [] },
    { key: "board_game", label: "Board games", filters: [], sorts: [] },
    { key: "magic", label: "MTG", filters: [], sorts: [] },
    { key: "video_game", label: "Video games", filters: [], sorts: [] },
  ],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const arrived = vi.hoisted(() => ({ back: false }));
vi.mock("../src/router", async (original) => ({
  ...(await original<object>()),
  arrivedByBack: () => arrived.back,
}));

const remembering = vi.hoisted(() => ({ held: undefined as Promise<void> | undefined }));
vi.mock("../src/pick/memory", async (original) => {
  const memory = await original<typeof import("../src/pick/memory")>();
  return {
    ...memory,
    recall: async (user: string, type: string) => {
      await remembering.held; // what the device remembers is read slowly
      return memory.recall(user, type);
    },
  };
});

const title = (id: string, over: Partial<Title> = {}): Title =>
  ({
    id,
    category: "vinyl",
    name: `Album ${id}`,
    year: 1973,
    details: { artists: ["Artist One"] },
    cover: null,
    copies: [
      { id: `${id}-1`, owner: "u1", location_id: "l1" },
      { id: `${id}-2`, owner: "shared", location_id: null },
    ],
    ...over,
  }) as unknown as Title;

let matches: Record<string, PickTitles>; // by the query, "" for any other
let offers: PickOffers;
let asked: string[];
let gone: Set<string>;
let held: Promise<void> | undefined; // a title's reply waits for this
let chance: number;
let page: ReturnType<typeof drawing>;

const found = (ids: string[], over: Partial<PickTitles> = {}) => ({
  ids,
  skipped: 0,
  left_out: 0,
  ...over,
});

beforeEach(() => {
  matches = { "": found(["a", "b", "c"]) };
  offers = { owners: ["u1", "shared"], location_ids: ["l1"], filters: { genre: ["Rock", "Jazz"] } };
  asked = [];
  gone = new Set();
  held = undefined;
  remembering.held = undefined;
  chance = 0;
  arrived.back = false;
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    asked.push(path);
    const [where = "", query = ""] = path.split("?");
    if (where === "/pick/titles") {
      const rest = new URLSearchParams(query);
      rest.delete("category");
      return structuredClone(matches[rest.toString()] ?? matches[""]) as never; // new each time
    }
    if (where === "/pick/offers") return offers as never;
    if (where === "/titles") return { items: [], total: 0 } as never;
    if (where.startsWith("/categories/")) return [] as never;
    const id = where.split("/")[2]!;
    await held;
    if (gone.has(id)) throw new ApiError(404, "not_found", "There is no such title");
    return title(id) as never;
  });
  page = drawing();
});

afterEach(async () => {
  page.done();
  link.reset();
  await forget();
  vi.restoreAllMocks();
});

const settle = () => act(async () => new Promise((done) => setTimeout(done, 0)));
const draw = async (query = "", type = "vinyl") => {
  const props = { type, query: new URLSearchParams(query), random: () => chance };
  await page.draw(createElement(Picker, props));
  await settle();
};
const button = (name: string) =>
  [...page.box.querySelectorAll("button")].find(
    (one) => (one.getAttribute("aria-label") ?? one.textContent) === name,
  );
const press = async (name: string) => {
  await page.press(button(name));
  await settle();
};
const picked = () => page.box.querySelector(".title-head h2")?.textContent;
const said = () => page.box.querySelector('[role="status"]')!.textContent;
const select = (label: string) =>
  [...page.box.querySelectorAll("label")]
    .find((one) => one.firstChild?.textContent === label)!
    .querySelector("select")!;
const words = () => [...page.box.querySelectorAll("p")].map((one) => one.textContent);

describe("picking one", () => {
  it("only five types have the button and the page", async () => {
    const with_one = modules.filter((module) => module.picker).map((module) => module.key);
    expect(with_one.sort()).toEqual(["board_game", "book", "cd", "video_game", "vinyl"]);
    const collection = async (type: string) => {
      await page.draw(createElement(Collection, { type, query: new URLSearchParams() }));
      return page.links().filter(([name]) => name === "Pick one for me");
    };
    expect(await collection("vinyl")).toEqual([["Pick one for me", "/t/vinyl/p/pick"]]);
    expect(await collection("magic")).toEqual([]);
  });

  it("carries the search and the filters, not wanted or the sort", async () => {
    const query = "q=blue&owner=shared&location=l1&status=both&sort=year&order=desc&f.genre=Jazz";
    await page.draw(
      createElement(Collection, { type: "vinyl", query: new URLSearchParams(query) }),
    );
    expect(page.links()).toContainEqual([
      "Pick one for me",
      "/t/vinyl/p/pick?q=blue&owner=shared&location=l1&f.genre=Jazz",
    ]);
    await draw("q=blue&owner=shared&location=l1&f.genre=Jazz");
    expect(asked).toContain(
      "/pick/titles?category=vinyl&q=blue&owner=shared&location_id=l1&filter=genre%3AJazz",
    );
  });

  it("names what it has no control for, and removes each", async () => {
    window.history.replaceState(null, "", "/t/vinyl/p/pick?q=blue&f.label=One&f.genre=Jazz");
    await draw("q=blue&f.label=One&f.genre=Jazz");
    const kept = [...page.box.querySelectorAll(".pick-kept span")].map((one) => one.textContent);
    expect(kept).toEqual(["Search: blue", "Label: One"]);
    await press("Remove Label: One");
    expect(window.location.search).toBe("?q=blue&f.genre=Jazz");
    await press("Clear");
    expect(window.location.search).toBe("");
  });

  it("shows cover, name, year, people and where each copy is", async () => {
    await draw();
    expect(picked()).toBe("Album a");
    expect(page.box.querySelector(".title-head .tile")).not.toBeNull();
    expect(words()).toContain("Artist One · 1973");
    const copies = [...page.box.querySelectorAll(".pick-copies li")].map((one) => one.textContent);
    expect(copies).toEqual(["First · Shelf A", "Shared · No location"]);
    expect(page.links()).toContainEqual(["Open", "/title/a"]);
  });

  it("says how many, how many skipped and that expansions are left out", async () => {
    matches[""] = found(["a"], { skipped: 12, left_out: 2 });
    await draw("", "board_game");
    expect(words()).toContain("Choosing from 1 title");
    expect(words()).toContain(
      "12 titles skipped: they do not say the number of players or the play time.",
    );
    expect(words()).toContain("2 expansions match too. They are never picked.");
    matches = { "": found(["a", "b"], { skipped: 1, left_out: 1 }) };
    page.done();
    page = drawing();
    await draw("", "board_game");
    expect(words()).toContain("Choosing from 2 titles");
    expect(words()).toContain(
      "1 title skipped: it does not say the number of players or the play time.",
    );
    expect(words()).toContain("1 expansion matches too. They are never picked.");
  });

  it("nothing matches", async () => {
    matches[""] = found([], { skipped: 3 });
    await draw("f.players=9", "board_game");
    expect(page.box.querySelector(".empty h2")?.textContent).toBe("Nothing matches");
    expect(button("Clear the filters")).toBeTruthy();
    expect(button("Pick again")).toBeUndefined();
    expect(page.links().map(([name]) => name)).not.toContain("Open");
    expect(page.text()).toContain("3 titles skipped");
    await draw("", "board_game");
    expect(page.text()).toContain("Nothing in Board games to pick from yet");
    expect(page.links()).toContainEqual(["Add to Board games", "/t/board_game/add"]);
  });

  it("a filter that removes the pick picks again, one that does not leaves it", async () => {
    matches["filter=genre%3AJazz"] = found(["a", "b"]);
    matches["filter=genre%3ARock"] = found(["c"]);
    await draw();
    expect(picked()).toBe("Album a");
    await draw("f.genre=Jazz");
    expect(picked()).toBe("Album a");
    await draw("f.genre=Rock");
    expect(picked()).toBe("Album c");
  });

  it("Back shows the same pick and counts nothing", async () => {
    await draw();
    await press("Pick again");
    expect(picked()).toBe("Album b");
    const before = await recall("u1", "vinyl");
    page.done();
    page = drawing();
    arrived.back = true;
    await draw();
    expect(picked()).toBe("Album b");
    expect(await recall("u1", "vinyl")).toEqual(before);
  });

  it("a pick that never appeared is not counted", async () => {
    let release = () => {};
    held = new Promise((done) => (release = done));
    matches["filter=genre%3ARock"] = found(["c"]);
    await draw();
    await draw("f.genre=Rock"); // "a" was asked for and no longer matches
    await act(async () => release());
    await settle();
    expect(picked()).toBe("Album c");
    expect((await recall("u1", "vinyl")).shown).toEqual({ c: 1 });
  });

  it("a title deleted meanwhile is passed over", async () => {
    gone.add("a");
    await draw();
    expect(picked()).toBe("Album b");
    expect((await recall("u1", "vinyl")).shown).toEqual({ b: 1 });
    expect(asked.filter((path) => path.startsWith("/pick/titles")).length).toBeGreaterThan(1);
  });

  it("the focus stays on Pick again", async () => {
    await draw();
    let release = () => {};
    held = new Promise((done) => (release = done));
    const again = button("Pick again")!;
    again.focus();
    await page.press(again);
    expect(again.getAttribute("aria-disabled")).toBe("true");
    expect(again.disabled).toBe(false);
    expect(document.activeElement).toBe(again);
    const before = asked.length;
    await page.press(again); // ignored
    expect(asked.length).toBe(before);
    await act(async () => release());
    await settle();
    expect(document.activeElement).toBe(again);
    expect(again.getAttribute("aria-disabled")).toBe("false");
  });

  /** Hold what `hold` sets, until the returned function is called. */
  const holding = (hold: (promise: Promise<void>) => void) => {
    let release = () => {};
    hold(new Promise((done) => (release = done)));
    return async () => {
      await act(async () => release());
      await settle();
    };
  };
  const lose = async () => {
    await act(async () => link.set("offline"));
    await settle();
  };

  it("Pick again is answered when the list is read again meanwhile", async () => {
    await draw();
    const release = holding((promise) => (remembering.held = promise));
    await press("Pick again");
    await lose();
    await release();
    expect(picked()).toBe("Album b");
    expect((await recall("u1", "vinyl")).shown).toEqual({ a: 1, b: 1 });
  });

  it("Pick again picks from the newest list", async () => {
    await draw();
    const release = holding((promise) => (remembering.held = promise));
    await press("Pick again");
    matches[""] = found(["a", "c"]); // "b" has gone
    await lose();
    await release();
    expect(picked()).toBe("Album c");
  });

  it("Pick again is answered when the title on its way no longer matches", async () => {
    await draw();
    const release = holding((promise) => (held = promise));
    await press("Pick again"); // "b" is asked for
    matches[""] = found(["a", "c"]);
    await lose();
    await release();
    expect(picked()).toBe("Album c");
    expect((await recall("u1", "vinyl")).shown).toEqual({ a: 1, c: 1 });
  });

  it("Back shows the same pick when the list is read again meanwhile", async () => {
    await draw();
    await press("Pick again");
    page.done();
    page = drawing();
    arrived.back = true;
    const release = holding((promise) => (remembering.held = promise));
    await draw();
    await lose();
    await release();
    expect(picked()).toBe("Album b");
    expect((await recall("u1", "vinyl")).shown).toEqual({ a: 1, b: 1 });
  });

  it("says the new pick, the same pick and a new round", async () => {
    matches[""] = found(["a", "b"]);
    await draw();
    expect(said()).toBe("Picked Album a, 1973");
    await press("Pick again");
    expect(said()).toBe("Picked Album b, 1973");
    await press("Pick again");
    expect(said()).toBe(
      "Picked Album a, 1973. Everything that matches has been shown. Starting again.",
    );
    expect(words()).toContain("Everything that matches has been shown. Starting again.");
    matches["q=x"] = found(["b"]);
    await draw("q=x");
    await press("Pick again");
    expect(said()).toContain("Picked again: Album b, 1973");
  });

  it("each control starts at Any", async () => {
    await draw();
    for (const label of ["Genre", "Style", "Owner", "Location"]) {
      expect(select(label).value, label).toBe("");
      expect(select(label).options[0]!.textContent, label).toBe("Any");
    }
    const genres = [...select("Genre").options].map((one) => one.textContent);
    expect(genres).toEqual(["Any", "Jazz", "Rock"]);
    await draw("f.genre=Polka");
    expect(select("Genre").value).toBe("Polka");
  });
});

describe("plays in the picker", () => {
  const box = () => page.box.querySelector<HTMLInputElement>(".check-row input[type=checkbox]")!;

  it("shows nothing matches when a title fails to load and the list empties", async () => {
    matches[""] = found(["a"]);
    gone.add("a");
    await draw();
    expect(page.text()).toContain("Nothing in Vinyl to pick from yet");
    expect(page.text()).not.toMatch(/TypeError|undefined|Cannot read/);
  });

  it("favours unless switched off, and remembers the switch", async () => {
    matches[""] = found(["a", "b"], { last_played: [today(), null] });
    chance = 0.5; // even chances give the second, weights of 1 and 10 give it too
    await draw();
    expect(box().checked).toBe(true);
    await page.press(box());
    expect(localStorage.getItem("bowershelf.pick.favour")).toBe("off");
    page.done();
    page = drawing();
    await draw();
    expect(box().checked).toBe(false);
    localStorage.clear();
  });

  it("weighs by when each was last played, and not when off", async () => {
    matches[""] = found(["a", "b"], { last_played: [today(), null] });
    chance = 0.3;
    await draw();
    expect(picked()).toBe("Album b"); // 1 to 10
    page.done();
    await forget();
    localStorage.setItem("bowershelf.pick.favour", "off");
    page = drawing();
    await draw();
    expect(picked()).toBe("Album a");
    localStorage.clear();
  });

  it("starts no new round when a play is recorded", async () => {
    const post = vi.spyOn(api, "post").mockImplementation(async (_, body) => {
      const { entries } = body as { entries: { id: string }[] };
      return { results: entries.map(({ id }) => ({ id, status: "added" })) } as never;
    });
    await draw();
    const shown = picked();
    const before = await recall("u1", "vinyl");
    matches[""] = found(["a", "b", "c"], { last_played: [today(), null, null] });
    await press("Played");
    expect(post).toHaveBeenCalledTimes(1);
    expect(picked()).toBe(shown);
    expect(await recall("u1", "vinyl")).toEqual(before);
  });

  it("narrows by my status where the type has statuses", async () => {
    await draw("mine=backlog&rated=8", "video_game");
    const sent = new URLSearchParams(asked.find((one) => one.startsWith("/pick/titles"))!.split("?")[1]);
    expect(sent.get("play_status")).toBe("backlog");
    expect(sent.get("rated")).toBe("8");
    expect(select("My status").value).toBe("backlog");
    expect(page.text()).toContain("My rating at least: 4 stars");
    expect(button("Remove My rating at least: 4 stars")).toBeTruthy();
  });
});
