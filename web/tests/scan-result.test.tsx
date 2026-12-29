// @vitest-environment jsdom
// What a scan's answer shows. Nothing is chosen for the person.
import { act, createElement, type ComponentProps } from "react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import type { Candidate, ScanFound, ScanReply } from "../src/api/types";
import { forgetAsked } from "../src/scan/ask";
import { Result } from "../src/scan/Result";
import { drawing } from "./drawn";

vi.mock("../src/session", () => ({
  useSession: () => ({
    categories: [
      { key: "vinyl", label: "Vinyl", lookups: [{ key: "discogs" }] },
      { key: "magic", label: "MTG", lookups: [{ key: "scryfall" }] },
      { key: "cd", label: "CDs", lookups: [{ key: "discogs" }] },
      { key: "video_game", label: "Video games", lookups: [{ key: "igdb" }] },
      { key: "board_game", label: "Board games", lookups: [{ key: "bgg" }] },
    ],
  }),
}));

const candidate = (ref: string, categories: string[]): Candidate => ({
  ref,
  name: `Thing ${ref}`,
  detail: "",
  link: `https://example.test/${ref}`,
  image: null,
  categories,
});
const found = (candidates: Candidate[], over: Partial<ScanFound> = {}): ScanFound => ({
  lookup: "discogs",
  label: "Discogs",
  categories: ["vinyl", "magic"],
  candidates,
  more: false,
  problem: null,
  ...over,
});
const reply = (over: Partial<ScanReply>): ScanReply => ({
  code: "4006381333931",
  remembered: [],
  found: [],
  shop: null,
  by_title: [],
  ...over,
});
const byTitle = [{ category: "vinyl", lookup: "discogs", label: "Discogs" }];

function show(over: Partial<ScanReply>) {
  const go = vi.fn();
  const html = renderToString(
    createElement(Result, { reply: reply(over), go, onAgain: () => {} }),
  ).replaceAll("<!-- -->", "");
  expect(go).not.toHaveBeenCalled();
  return html;
}

describe("a scan's answer", () => {
  it("offers what is remembered, and to ask again", () => {
    const html = show({
      remembered: [
        { category: "vinyl", name: "Blue Hour", lookup: null, ref: null, title_id: "t1" },
      ],
    });
    for (const words of ["You have had this before", "Blue Hour", "/title/t1", "Add it again"]) {
      expect(html).toContain(words);
    }
    expect(html).toContain("Look it up again");
  });

  it("has one button for a match of one category", () => {
    const html = show({ found: [found([candidate("1", ["vinyl"])])] });
    expect(html).toContain(">Use this<");
    expect(html).toContain("Vinyl");
    expect(html).not.toContain("Use as");
  });

  it.each([[[]], [["vinyl", "magic"]]])("has a button for each category when it is %j", (mine) => {
    const html = show({ found: [found([candidate("1", mine)])] });
    expect(html).toContain(">Use as Vinyl<");
    expect(html).toContain(">Use as MTG<");
    expect(html).toContain(mine.length ? "Vinyl, MTG" : "Other format");
  });

  it("searches the shop's title at once, and keeps it to edit", () => {
    const shop = { asked: true, label: "UPCitemdb", title: "Invented Quest", problem: null };
    const html = show({ found: [found([])], shop, by_title: byTitle });
    expect(html).toContain("Search for");
    expect(html).toContain('value="Invented Quest"');
    expect(html).toContain("Searched for “Invented Quest”");
    expect(html).toContain("Looking on Discogs…");
    expect(html).not.toContain("not in the lists");
    expect(html).not.toContain("Use this"); // nothing chosen for the person
  });

  it("asks which it is before asking the shop", () => {
    const shop = { asked: false, label: "UPCitemdb", title: "", problem: null };
    const html = show({ found: [found([candidate("1", ["vinyl"])])], shop, by_title: byTitle });
    expect(html).toContain("Is it one of these?");
    expect(html).not.toContain("Search for");
  });

  it("offers the name search at once when nothing was found and the shop was not asked", () => {
    const shop = { asked: false, label: "UPCitemdb", title: "", problem: null };
    const html = show({ found: [found([])], shop, by_title: byTitle });
    for (const words of ["Not found so far.", "Search for", "Look for its name in a shop list"]) {
      expect(html).toContain(words);
    }
    expect(html).not.toContain("Searched for");
    expect(html).not.toContain("Use this");
  });

  it("keeps the search box when the allowance is used up", () => {
    const problem = { code: "lookup_used_up", message: "Used up for today", seconds: 60 };
    const shop = { asked: true, label: "UPCitemdb", title: "", problem };
    const html = show({ found: [found([])], shop, by_title: byTitle });
    expect(html).toContain("Used up for today");
    expect(html).toContain("Search for");
  });

  it("says plainly that no list has the barcode, with the name search right there", () => {
    const shop = { asked: true, label: "UPCitemdb", title: "", problem: null };
    const html = show({ found: [found([])], shop, by_title: byTitle });
    expect(html).toContain(
      "This barcode is not in the lists BowerShelf can ask. Searching by name works.",
    );
    expect(html).toContain("Search for");
    expect(html).not.toContain("Use this");
  });

  it("says when nothing was found, and when a key is missing", () => {
    expect(show({ found: [found([])] })).toContain(
      "This barcode is not in the lists BowerShelf can ask. Add it by hand: you can search by name there.",
    );
    const problem = { code: "lookup_not_configured", message: "X is not set", seconds: null };
    const html = show({ found: [found([], { problem })] });
    expect(html).toContain("Discogs needs a key");
    expect(html).not.toContain("not in the lists");
  });
});

