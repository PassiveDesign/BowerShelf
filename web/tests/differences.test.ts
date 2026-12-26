// What a vendor says beside what is held: empty is offered freely, typed only when seen.
import { describe, expect, it } from "vitest";

import type { Draft } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { applied, changesFrom, differences } from "../src/forms/differences";
import { titleDraft, titleValues } from "../src/forms/drafts";

const module = moduleFor("vinyl")!;
const theirs: Draft = {
  name: "Album One",
  year: 1987,
  barcodes: ["4006381333931", "0036000291452"],
  details: {
    label: "Label One",
    artists: ["Artist One"],
    country: "",
    track_list: [{ position: "A1", title: "Track One" }],
    discogs_id: 1,
  },
};

const form = (typed: Partial<ReturnType<typeof titleDraft>> = {}) => ({
  ...titleDraft(module),
  ...typed,
});

describe("differences", () => {
  it("offers everything to an empty form as safe to take", () => {
    const found = differences(module, titleValues(module, form()), theirs);
    expect(found.map((item) => item.field)).toEqual([
      "name",
      "year",
      "barcodes",
      "details.artists",
      "details.label",
      "details.track_list",
      "details.discogs_id",
    ]);
    expect(found.every((item) => item.empty)).toBe(true);
  });

  it("marks what was typed, and leaves out what is the same or missing", () => {
    const draft = form({ name: "Album One", barcodes: "036000291452" });
    draft.details.label = "My Label";
    draft.details.country = "Nowhere";
    const found = differences(module, titleValues(module, draft), theirs);
    const label = found.find((item) => item.field === "details.label")!;
    expect([label.yours, label.theirs, label.empty]).toEqual(["My Label", "Label One", false]);
    expect(found.map((item) => item.field)).not.toContain("name");
    // The vendor has no country, so yours is never offered for replacing.
    expect(found.map((item) => item.field)).not.toContain("details.country");
    const codes = found.find((item) => item.field === "barcodes")!;
    expect(codes.theirs).toEqual(["036000291452", "4006381333931"]);
    expect(codes.empty).toBe(false);
  });

  it("puts only the chosen values into the form and the save", () => {
    const draft = form({ name: "Typed" });
    const found = differences(module, titleValues(module, draft), theirs);
    const chosen = found.filter((item) => item.empty);
    const filled = applied(module, draft, chosen);
    expect(filled.name).toBe("Typed");
    expect(filled.year).toBe("1987");
    expect(filled.details.artists).toBe("Artist One");
    expect(filled.details.track_list).toEqual([
      { position: "A1", title: "Track One", duration: "" },
    ]);
    expect(changesFrom(chosen)).toEqual({
      year: 1987,
      barcodes: theirs.barcodes,
      details: {
        artists: ["Artist One"],
        label: "Label One",
        track_list: [{ position: "A1", title: "Track One" }],
        discogs_id: 1,
      },
    });
  });
});
