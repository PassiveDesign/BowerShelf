// The import screen: what is ticked to begin with, and what is sent.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ImportPreview } from "../src/api/types";
import { confirmation, defaultTicks, Preview } from "../src/screens/Import";

const row = (line: number) => ({ line, name: `Card ${line}`, detail: "ABC 1" });
const added = (line: number, similar: boolean) => ({
  ...row(line),
  quantity: 1,
  price_cents: 150,
  have: 0,
  similar,
});

const preview: ImportPreview = {
  digest: "d1",
  currency: "AUD",
  counts: {
    rows: 6,
    cards: 6,
    titles: 4,
    new: 2,
    same: 0,
    changed: 1,
    removed: 1,
    missing: 1,
    unmatched: 1,
  },
  new: [added(1, false), added(2, true)],
  changed: [{ ...row(3), from: 1, to: 4 }],
  removed: [{ ...row(4), quantity: 2 }],
  missing: [{ name: "Gone", detail: "ABC 9", quantity: 1 }],
  unmatched: [{ ...row(5), reason: "There is no card with that number in that set" }],
  unmatched_csv: "Count,Reason\r\n",
  earlier: [{ owner: "shared", at: "2026-01-01T00:00:00Z" }],
};

const asked = {
  category: "c",
  importer: "i",
  text: "file",
  owner: "shared",
  currency: "NZD",
};

describe("the import screen", () => {
  it("ticks new rows only, and not an edited price", () => {
    const ticks = defaultTicks(preview);
    expect([...ticks.add]).toEqual([1]);
    expect([...ticks.change]).toEqual([]);
  });

  it("sends the file again with the digest and only what is ticked", () => {
    const ticks = { add: new Set([4, 1]), change: new Set([3]) };
    expect(confirmation(asked, preview, ticks, "")).toEqual({
      ...asked,
      location_id: null,
      digest: "d1",
      add: [1, 4],
      change: [3],
    });
    expect(confirmation(asked, preview, ticks, "place").location_id).toBe("place");
  });

  it("shows every kind of row and the warning", () => {
    const html = renderToString(
      createElement(Preview, {
        preview,
        ticks: defaultTicks(preview),
        onTicks: () => {},
        users: [],
      }),
    );
    expect(html.match(/checked=""/g)).toHaveLength(1);
    for (const words of [
      "Nothing is deleted",
      "Download as CSV",
      "There is no card with that number in that set",
      "already imported for",
      "at another price",
      "Deleted here",
    ]) {
      expect(html).toContain(words);
    }
  });

  it("starts a long list with its first hundred rows", () => {
    const many = { ...preview, new: Array.from({ length: 150 }, (_, i) => added(i + 10, false)) };
    const html = renderToString(
      createElement(Preview, {
        preview: many,
        ticks: defaultTicks(many),
        onTicks: () => {},
        users: [],
      }),
    );
    expect(html).toContain("Card 109");
    expect(html).not.toContain("Card 110<");
    expect(html).toMatch(/Show all (<!-- -->)?150/);
  });
});
