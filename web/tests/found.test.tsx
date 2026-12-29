// Hard problem 5: the phone's copy says at once what it knows about a barcode.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { Queued, Stored } from "../src/local/db";
import { snapshot } from "../src/local/snapshot";
import { FoundView, knownAbout, type Known } from "../src/scan/Found";

const users = [
  { id: "u1", display_name: "First" },
  { id: "u2", display_name: "Second" },
];
vi.mock("../src/session", () => ({
  useSession: () => ({
    user: users[0],
    users,
    locations: [{ id: "l1", name: "Attic" }],
    categories: [
      {
        key: "vinyl",
        label: "Vinyl",
        lookups: [{ key: "discogs", label: "Discogs", inputs: ["barcode", "text"] }],
      },
    ],
  }),
}));

const CODE = "0036000291452";

const stored = (type: string, id: string, data: object): Stored => ({
  generation: 1,
  type,
  id,
  first: 1,
  version: 1,
  data: { created_at: "", ...data } as Stored["data"],
});
const title = stored("title", "t", {
  name: "Blue Hour",
  category: "vinyl",
  barcodes: [CODE],
});
const owned = stored("copy", "c", { title_id: "t", owner: "u2", location_id: "l1" });
const wish = stored("wishlist", "w", { title_id: "t", user_id: "u1", priority: 2 });

const show = (known: Known, online = false) =>
  renderToString(
    createElement(FoundView, { code: CODE, known, online, onAddCopy: () => {} }),
  ).replaceAll("<!-- -->", "");

describe("what a scan says", () => {
  it("says which type an owned and a wanted title is in", () => {
    expect(show(knownAbout(CODE, snapshot([title, owned])))).toContain("Vinyl · Second · Attic");
    expect(show(knownAbout(CODE, snapshot([title, wish])))).toContain(
      "On First’s wishlist, in Vinyl: ",
    );
  });

  it("finds a title of another type from inside a type", () => {
    const html = renderToString(
      createElement(FoundView, {
        code: CODE,
        known: knownAbout(CODE, snapshot([title, owned])),
        online: true,
        type: "books",
        onAddCopy: () => {},
      }),
    );
    expect(html).toContain("You own this");
    expect(html).toContain("Vinyl · Second · Attic");
  });

  it("says you own this, whose and where", () => {
    const page = show(knownAbout(CODE, snapshot([title, owned, wish])), true);
    for (const words of ["You own this", "Blue Hour", "Second · Attic", "Add a copy"]) {
      expect(page).toContain(words);
    }
    expect(page).not.toContain("Save for later");
    expect(page).not.toContain("Discogs");
  });

  it("says whose list it is on when nobody owns it", () => {
    const page = show(knownAbout(CODE, snapshot([title, wish])));
    expect(page).toContain("On First’s wishlist");
    expect(page).not.toContain("You own this");
  });

  it("looks an unknown code up when online, and chooses nothing", () => {
    const page = show(knownAbout(CODE, snapshot([])), true);
    expect(page).toContain("Looking it up");
    expect(page).not.toContain("Use this");
    expect(page).toContain("Save for later");
  });

  it("offers to save an unknown code when offline", () => {
    const page = show(knownAbout(CODE, snapshot([])));
    for (const words of ["Save for later", "Add by hand", "Owner", "Note"]) {
      expect(page).toContain(words);
    }
    expect(page).toContain("is not in the collection on this phone, and it cannot be looked up now");
    expect(page).toContain('class="primary"');
    expect(page).not.toContain("Not sure what it is?");
    expect(page).not.toContain('role="alert"');
    expect(page).not.toContain("Looking it up");
  });

  it("says when it cannot tell, offline with no copy", () => {
    const page = show(knownAbout(CODE, undefined));
    expect(page).toContain("This phone has no copy yet, so it cannot say whether you own this.");
    expect(page).not.toContain("is not in the collection");
  });

  it("never says you do not own it when there is no copy", () => {
    const page = show(knownAbout(CODE, undefined), true);
    expect(page).toContain("This phone has no copy yet");
    expect(page).not.toMatch(/do not own|not in your/i);
    expect(page).not.toContain("You own this");
  });

  it("says a code is already saved, and counts what is queued", () => {
    const saved: Queued = {
      id: "s",
      type: "scan",
      data: { code: CODE, owner: "shared" },
      user_id: "u1",
      label: CODE,
      queued_at: "2026-01-01T00:00:00Z",
      state: "waiting",
      problem: null,
    };
    expect(show(knownAbout(CODE, snapshot([], [saved])))).toContain("already saved for later");
  });
});
