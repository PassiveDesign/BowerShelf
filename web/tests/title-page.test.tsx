// @vitest-environment jsdom
// Hard problem 2 on the title page: an unknown detail is shown, on the title and on each copy.
import { act, createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { Copy, Title } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { copyDraft, copyValues } from "../src/forms/drafts";
import { changes } from "../src/forms/model";
import { TitlePage } from "../src/screens/TitlePage";
import { drawing } from "./drawn";

const record = { version: 1, created_at: "", updated_at: "", deleted_at: null };

const copy: Copy = {
  ...record,
  id: "c",
  title_id: "t",
  owner: "shared",
  location_id: null,
  quantity: 1,
  price_cents: null,
  currency: null,
  purchase_date: null,
  bought_from: null,
  notes: null,
  details: { media_condition: "NM", matrix_runout: "INV-1001-A", future_copy_field: "COPYVALUE" },
};

const title: Title = {
  ...record,
  id: "t",
  category: "vinyl",
  name: "Blue Hour",
  year: null,
  barcodes: [],
  details: { future_title_field: "TITLEVALUE" },
  cover_photo_id: null,
  cover: null,
  copies: [copy],
  photos: [],
  wishlist: [],
  plays: [],
  ratings: [],
  statuses: [],
  playtimes: [],
};

vi.mock("../src/api/load", () => ({
  useLoad: () => ({ data: title, error: undefined, reload: () => {} }),
}));
vi.mock("../src/parts/useUndo", () => ({ useUndo: () => ({ remove: async () => {} }) }));
vi.mock("../src/session", () => ({
  useSession: () => ({
    user: { id: "u" },
    users: [],
    locations: [],
    categories: [],
    settings: { currency: "AUD" },
  }),
}));

describe("the title page of a known category", () => {
  it("shows unknown title and copy details as other details", () => {
    const page = renderToString(createElement(TitlePage, { id: "t" }));
    for (const text of ["future_title_field", "TITLEVALUE", "future_copy_field", "COPYVALUE"]) {
      expect(page).toContain(text);
    }
    expect(page.match(/Other details/g)).toHaveLength(2);
    // A known field is not listed again under its stored name.
    expect(page).not.toContain("media_condition");
  });

  it("shows what is etched on a copy", () => {
    const page = renderToString(createElement(TitlePage, { id: "t" }));
    expect(page).toContain("Matrix / runout</dt><dd>INV-1001-A</dd>");
  });

  it("never sends an unknown copy detail", () => {
    const module = moduleFor("vinyl")!;
    const draft = copyDraft(module, "u", "AUD", copy);
    const edited = { ...draft, details: { ...draft.details, media_condition: "VG" } };
    expect(changes(copyValues(module, draft)!, copyValues(module, edited)!)).toEqual({
      details: { media_condition: "VG" },
    });
  });
});

describe("a title's page", () => {
  it("goes to its type after a delete", async () => {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    window.history.replaceState(null, "", "/title/t");
    const page = drawing();
    await page.draw(createElement(TitlePage, { id: "t" }));
    const button = (words: string, within = "") =>
      [...page.box.querySelectorAll(`${within} button`)].find((one) => one.textContent === words);
    await page.press(button("Delete title"));
    await page.press(button("Delete", "dialog"));
    await act(async () => {});
    expect(window.location.pathname).toBe("/t/vinyl");
    page.done();
  });
});
