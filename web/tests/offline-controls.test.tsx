// Offline, what changes a record stays on the page, disabled and saying why.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Title } from "../src/api/types";
import { link } from "../src/local/link";
import { TitlePage } from "../src/screens/TitlePage";

const record = { version: 1, created_at: "", updated_at: "", deleted_at: null };

const title: Title = {
  ...record,
  id: "t",
  category: "vinyl",
  name: "Blue Hour",
  year: null,
  barcodes: [],
  details: {},
  cover_photo_id: null,
  cover: null,
  copies: [
    {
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
      details: {},
    },
  ],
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
vi.mock("../src/session", () => ({
  useSession: () => ({
    user: { id: "u" },
    users: [],
    locations: [],
    categories: [],
    settings: { currency: "AUD" },
  }),
}));

afterEach(() => link.reset());

/** The opening tag of each button, by its words. */
function buttons(html: string): Map<string, string> {
  return new Map(
    [...html.matchAll(/(<button[^>]*>)(.*?)<\/button>/g)].map((found) => [found[2]!, found[1]!]),
  );
}

const show = () => renderToString(createElement(TitlePage, { id: "t" }));

describe("the title page without a connection", () => {
  it("disables edit and delete, says why, and still adds a copy", () => {
    link.set("offline");
    const found = buttons(show());
    for (const words of ["Edit title", "Delete title", "Edit", "Delete"]) {
      expect(found.get(words)).toContain("disabled");
      expect(found.get(words)).toContain('title="Needs a connection"');
    }
    expect(found.get("Add a copy")).not.toContain("disabled");
    expect(found.get("Add to my wishlist")).not.toContain("disabled");
    expect(show()).toContain(">Needs a connection</p>");
  });

  it("leaves them alone online", () => {
    const page = show();
    expect(page).not.toContain("Needs a connection");
    expect(buttons(page).get("Edit title")).not.toContain("disabled");
  });
});
