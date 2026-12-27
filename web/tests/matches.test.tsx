// Pressings side by side: what is shown, what is folded, and that nothing is chosen.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { Candidate, Code, Comparison } from "../src/api/types";
import type { Loaded } from "../src/parts/codes";
import { MatchList } from "../src/parts/Matches";

const candidate = (ref: string): Candidate => ({
  ref,
  name: `Album ${ref}`,
  detail: "",
  link: `https://example.test/${ref}`,
  image: null,
});
const held = (ref: string, codes: Code[] = [], over: Partial<Comparison> = {}): Comparison => ({
  ref,
  year: null,
  date: "",
  country: "Nowhere",
  format: "Vinyl, LP",
  companies: [],
  codes,
  notes: "",
  ...over,
});
const code = (text: string, where = ""): Code => ({ text, where, kind: "Matrix / Runout" });

function show(refs: string[], loaded: Record<string, Loaded>, typed = "", over = {}) {
  const onUse = vi.fn();
  const onShow = vi.fn();
  const html = renderToString(
    createElement(MatchList, {
      reply: { candidates: refs.map(candidate), more: false },
      credit: "Data provided by Example.",
      loaded,
      typed,
      running: [],
      waiting: 0,
      gaveUp: false,
      onType: () => {},
      onShow,
      onRest: () => {},
      onUse,
      ...over,
    }),
  ).replaceAll("<!-- -->", "");
  return { html, onUse, onShow };
}

const refs = (number: number) => Array.from({ length: number }, (_, place) => `${place + 1}`);

describe("matches", () => {
  it("says a year is not given", () => {
    const { html } = show(["1", "2"], {
      1: held("1", [], { companies: [["Pressed By", "Plant One"]] }),
      2: held("2", [], { date: "1987-05-01" }),
    });
    expect(html).toContain("Year not given · Nowhere · Vinyl, LP");
    expect(html).toContain("1987-05-01 · Nowhere");
    expect(html).toContain("Pressed By: Plant One");
    expect(html).toContain("No code listed");
    expect(html).toContain("Details for 2 of 2");
  });

  it("waits for a press above twelve", () => {
    const { html, onShow } = show(refs(13), {});
    expect(html.match(/>Show details</g)).toHaveLength(13);
    expect(html).not.toContain("Details for");
    expect(html).not.toContain("etched near");
    expect(onShow).not.toHaveBeenCalled();
    expect(show(refs(12), {}).html).not.toContain("Show details");
  });

  it("shows the vendor's words as words", () => {
    const { html } = show(["1"], {
      1: held("1", [code("<script>x</script>")], {
        notes: '<a href="https://example.test">link</a>',
      }),
    });
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script>");
    expect(html).not.toContain('<a href="https://example.test">link');
  });

  it("folds six variants a side and long notes", () => {
    const codes = ["A", "B"].flatMap((side) =>
      refs(6).map((variant) => code(`INV-${side}${variant}`, `Side ${side}`)),
    );
    const { html } = show(["1"], { 1: held("1", codes, { notes: "word ".repeat(60) }) });
    expect(html).toContain("<summary>12 runout and matrix codes</summary>");
    expect(html).toContain("<summary>Notes</summary>");
    expect(html).not.toContain("<details open");
  });

  it("moves what matches to the top, marks it and chooses nothing", () => {
    const loaded = {
      1: held("1", [code("INV-2002-A")]),
      2: held("2", []),
      3: held("3", [code("INV-1001-A")]),
    };
    const { html, onUse } = show(["1", "2", "3"], loaded, "1001");
    expect(html).toContain("<mark>INV-1001-A</mark>");
    const order = ["Matches what you typed", "Album 3", "No code listed", "Album 2", "Other"];
    const places = order.map((words) => html.indexOf(words));
    expect(places).toEqual([...places].sort((a, b) => a - b));
    expect(places[0]).toBeGreaterThanOrEqual(0);
    expect(html.indexOf("Album 1")).toBeGreaterThan(html.indexOf("Other matches"));
    // One is left, and it is still the person who presses.
    expect(html.match(/>Use this</g)).toHaveLength(3);
    expect(onUse).not.toHaveBeenCalled();
  });

  it("says when none match, so far or at all", () => {
    const some = { 1: held("1", [code("INV-1")]) };
    expect(show(["1", "2"], some, "zz", { running: ["2"] }).html).toContain("None so far");
    expect(show(["1"], some, "zz").html).toContain("None of these list that code");
  });

  it("offers to try a failed one again, and to load the rest", () => {
    const { html } = show(["1", "2"], { 1: { problem: "Odd reply" } }, "", { gaveUp: true });
    for (const words of ["Odd reply", "Try again", "Load the rest"]) {
      expect(html).toContain(words);
    }
  });
});