const quest = { asked: true, label: "UPCitemdb", title: "Invented Quest", problem: null };
const names = [
  { category: "video_game", lookup: "igdb", label: "IGDB" },
  { category: "board_game", lookup: "bgg", label: "BoardGameGeek" },
];
const match = { candidates: [candidate("9", ["video_game"])], more: false };
const none = { candidates: [], more: false };

describe("a scan's answer inside a type", () => {
  let page: ReturnType<typeof drawing>;
  let searched: [string, string][];
  let own: () => Promise<unknown>;
  let onNothing: () => void;

  async function inside(over: Partial<ComponentProps<typeof Result>> = {}) {
    onNothing = vi.fn();
    vi.spyOn(api, "post").mockImplementation(async (_, body) => {
      const { category, text } = body as { category: string; text: string };
      searched.push([category, text]);
      return (category === "video_game" ? await own() : none) as never;
    });
    page = drawing();
    await page.draw(
      createElement(Result, {
        reply: reply({ shop: quest, by_title: names }),
        go: () => {},
        onAgain: () => {},
        type: "video_game",
        onNothing,
        ...over,
      }),
    );
  }

  const start = () => {
    searched = [];
    own = async () => none;
  };
  start();

  afterEach(() => {
    page?.done();
    vi.restoreAllMocks();
    forgetAsked();
    start();
  });

  it("puts another type's match under its name and says where it goes", async () => {
    const go = vi.fn();
    await inside({
      reply: reply({
        found: [found([candidate("1", ["cd"]), candidate("2", ["vinyl"])])],
      }),
      type: "vinyl",
      go,
    });
    const under = page.box.querySelector('section[aria-label="CDs"]')!;
    expect(under.textContent).toContain("Thing 1");
    expect(under.textContent).toContain("Choosing one adds it to CDs, not Vinyl.");
    expect(under.textContent).not.toContain("Thing 2");
    // Its own type's comes first.
    expect(page.text().indexOf("Thing 2")).toBeLessThan(page.text().indexOf("Thing 1"));
    await page.press(under.querySelector("button"));
    expect(go).toHaveBeenCalledWith(expect.objectContaining({ category: "cd", ref: "1" }));
  });

  it("goes wider when the type's own list is empty", async () => {
    await inside();
    expect(onNothing).toHaveBeenCalledTimes(1);
    expect(searched).toEqual([
      ["video_game", "Invented Quest"],
      ["board_game", "Invented Quest"],
    ]);
  });

  it.each([
    ["lookup_not_configured", new ApiError(503, "lookup_not_configured", "No key"), "needs a key"],
    ["lookup_busy", new ApiError(503, "lookup_busy", "Busy now"), "Busy now"],
    ["no answer", new ApiError(0, "offline", "Could not reach"), "Could not reach"],
  ])("goes wider when the type's own list has a problem: %s", async (_, error, words) => {
    own = async () => {
      throw error;
    };
    await inside();
    expect(onNothing).toHaveBeenCalledTimes(1);
    expect(searched.map(([category]) => category)).toEqual(["video_game", "board_game"]);
    expect(page.text()).toContain(words);
  });

  it("does not go wider when the type's own list has a match", async () => {
    own = async () => match;
    await inside();
    expect(onNothing).not.toHaveBeenCalled();
    expect(searched).toHaveLength(1);
  });

  it("leaves a list the person searched alone when going wider", async () => {
    let finish: (value: unknown) => void = () => {};
    own = () => new Promise((done) => (finish = done));
    await inside();
    const board = [...page.box.querySelectorAll("button")].find(
      (button) => button.textContent === "Board games",
    );
    await page.press(board);
    await act(async () => finish(none));
    expect(onNothing).toHaveBeenCalledTimes(1);
    expect(searched.filter(([category]) => category === "board_game")).toHaveLength(1);
  });

  it("shows the wider matches under their own type", async () => {
    own = async () => match;
    const wider = { found: [found([candidate("5", ["cd"])])], onRetry: () => {} };
    await inside({ wider });
    const under = page.box.querySelector('section[aria-label="CDs"]')!;
    expect(under.textContent).toContain("Thing 5");
    expect(under.textContent).toContain("Choosing one adds it to CDs, not Video games.");
  });

  it("offers to look in the other lists again when that fails", async () => {
    const onRetry = vi.fn();
    own = async () => match;
    await inside({ wider: { problem: "Could not reach BowerShelf", onRetry } });
    const again = [...page.box.querySelectorAll("button")].find(
      (button) => button.textContent === "Look in the other lists",
    );
    expect(page.text()).toContain("Could not reach BowerShelf");
    await page.press(again);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
