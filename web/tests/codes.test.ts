// What is typed from the record, against what the vendor lists.
import { describe, expect, it } from "vitest";

import type { Candidate, Code, Comparison } from "../src/api/types";
import { fold, matching, sorted, type Loaded } from "../src/parts/codes";

const code = (text: string): Code => ({ text, where: "", kind: "Matrix / Runout" });
const held = (...codes: string[]): Comparison => ({
  ref: "",
  year: null,
  date: "",
  country: "",
  format: "",
  companies: [],
  codes: codes.map(code),
  notes: "",
});
const candidate = (ref: string): Candidate => ({
  ref,
  name: ref,
  detail: "",
  link: "",
  image: null,
});

describe("comparing codes", () => {
  it.each([
    "inv-1001-a",
    "INV 1001 A",
    "inv.1001/a",
    "1001a",
    "INV1001",
  ])("finds INV-1001-A by %s", (typed) => {
    expect(matching([code("INV-1001-A")], typed)).toHaveLength(1);
  });

  it("takes M and U for circled letters, with or without brackets", () => {
    expect(fold("\u24c2 INV (M) \u24ca")).toBe("minvmu");
    expect(matching([code("\u24c2 INV-1")], "m inv")).toHaveLength(1);
    expect(matching([code("(M) INV-1")], "M INV")).toHaveLength(1);
    expect(matching([code("\u24ca INV-1")], "uinv")).toHaveLength(1);
  });

  it("is not narrowed by one character", () => {
    expect(matching([code("INV-1001-A")], "1")).toEqual([]);
    expect(matching([code("INV-1001-A")], " - ")).toEqual([]);
  });

  it("groups the candidates and keeps their order", () => {
    const loaded: Record<string, Loaded> = {
      1: held("INV-1001-A"),
      2: held("INV-2002-A"),
      3: held(),
      4: { problem: "Odd reply" },
      6: held("INV 1001 A"),
    };
    const refs = ["1", "2", "3", "4", "5", "6"];
    const groups = sorted(refs.map(candidate), loaded, "1001a");
    const names = Object.fromEntries(
      Object.entries(groups).map(([name, items]) => [name, (items as Candidate[]).map((item) => item.ref)]),
    );
    // The same code on two releases puts both on top.
    expect(names).toEqual({
      matching: ["1", "6"],
      loading: ["5"],
      none: ["3"],
      failed: ["4"],
      others: ["2"],
    });
  });
});
