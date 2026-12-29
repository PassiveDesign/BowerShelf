// "Needs details": candidates are offered and none is chosen; a busy service stops the run.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/api/client";
import type { Candidate, LookupTrouble, Scan, ScanReply } from "../src/api/types";
import { addAddress, lookUpInTurn, ScanItem, type Asked } from "../src/screens/Needs";

vi.mock("../src/session", () => ({
  useSession: () => ({
    users: [{ id: "u1", display_name: "First" }],
    categories: [{ key: "vinyl", label: "Vinyl", lookups: [] }],
  }),
}));

const scan: Scan = {
  id: "s1",
  user_id: "u1",
  code: "0036000291452",
  owner: "shared",
  note: "Blue sleeve",
  title_id: null,
  version: 1,
  created_at: "",
  updated_at: "",
  deleted_at: null,
};
const candidate = (ref: string): Candidate => ({
  ref,
  name: `Album ${ref}`,
  detail: "",
  link: `https://example.test/${ref}`,
  image: null,
  categories: ["vinyl"],
});
const answer = (refs: string[], problem: LookupTrouble | null = null): ScanReply => ({
  code: scan.code,
  remembered: [],
  found: [
    {
      lookup: "discogs",
      label: "Discogs",
      categories: ["vinyl"],
      candidates: refs.map(candidate),
      more: false,
      problem,
    },
  ],
  shop: null,
  by_title: [],
});

describe("a saved barcode", () => {
  it.each([
    ["two candidates", ["1", "2"]],
    ["one candidate", ["1"]],
  ])("shows %s and chooses none", (_, refs) => {
    const onAddCopy = vi.fn();
    const html = renderToString(
      createElement(ScanItem, {
        scan,
        asked: { reply: answer(refs) },
        owned: [],
        online: true,
        onLookUp: () => {},
        onAgain: () => {},
        onAddCopy,
        onDismiss: () => {},
      }),
    ).replaceAll("<!-- -->", "");
    expect(html.match(/>Use this</g)).toHaveLength(refs.length);
    for (const words of ["0036000291452", "For Shared", "saved by First", "Blue sleeve"]) {
      expect(html).toContain(words);
    }
    expect(onAddCopy).not.toHaveBeenCalled();
  });

  it("fills the form from what was saved", () => {
    const address = new URL(addAddress(scan, { category: "vinyl" }).to, "http://local");
    expect(address.pathname).toBe("/t/vinyl/add");
    expect(Object.fromEntries(address.searchParams)).toEqual({
      barcode: scan.code,
      owner: "shared",
      note: "Blue sleeve",
      scan: "s1",
    });
  });

  it("shows the type of an owned title", () => {
    const html = renderToString(
      createElement(ScanItem, {
        scan,
        owned: [{ id: "t", name: "Blue Hour", category: "vinyl" }],
        online: false,
        onLookUp: () => {},
        onAgain: () => {},
        onAddCopy: () => {},
        onDismiss: () => {},
      }),
    ).replaceAll("<!-- -->", "");
    expect(html).toContain("Now in the collection, in Vinyl:");
  });

  it("asks for the type of a saved barcode nobody claims", () => {
    const html = renderToString(
      createElement(ScanItem, {
        scan,
        owned: [],
        online: false,
        onLookUp: () => {},
        onAgain: () => {},
        onAddCopy: () => {},
        onDismiss: () => {},
      }),
    );
    expect(html).toContain('href="/add?barcode=0036000291452&amp;');
    expect(html).not.toContain("/t/vinyl/add");
  });

  const scans = ["a", "b", "c"].map((id) => ({ id, code: id }));
  const shown = (asked: Asked) =>
    renderToString(
      createElement(ScanItem, {
        scan,
        asked,
        owned: [],
        online: true,
        onLookUp: () => {},
        onAgain: () => {},
        onAddCopy: () => {},
        onDismiss: () => {},
      }),
    ).replaceAll("<!-- -->", "");

  it("stops the run at a busy service, and can be asked again", async () => {
    const problem = { code: "lookup_busy", message: "Not now", seconds: 30 };
    const ask = vi.fn(async (barcode: string) => answer([], barcode === "b" ? problem : null));
    const reported: [string, Asked][] = [];
    const sentence = await lookUpInTurn(scans, ask, (id, asked) => reported.push([id, asked]));
    expect(sentence).toBe("Discogs: Not now");
    expect(reported.map(([id]) => id)).toEqual(["a", "b"]);
    expect(ask).toHaveBeenCalledTimes(2);
    expect(shown(reported[1]![1])).toContain(">Look up<");
    expect(shown(reported[0]![1])).not.toContain(">Look up<");
  });

  const byTitle = [{ category: "vinyl", lookup: "discogs", label: "Discogs" }];
  it.each([
    ["lookup_not_configured", false, "Is it one of these?"],
    ["lookup_used_up", true, 'type="search"'],
  ])("goes on after %s, and keeps what was said", async (code, asked, offered) => {
    const problem = { code, message: "Not now", seconds: null };
    const shop = { asked, label: "UPCitemdb", title: "", problem: asked ? problem : null };
    const ask = vi.fn(async () => ({
      ...answer([], asked ? null : problem),
      shop,
      by_title: byTitle,
    }));
    const reported: Asked[] = [];
    expect(await lookUpInTurn(scans, ask, (_, said) => reported.push(said))).toBe("");
    expect(ask).toHaveBeenCalledTimes(3);
    expect(reported).toHaveLength(3);
    expect(shown(reported[0]!)).toContain(offered);
  });

  it("ends at no answer, with nothing said, and hands back what was not asked", async () => {
    const ask = async (barcode: string) => {
      if (barcode === "b") throw new ApiError(0, "offline", "Could not reach BowerShelf");
      return answer([]);
    };
    const reported: string[] = [];
    const missed: string[] = [];
    const scans = ["a", "b", "c"].map((id) => ({ id, code: id }));
    const report = (id: string) => reported.push(id);
    expect(await lookUpInTurn(scans, ask, report, (ids) => missed.push(...ids))).toBe("");
    expect([reported, missed]).toEqual([["a"], ["b", "c"]]);
  });

  it("goes on after any other failure", async () => {
    const ask = async (barcode: string) => {
      if (barcode === "a") throw new ApiError(502, "lookup_failed", "Odd reply");
      return answer([]);
    };
    const reported: Asked[] = [];
    const scans = ["a", "b"].map((id) => ({ id, code: id }));
    expect(await lookUpInTurn(scans, ask, (_, asked) => reported.push(asked))).toBe("");
    expect(reported.map((asked) => ("problem" in asked ? asked.problem : "ok"))).toEqual([
      "Odd reply",
      "ok",
    ]);
  });
});
