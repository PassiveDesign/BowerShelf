import { describe, expect, it } from "vitest";

import type { TitleRecord, Copy } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { unknownModule } from "../src/categories/unknown";
import { copyDraft, copyValues, newId, titleDraft, titleValues } from "../src/forms/drafts";
import { errorFor, unplaced } from "../src/forms/errors";
import { changes } from "../src/forms/model";

const vinyl = moduleFor("vinyl")!;

const title: TitleRecord = {
  id: "t",
  category: "vinyl",
  name: "Album",
  year: 1973,
  barcodes: ["0036000291452"],
  details: {
    artists: ["One", "Two"],
    discs: 1,
    track_list: [{ position: "A1", title: "Song" }],
    future_field: { kept: true },
  },
  cover_photo_id: null,
  version: 3,
  created_at: "",
  updated_at: "",
  deleted_at: null,
};

const saved = titleValues(vinyl, titleDraft(vinyl, title));
const edit = (change: (draft: ReturnType<typeof titleDraft>) => void) => {
  const draft = titleDraft(vinyl, title);
  change(draft);
  return changes(saved, titleValues(vinyl, draft));
};

describe("changes", () => {
  it("is empty when nothing was touched", () => {
    expect(changes(saved, titleValues(vinyl, titleDraft(vinyl, title)))).toEqual({});
  });

  it("holds only what the person changed", () => {
    expect(edit((draft) => (draft.name = "New name "))).toEqual({ name: "New name" });
    expect(edit((draft) => (draft.details.label = "Label"))).toEqual({
      details: { label: "Label" },
    });
  });

  it("sends null for what was cleared and never an unknown field", () => {
    const cleared = edit((draft) => {
      draft.year = "";
      draft.barcodes = "";
      draft.details.artists = "";
      draft.details.track_list = [];
    });
    expect(cleared).toEqual({
      year: null,
      barcodes: [],
      details: { artists: null, track_list: null },
    });
  });

  it("sends a number that is not one as typed, for the server to refuse", () => {
    expect(edit((draft) => (draft.details.discs = "two"))).toEqual({ details: { discs: "two" } });
  });

  it("leaves a copy's details alone in a category it does not know", () => {
    const module = unknownModule("zz");
    const copy = {
      owner: "shared",
      quantity: 1,
      location_id: null,
      price_cents: null,
      currency: null,
      purchase_date: null,
      bought_from: null,
      notes: null,
      details: { secret_grade: "A" },
    } as unknown as Copy;
    const before = copyValues(module, copyDraft(module, "shared", "AUD", copy))!;
    const draft = copyDraft(module, "shared", "AUD", copy);
    draft.notes = "Seen";
    expect(changes(before, copyValues(module, draft)!)).toEqual({ notes: "Seen" });
  });

  it("refuses a price that is not an amount", () => {
    const draft = copyDraft(vinyl, "shared", "AUD");
    draft.price = "cheap";
    expect(copyValues(vinyl, draft)).toBeNull();
  });

  it("makes version 4 ids", () => {
    expect(newId()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });

  it("places server errors beside their fields", () => {
    const errors = [
      { field: "copies.0.notes", message: "Too long" },
      { field: "colour", message: "Bad" },
    ];
    expect(errorFor(errors, "notes")).toBe("Too long");
    expect(unplaced(errors, ["notes"])).toBe("colour: Bad");
  });
});
