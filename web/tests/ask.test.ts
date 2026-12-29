// One question to the server for one code, and where to add it by hand.
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ByTitle, CategoryInfo, ScanReply, ShopAnswer } from "../src/api/types";
import { addByHand, askScan, byHand, firstLists, forgetAsked, searchOnce } from "../src/scan/ask";

const CODE = "9780261103573";
const reply = (over: Partial<ScanReply> = {}): ScanReply => ({
  code: CODE,
  remembered: [],
  found: [],
  shop: null,
  by_title: [],
  ...over,
});

function server(...replies: (ScanReply | "lost")[]) {
  const asked = vi.fn(async () => {
    const next = replies.length > 1 ? replies.shift()! : replies[0]!;
    if (next === "lost") throw new TypeError("no network");
    return new Response(JSON.stringify(next), { status: 200 });
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

afterEach(() => {
  vi.unstubAllGlobals();
  forgetAsked();
});

describe("asking about a code", () => {
  it("asks once for two draws, and again when told to", async () => {
    const asked = server(reply());
    await Promise.all([askScan(CODE), askScan(CODE)]);
    await askScan(CODE);
    expect(asked).toHaveBeenCalledTimes(1);
    await askScan(CODE, { again: true });
    expect(asked).toHaveBeenCalledTimes(2);
  });

  it("does not keep a failure or a service's trouble", async () => {
    const problem = { code: "lookup_busy", message: "Busy", seconds: 30 };
    const found = {
      lookup: "a",
      label: "A",
      categories: ["vinyl"],
      candidates: [],
      more: false,
      problem,
    };
    const asked = server("lost", reply({ found: [found] }), reply());
    await expect(askScan(CODE)).rejects.toThrow();
    await askScan(CODE);
    await askScan(CODE);
    await askScan(CODE);
    expect(asked).toHaveBeenCalledTimes(3);
  });

  it("adds by hand to the category that claims the prefix", () => {
    const category = (key: string, scans: string[] | null) =>
      ({ key, lookups: [{ key: "a", scans }] }) as unknown as CategoryInfo;
    const categories = [category("magic", null), category("vinyl", ["978"])];
    expect(byHand(CODE, categories)).toBe("vinyl");
    expect(byHand("4006381333931", categories)).toBeUndefined(); // never the first
    expect(byHand(CODE, [category("magic", null)])).toBeUndefined();
  });
});

describe("adding by hand", () => {
  const category = (key: string, label: string, scans: string[]) =>
    ({ key, label, lookups: [{ key: "a", scans }] }) as unknown as CategoryInfo;
  const categories = [category("vinyl", "Vinyl", []), category("book", "Books", ["978"])];

  it("a book's number still goes to books", () => {
    expect(addByHand(CODE, categories, "vinyl", { barcode: CODE })).toEqual({
      to: `/t/book/add?barcode=${CODE}`,
      words: "Add by hand to Books",
    });
  });

  it("asks which type it is when nothing says", () => {
    const fields = { barcode: "4006381333931" };
    expect(addByHand(fields.barcode, categories, undefined, fields).to).toBe(
      `/add?barcode=${fields.barcode}`,
    );
    expect(addByHand(fields.barcode, categories, "vinyl", fields).to).toBe(
      `/t/vinyl/choose?barcode=${fields.barcode}`,
    );
  });
});

describe("a scan from a type", () => {
  const video: ByTitle = { category: "video_game", lookup: "igdb", label: "IGDB" };
  const board: ByTitle = { category: "board_game", lookup: "bgg", label: "BoardGameGeek" };
  const shop = (categories: string[]): ShopAnswer => ({
    asked: true,
    label: "UPCitemdb",
    title: "Invented Quest",
    problem: null,
    categories,
  });

  it("a type is part of the question", async () => {
    const asked = server(reply());
    await askScan(CODE);
    await askScan(CODE, { type: "vinyl" });
    await askScan(CODE, { type: "vinyl" });
    expect(asked).toHaveBeenCalledTimes(2);
    const bodies = asked.mock.calls.map((call) =>
      JSON.parse(String((call as unknown as [string, RequestInit])[1].body)),
    );
    expect(bodies.map((body) => body.category)).toEqual([undefined, "vinyl"]);
  });

  it("the type's own list is searched first", () => {
    const lists = [video, board];
    expect(firstLists(shop([]), lists, undefined, "video_game")).toEqual([video]);
    expect(firstLists(shop(["video_game"]), lists, undefined, "video_game")).toEqual([video]);
    expect(firstLists(shop(["board_game"]), lists, undefined, "video_game")).toEqual([board]);
    expect(firstLists(shop([]), lists, undefined, "vinyl")).toEqual(lists);
    expect(firstLists(shop([]), lists, "board_game", "video_game")).toEqual([board]);
  });

  it("going wider keeps earlier searches", async () => {
    const found = JSON.stringify({ candidates: [], more: false });
    const searches = vi.fn(async () => new Response(found, { status: 200 }));
    vi.stubGlobal("fetch", searches);
    await searchOnce(CODE, video, "Quest");
    server(reply());
    await askScan(CODE, { shop: false, keep: true });
    vi.stubGlobal("fetch", searches);
    await searchOnce(CODE, video, "Quest");
    expect(searches).toHaveBeenCalledTimes(1);
  });
});

const video: ByTitle = { category: "video_game", lookup: "igdb", label: "IGDB" };
const board: ByTitle = { category: "board_game", lookup: "bgg", label: "BoardGameGeek" };
const shop = (over: Partial<ShopAnswer> = {}): ShopAnswer => ({
  asked: true,
  label: "UPCitemdb",
  title: "Invented Quest",
  problem: null,
  categories: [],
  ...over,
});

describe("which lists are searched without a press", () => {
  it.each([
    [["video_game"], [video]],
    [["board_game"], [board]],
    [["video_game", "board_game"], [video, board]],
    [[], [video, board]],
    [["book"], [video, board]],
    [undefined, [video, board]],
  ])("is what the shop's category %j names", (categories, lists) => {
    expect(firstLists(shop({ categories }), [video, board])).toEqual(lists);
  });

  it("is none without a title, and only the one the person said", () => {
    expect(firstLists(shop({ title: "" }), [video, board])).toEqual([]);
    expect(firstLists(shop(), [video, board], "board_game")).toEqual([board]);
  });
});

describe("a name search for a code", () => {
  const found = JSON.stringify({ candidates: [], more: false });
  const busy = JSON.stringify({ detail: { code: "lookup_busy", message: "Busy", errors: [] } });

  it("asks once for two draws, and again for other words or a new look-up", async () => {
    const asked = vi.fn(async () => new Response(found, { status: 200 }));
    vi.stubGlobal("fetch", asked);
    await Promise.all([searchOnce(CODE, video, "Quest"), searchOnce(CODE, video, "Quest")]);
    await searchOnce(CODE, video, "Quest");
    expect(asked).toHaveBeenCalledTimes(1);
    await searchOnce(CODE, board, "Quest");
    await searchOnce(CODE, video, "Towers");
    expect(asked).toHaveBeenCalledTimes(3);
    server(reply());
    await askScan(CODE, { again: true });
    vi.stubGlobal("fetch", asked);
    await searchOnce(CODE, video, "Quest");
    expect(asked).toHaveBeenCalledTimes(4);
  });

  it("asks again after a new answer about the code", async () => {
    const problem = { code: "lookup_busy", message: "Busy", seconds: 30 };
    const busyShop: ShopAnswer = { asked: true, label: "UPCitemdb", title: "", problem };
    server(reply({ shop: busyShop })); // trouble, so the answer is not kept
    await askScan(CODE);
    const asked = vi.fn(async () => new Response(found, { status: 200 }));
    vi.stubGlobal("fetch", asked);
    await searchOnce(CODE, video, "Quest");
    server(reply());
    await askScan(CODE);
    vi.stubGlobal("fetch", asked);
    await searchOnce(CODE, video, "Quest");
    expect(asked).toHaveBeenCalledTimes(2);
  });

  it("keeps a service's refusal", async () => {
    const asked = vi.fn(async () => new Response(busy, { status: 503 }));
    vi.stubGlobal("fetch", asked);
    await expect(searchOnce(CODE, video, "Quest")).rejects.toThrow("Busy");
    await expect(searchOnce(CODE, video, "Quest")).rejects.toThrow("Busy");
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it("does not keep no answer at all", async () => {
    const asked = vi.fn(async () => {
      throw new TypeError("no network");
    });
    vi.stubGlobal("fetch", asked);
    await expect(searchOnce(CODE, video, "Quest")).rejects.toThrow();
    const before = asked.mock.calls.length;
    await expect(searchOnce(CODE, video, "Quest")).rejects.toThrow();
    expect(asked.mock.calls.length).toBeGreaterThan(before);
  });
});
