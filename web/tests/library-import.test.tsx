// @vitest-environment jsdom
// Importing your own games: what is said before, the preview's ticks and choices, and the end.
import { act, createElement } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import type { ImportJob, LibraryPreview, LibraryRow, Service } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { fromSteam } from "../src/lib/playtime";
import { Add } from "../src/screens/Add";
import { Import } from "../src/screens/Import";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [
    { id: "u1", display_name: "First" },
    { id: "u2", display_name: "Second" },
  ],
  settings: { currency: "AUD" },
  locations: [],
  categories: [
    {
      key: "video_game",
      label: "Video games",
      imports: [],
      lookups: [{ key: "igdb", pictures: false }],
      accounts: [
        {
          key: "steam",
          label: "Steam",
          hint: "PC games you own there",
          service: "steam",
          account_label: "Steam id, profile address or custom name",
          library: true,
          statement: ["What is kept, in words.", "Never enter a Steam password."],
          only_with_key: true,
          configured: true,
        },
      ],
    },
  ],
}));

vi.mock("../src/session", () => ({ useSession: () => session }));
vi.mock("../src/parts/Toast", async (real) => ({
  ...(await real<typeof import("../src/parts/Toast")>()),
  useToast: () => () => {},
}));

const row = (line: number, over: Partial<LibraryRow> = {}): LibraryRow => ({
  line,
  name: `Game ${line}`,
  match: "",
  minutes: 0,
  last_played: null,
  reason: "",
  options: [],
  ...over,
});

const preview = (over: Partial<LibraryPreview> = {}): LibraryPreview => {
  const found: LibraryPreview = {
    digest: "d1",
    counts: {
      rows: 6,
      same: 1,
      missing: 1,
      new: 2,
      joined: 0,
      choose: 1,
      unmatched: 0,
      apart: 1,
      left_out: 0,
      removed: 0,
    },
    new: [row(1, { minutes: 90, last_played: "2026-12-03" }), row(2)],
    joined: [],
    choose: [row(3, { options: [{ id: "igdb:7", label: "Game 3 (2001)" }] })],
    unmatched: [],
    apart: [row(4)],
    left_out: [],
    removed: [],
    missing: [{ name: "Old Game" }],
    untimed: false,
    notes: [],
    again: 0,
    ...over,
  };
  return found;
};

const job = (over: Partial<ImportJob> = {}): ImportJob => ({
  id: "j1",
  category: "video_game",
  importer: "steam",
  owner: "u1",
  location_id: null,
  state: "ready",
  done: 0,
  total: 0,
  pause: 0,
  code: "",
  message: "",
  result: null,
  ...over,
});

let page: ReturnType<typeof drawing>;
let current: ImportJob | null;
let shown: LibraryPreview;

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
});
beforeEach(() => {
  page = drawing();
  current = job();
  shown = preview();
  vi.spyOn(api, "fetch").mockImplementation((async (path: string) =>
    path.endsWith("/preview") ? shown : current) as typeof api.fetch);
  vi.spyOn(api, "get").mockImplementation((async () => [
    { key: "steam", label: "Steam", needs: ["BOWERSHELF_STEAM_API_KEY"], configured: true },
  ]) as unknown as typeof api.get<Service[]>);
});
afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const open = () => page.draw(createElement(Import, { type: "video_game" }));
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent === words);
const boxes = () => [...page.box.querySelectorAll<HTMLInputElement>("input[type=checkbox]")];
const sent = (post: { mock: { calls: unknown[][] } }) => post.mock.calls[0]![1];

const type = async (input: HTMLInputElement | HTMLSelectElement, value: string) => {
  const prototype = Object.getPrototypeOf(input) as object;
  const set = Object.getOwnPropertyDescriptor(prototype, "value")!.set!;
  await act(async () => {
    set.call(input, value);
    const event = input instanceof HTMLSelectElement ? "change" : "input";
    input.dispatchEvent(new Event(event, { bubbles: true }));
  });
};

