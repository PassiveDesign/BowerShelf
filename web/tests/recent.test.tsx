// @vitest-environment jsdom
// "Recently added" belongs to a list as it stands.
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import { Collection } from "../src/screens/Collection";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  users: [],
  locations: [],
  categories: [{ key: "first", label: "First", filters: [], sorts: [] }],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

afterEach(() => vi.restoreAllMocks());

async function shown(query: string, total: number): Promise<string> {
  vi.spyOn(api, "get").mockImplementation(async (path: string) =>
    path.startsWith("/recent")
      ? ({ items: [{ id: "n", name: "Newest", category: "first", summary: {} }] } as never)
      : ({ items: [], total } as never),
  );
  const page = drawing();
  await page.draw(
    createElement(Collection, { type: "first", query: new URLSearchParams(query) }),
  );
  const text = page.text();
  page.done();
  return text;
}

describe("recently added", () => {
  it("is there on an unfiltered list only", async () => {
    expect(await shown("", 3)).toContain("Recently added");
    expect(await shown("sort=year&order=desc", 3)).toContain("Recently added");
    for (const query of ["q=a", "owner=shared", "status=wanted", "f.genre=Jazz"]) {
      expect(await shown(query, 3)).not.toContain("Recently added");
    }
    expect(await shown("", 0)).not.toContain("Recently added");
  });
});
