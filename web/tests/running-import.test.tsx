// @vitest-environment jsdom
// A collection links an import of its own type that is at work or waiting.
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import { RunningImport } from "../src/parts/RunningImport";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  categories: [{ key: "games", accounts: [{ key: "a" }] }],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

afterEach(() => vi.restoreAllMocks());

async function shown(job: object | Error | null) {
  vi.spyOn(api, "fetch").mockImplementation(async () => {
    if (job instanceof Error) throw job;
    return job as never;
  });
  const page = drawing();
  await page.draw(createElement(RunningImport, { type: "games" }));
  const links = page.links();
  page.done();
  return links;
}

describe("an import that is not finished", () => {
  it("links a running and a waiting import", async () => {
    for (const state of ["asking", "details"]) {
      expect(await shown({ category: "games", state })).toEqual([
        ["An import is still running", "/t/games/import"],
      ]);
    }
    expect(await shown({ category: "games", state: "ready" })).toEqual([
      ["An import is waiting for you to confirm", "/t/games/import"],
    ]);
  });

  it("is silent about another type's, a finished one and no answer", async () => {
    for (const job of [
      { category: "cards", state: "ready" },
      { category: "games", state: "done" },
      { category: "games", state: "failed" },
      null,
      new ApiError(0, "offline", "Offline"),
    ]) {
      expect(await shown(job)).toEqual([]);
    }
  });
});
