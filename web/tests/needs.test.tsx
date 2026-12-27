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
    categories: [{ key: "vinyl", lookups: [] }],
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
    const address = new URL(addAddress(scan, { category: "vinyl" }), "http://local");
    expect(Object.fromEntries(address.searchParams)).toEqual({
      category: "vinyl",
      barcode: scan.code,
      owner: "shared",
      note: "Blue sleeve",
      scan: "s1",
    });
  });

  it.each(["lookup_busy", "lookup_not_configured", "lookup_used_up"])(
    "stops the run at %s",
    async (code) => {
      const ask = vi.fn(async (barcode: string) =>
        answer([], barcode === "b" ? { code, message: "Not now", seconds: null } : null),
      );
      const reported: string[] = [];
      const scans = ["a", "b", "c"].map((id) => ({ id, code: id }));
      expect(await lookUpInTurn(scans, ask, (id) => reported.push(id))).toBe("Discogs: Not now");
      expect(reported).toEqual(["a"]);
      expect(ask).toHaveBeenCalledTimes(2);
    },
  );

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
