// What a scan's answer shows. Nothing is chosen for the person.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { Candidate, ScanFound, ScanReply } from "../src/api/types";
import { Result } from "../src/scan/Result";

vi.mock("../src/session", () => ({
  useSession: () => ({
    categories: [
      { key: "vinyl", label: "Vinyl", lookups: [{ key: "discogs" }] },
      { key: "magic", label: "MTG", lookups: [{ key: "scryfall" }] },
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
