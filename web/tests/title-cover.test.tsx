// What the title page says about a stored cover, and how one is removed.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CoverRef, Title } from "../src/api/types";
import { link } from "../src/local/link";
import { TitlePage } from "../src/screens/TitlePage";

const held: { title?: Title } = {};

vi.mock("../src/api/load", () => ({
  useLoad: (path: string) => ({
    data: path.endsWith("/live-image") ? null : held.title,
    error: undefined,
    reload: () => {},
  }),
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

const ALBUM = "Album cover: your pressing may look different";
const stored = (source: string, album = false): CoverRef => ({
  type: "cover",
  id: "k",
  source,
  album,
});

function show(category: string, details: Record<string, unknown>, cover: CoverRef): string {
  held.title = {
    version: 1,
    created_at: "",
    updated_at: "",
    deleted_at: null,
    id: "t",
    category,
    name: "Blue Hour",
    year: null,
    barcodes: [],
    details,
    cover_photo_id: null,
    cover,
    copies: [],
    photos: [],
    wishlist: [],
    plays: [],
    ratings: [],
    statuses: [],
    playtimes: [],
  };
  return renderToString(createElement(TitlePage, { id: "t" }));
}

const record = (cover: CoverRef) => show("vinyl", { discogs_id: 1 }, cover);

/** The opening tag of the button that removes the cover, or nothing. */
const removing = (page: string) => /<button[^>]*>(?=Remove this cover<)/.exec(page)?.[0];

describe("an album cover", () => {
  it("says so", () => {
    expect(record(stored("coverartarchive", true))).toContain(ALBUM);
  });

  it("is not said of an exact cover or of a photo", () => {
    expect(record(stored("coverartarchive"))).not.toContain(ALBUM);
    expect(record({ type: "photo", id: "p" })).not.toContain(ALBUM);
  });
});

describe("the credit for a saved cover", () => {
  it.each([
    ["book", { open_library_id: "OL1M" }, "openlibrary", "Open Library", "openlibrary.org/books"],
    ["board_game", { bgg_id: 13 }, "bgg", "BoardGameGeek", "boardgamegeek.com/boardgame/13"],
  ])("%s links to the page", (category, details, source, label, address) => {
    const credit = new RegExp(`<a href="[^"]*${address}[^"]*"[^>]*>Cover from ${label}\\.</a>`);
    expect(show(category, details, stored(source))).toMatch(credit);
    expect(show(category, details, { type: "photo", id: "p" })).not.toContain("Cover from");
  });
});

describe("removing a cover", () => {
  it("is offered for a stored cover only", () => {
    expect(removing(record(stored("coverartarchive")))).toBeDefined();
    expect(removing(record(stored("coverartarchive")))).not.toContain("disabled");
    expect(removing(record({ type: "photo", id: "p" }))).toBeUndefined();
  });

  it("needs a connection", () => {
    link.set("offline");
    expect(removing(record(stored("coverartarchive")))).toContain("disabled");
  });
});
