// What Settings says about saved covers and the covers being looked for.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { CoverCounts, Service } from "../src/api/types";
import { Settings } from "../src/screens/Settings";

const held: { services: Service[]; counts?: CoverCounts } = { services: [] };

vi.mock("../src/api/load", () => ({
  useLoad: (path: string) => ({
    data: path === "/lookups" ? held.services : path === "/covers" ? held.counts : undefined,
    error: undefined,
    reload: () => {},
  }),
}));
vi.mock("../src/session", () => ({
  useSession: () => ({
    user: { id: "u", is_admin: false },
    users: [],
    settings: { currency: "AUD", version: "0" },
    signOut: async () => {},
  }),
}));
vi.mock("../src/parts/Backups", () => ({ Backups: () => null }));
vi.mock("../src/theme", () => ({ getChoice: () => "system", setChoice: () => {} }));

const service = (key: string, stores_covers: boolean | null | undefined): Service => ({
  key,
  label: key,
  needs: [],
  configured: true,
  state: "unused",
  notice: "",
  stores_covers,
});

const show = () => renderToString(createElement(Settings)).replaceAll("<!-- -->", "");

describe("saved covers in Settings", () => {
  it("says which services store them", () => {
    held.services = [service("openlibrary", true), service("bgg", false)];
    const page = show();
    expect(page).toContain("Saved covers: on");
    expect(page).toContain("Saved covers: off");
  });

  it("says nothing of a service with no setting", () => {
    held.services = [service("discogs", null), service("scryfall", undefined)];
    expect(show()).not.toContain("Saved covers");
  });

  it("tells the three apart", () => {
    held.counts = { waiting: 12, not_found: 3, failed: 2 };
    expect(show()).toContain(">Covers: 12 waiting, 3 not found, 2 could not be fetched.</p>");
    held.counts = { waiting: 0, not_found: 0, failed: 1 };
    expect(show()).toContain(">Covers: 0 waiting, 0 not found, 1 could not be fetched.</p>");
    held.counts = { waiting: 0, not_found: 0, failed: 0, unreachable: [] };
    expect(show()).toContain(">No covers are waiting.</p>");
    held.counts = undefined;
    expect(show()).not.toMatch(/Covers:|No covers/);
  });

  it("names a service that cannot be reached", () => {
    held.counts = {
      waiting: 4,
      not_found: 0,
      failed: 0,
      unreachable: [{ key: "musicbrainz", label: "MusicBrainz" }],
    };
    expect(show()).toContain(
      "MusicBrainz cannot be reached at present. Its covers go on waiting and are tried again by themselves.",
    );
    held.counts = { waiting: 4, not_found: 0 };
    expect(show()).not.toContain("cannot be reached");
  });
});
