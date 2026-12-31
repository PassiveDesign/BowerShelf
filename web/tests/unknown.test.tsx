// Hard problem 2: what this app does not know is shown, and is never sent back.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ListItem } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { unknownModule } from "../src/categories/unknown";
import { titleDraft, titleValues } from "../src/forms/drafts";
import { changes } from "../src/forms/model";
import { ListRow } from "../src/parts/ListRow";
import { TitleFacts } from "../src/parts/TitleFacts";

const item: ListItem = {
  id: "t",
  category: "comics",
  name: "Issue One",
  year: 1990,
  barcodes: [],
  details: { issue_number: "1", creators: ["A", "B"], extra: { deep: 1 } },
  cover_photo_id: null,
  version: 1,
  created_at: "",
  updated_at: "",
  deleted_at: null,
  summary: {
    copies: 1,
    quantity: 1,
    owners: ["shared"],
    location_ids: [],
    lowest_price: null,
    wanted_by: [],
    last_played: null,
    ratings: [],
    statuses: [],
    cover: null,
  },
};

describe("an unknown category", () => {
  it("has no module", () => {
    expect(moduleFor("comics")).toBeUndefined();
  });

  it("shows name, owner and every detail under its raw name", () => {
    const row = renderToString(
      createElement(ListRow, { item, module: undefined, label: "Comics", users: [] }),
    );
    expect(row).toContain("Issue One");
    expect(row).toContain("Shared");
    const facts = renderToString(
      createElement(TitleFacts, { title: item, module: undefined, label: "Comics" }),
    );
    for (const text of ["issue_number", "creators", "A, B", "extra", "1990"]) {
      expect(facts).toContain(text);
    }
  });

  it("edits core fields only", () => {
    const module = unknownModule("comics");
    const draft = titleDraft(module, item);
    const saved = titleValues(module, draft);
    expect(changes(saved, titleValues(module, { ...draft, name: "Renamed" }))).toEqual({
      name: "Renamed",
    });
  });

  it("shows an unknown field of a known category as another detail", () => {
    const known = { ...item, category: "vinyl", details: { label: "L", future_field: "soon" } };
    const facts = renderToString(
      createElement(TitleFacts, { title: known, module: moduleFor("vinyl"), label: "Vinyl" }),
    );
    expect(facts).toContain("Other details");
    expect(facts).toContain("future_field");
    expect(facts).toContain("soon");
  });
});