describe("asking", () => {
  it("says what is kept, and sends that it was agreed, as yourself", async () => {
    current = null;
    const post = vi.spyOn(api, "post").mockResolvedValue(job({ state: "asking" }) as never);
    await open();
    expect(page.text()).toContain("What is kept, in words.");
    expect(page.text()).not.toContain("Owner");
    await type(page.box.querySelector("input")!, "invented-player");
    await page.press(button("I agree, ask Steam"));
    expect(sent(post)).toMatchObject({
      importer: "steam",
      account: "invented-player",
      owner: "u1",
      location_id: null,
      agreed: true,
    });
  });

  it("is offered only where the server has the key", async () => {
    const [spec] = session.categories[0]!.accounts;
    await page.draw(createElement(Add, { type: "video_game" }));
    expect(page.text()).toContain("Import from Steam instead");
    spec!.configured = false;
    await page.draw(createElement(Add, { type: "video_game", query: new URLSearchParams("x=1") }));
    expect(page.text()).not.toContain("Import from Steam");
    spec!.configured = true;
  });
});

describe("the preview", () => {
  it("counts every section, ticks what is new and sends what is chosen", async () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({
      batch_id: "b",
      titles_added: 3,
      added: 3,
      joined: 0,
      backlog: 2,
      refreshed: 1,
      unmatched: 1,
    } as never);
    await open();
    expect(page.text()).toContain("2 new, 1 to choose, 1 demos, tools and add-ons");
    expect(page.text()).toContain("1.5 hours · last played 3 Dec 2026");
    expect(page.text()).toContain("No longer on Steam (1)");
    expect(boxes().map((box) => box.checked)).toEqual([true, true, false]);
    await type(page.box.querySelector("select")!, "igdb:7");
    await page.press(boxes()[1]);
    await page.press(button("Import 2 games"));
    expect(sent(post)).toEqual({
      digest: "d1",
      change: [],
      add: [1, 3],
      choices: { 3: "igdb:7" },
      backlog: true,
    });
    expect(page.text()).toContain("3 added, 0 beside a copy you had, 2 in Backlog");
    expect(page.links()).toContainEqual([
      "Go through the games without a status",
      "/t/video_game/p/statuses?owner=u1",
    ]);
  });

  it("warns when no game has any time, with a box that is ticked", async () => {
    shown = preview({ untimed: true });
    const post = vi.spyOn(api, "post").mockResolvedValue(null as never);
    await open();
    const box = boxes()[0]!;
    expect(page.text()).toContain("may be hiding it");
    expect(box.checked).toBe(true);
    await page.press(box);
    await page.press(button("Import 2 games"));
    expect(sent(post)).toMatchObject({ backlog: false });
  });

  it("refreshes hours when nothing is ticked", async () => {
    await open();
    await page.press(button("Untick all"));
    expect(button("Refresh hours")).toBeTruthy();
  });

  it("shows 100 rows, then 200 more, and finds in all of them", async () => {
    const many = Array.from({ length: 1000 }, (_, index) => row(index + 1));
    shown = preview({ new: many, choose: [], apart: [] });
    await open();
    expect(boxes()).toHaveLength(100);
    await page.press(button("Show more (900 not shown)"));
    expect(boxes()).toHaveLength(300);
    await type(page.box.querySelector<HTMLInputElement>("input[type=search]")!, "Game 999");
    expect(boxes()).toHaveLength(1);
    expect(button("Import 1000 games")).toBeTruthy();
  });
});

describe("hours from Steam", () => {
  it("adds up each person's apps and takes the latest date", () => {
    const one = (user_id: string, minutes: number, last_played_on: string | null) =>
      ({ user_id, minutes, last_played_on, source: "steam" }) as never;
    const lines = fromSteam(
      [one("u1", 600, "2026-12-03"), one("u1", 150, "2026-11-20"), one("u2", 0, null)],
      session.users as never,
    );
    expect(lines).toEqual([
      "First: 12.5 hours, last played 3 Dec 2026, from Steam",
      "Second: 0.0 hours, from Steam",
    ]);
  });
});

describe("a game that is waiting to be told what it is", () => {
  it("is looked up from its edit form, and nothing else is", () => {
    const module = moduleFor("video_game")!;
    expect(module.unmatched!({ steam_id: 10 })).toBe(true);
    expect(module.unmatched!({ steam_id: 10, igdb_id: 5 })).toBe(false);
    expect(module.unmatched!({ platform: "PC" })).toBe(false);
  });
});
