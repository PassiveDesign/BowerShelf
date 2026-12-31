// @vitest-environment jsdom
// The quick screen: one tap sets a status and moves on; Skip, Undo and what is left.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import type { Title } from "../src/api/types";
import { link } from "../src/local/link";
import { SortOut, unsortedPath } from "../src/screens/SortOut";
import { drawing } from "./drawn";

vi.mock("../src/session", () => ({
  useSession: () => ({ user: { id: "u1" }, users: [{ id: "u1", display_name: "First" }] }),
}));

const held = new Map<string, { version: number; status: string | null }>();
const game = (id: string): Title => {
  const mine = held.get(id);
  return {
    id,
    name: `Game ${id}`,
    year: 2001,
    details: { platform: "Console One" },
    cover: null,
    copies: [{ id: `c-${id}`, owner: "u1" }],
    plays: id === "c" ? [{ id: "p", played_on: "2026-12-30", user_ids: ["u1"] }] : [],
    statuses: mine ? [{ user_id: "u1", ...mine }] : [],
  } as unknown as Title;
};

let asked: string[];
let puts: [string, { version: number; status: string | null }][];
let refuse: ApiError | undefined;
let unsorted: { ids: string[]; again: string[] };
let page: ReturnType<typeof drawing>;

beforeEach(() => {
  held.clear();
  held.set("c", { version: 1, status: "backlog" });
  asked = [];
  puts = [];
  refuse = undefined;
  unsorted = { ids: ["a", "b"], again: ["c"] };
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    asked.push(path);
    if (path.startsWith("/unsorted")) return unsorted as never;
    return game(path.split("/")[2]!) as never;
  });
  vi.spyOn(api, "put").mockImplementation(async (path: string, body: unknown) => {
    if (refuse) throw refuse;
    const said = body as { version: number; status: string | null };
    puts.push([path, said]);
    const id = path.split("/")[2]!;
    const saved = { version: said.version + 1, status: said.status };
    held.set(id, saved);
    return saved as never;
  });
  page = drawing();
});

afterEach(() => {
  page.done();
  link.reset();
  vi.restoreAllMocks();
});

const draw = async (query = "") => {
  const props = { type: "video_game", query: new URLSearchParams(query) };
  await page.draw(createElement(SortOut, props));
  await act(async () => {});
};
const button = (start: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent!.startsWith(start));
const press = async (start: string) => {
  await page.press(button(start));
  await act(async () => {});
};
const shown = () => page.box.querySelector(".title-head h2")?.textContent;

describe("the quick screen", () => {
  it("goes from the first to the last, then those played since", async () => {
    await draw();
    expect(shown()).toBe("Game a");
    expect(page.text()).toContain("3 left");
    expect(page.text()).toContain("Console One · 2001");
    expect(page.text()).not.toContain("played since");
    await press("Finished");
    expect(shown()).toBe("Game b");
    await press("Active");
    expect(page.text()).toContain("In your Backlog, but played since");
    expect(page.text()).toContain("Last played 30 Dec 2026");
    await press("Shelved");
    expect(page.text()).toContain("0 left");
    expect(page.text()).toContain("Nothing left to go through");
    expect(puts.map(([path, body]) => [path, body.version, body.status])).toEqual([
      ["/titles/a/status", 0, "finished"],
      ["/titles/b/status", 0, "active"],
      ["/titles/c/status", 1, "shelved"],
    ]);
  });

  it("skips without saving, and takes back each tap and skip", async () => {
    await draw();
    await press("Skip");
    expect([shown(), puts.length]).toEqual(["Game b", 0]);
    await press("Abandoned");
    await press("Undo");
    expect(shown()).toBe("Game b");
    expect(puts.at(-1)).toEqual(["/titles/b/status", { version: 1, status: null }]);
    await press("Undo");
    expect([shown(), puts.length]).toEqual(["Game a", 2]);
    expect(button("Undo")).toBeUndefined();
  });

  it("undoes a change to one played since back to what it was", async () => {
    unsorted = { ids: [], again: ["c"] };
    await draw();
    await press("Finished");
    await press("Undo");
    expect(puts.at(-1)).toEqual(["/titles/c/status", { version: 2, status: "backlog" }]);
    expect(shown()).toBe("Game c");
  });

  it("stays on the game and says why a save was refused", async () => {
    await draw();
    refuse = new ApiError(0, "no_answer", "BowerShelf did not answer in time. Try again");
    await press("Finished");
    expect(shown()).toBe("Game a");
    expect(page.text()).toContain("did not answer in time");
    refuse = new ApiError(409, "stale_version", "stale");
    held.set("a", { version: 4, status: "active" });
    await press("Finished");
    expect(page.text()).toContain("This was changed on another device");
    refuse = undefined;
    await press("Finished");
    expect(puts.at(-1)![1]).toEqual({ version: 4, status: "finished" });
  });

  it("carries the filters of the Collection page, all but my status", async () => {
    await draw("owner=shared&location=l1&f.genre=Puzzle&q=one&rated=6&mine=active&sort=year");
    const sent = new URLSearchParams(asked[0]!.split("?")[1]);
    expect(Object.fromEntries(sent)).toEqual({
      category: "video_game",
      owner: "shared",
      location_id: "l1",
      filter: "genre:Puzzle",
      q: "one",
      rated: "6",
    });
    expect(unsortedPath("video_game", new URLSearchParams())).toBe(
      "/unsorted?category=video_game",
    );
  });

  it("needs a connection to set anything", async () => {
    link.set("offline");
    await draw();
    expect(button("Finished")!.disabled).toBe(true);
    expect(page.text()).toContain("Needs a connection");
  });
});
