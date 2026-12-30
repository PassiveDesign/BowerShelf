// @vitest-environment jsdom
// Every page that has nothing to show still has one heading, and names the tab.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import { Pages, SignedOut } from "../src/app";
import { Collection } from "../src/screens/Collection";
import { TitlePage } from "../src/screens/TitlePage";
import type { Gate, State } from "../src/session";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  user: { id: "u1" },
  users: [],
  locations: [],
  categories: [],
  settings: { currency: "AUD" },
}));
vi.mock("../src/session", () => ({ useSession: () => session, SessionGate: () => null }));
vi.mock("../src/parts/SyncBanner", () => ({ SyncBanner: () => null }));

let page: ReturnType<typeof drawing>;
beforeEach(() => {
  page = drawing();
  document.title = "";
});
afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

function oneHeading(words: string) {
  const headings = [...page.box.querySelectorAll("h1")].map((one) => one.textContent);
  expect(headings).toEqual([words]);
  expect(document.title).toBe(`${words} · BowerShelf`);
}

const out = (state: State) =>
  createElement(SignedOut, { gate: { state, retry: () => {} } as unknown as Gate });

describe("a page with nothing to show", () => {
  it("is nothing here", async () => {
    window.history.replaceState(null, "", "/no/such/page");
    await page.draw(createElement(Pages));
    oneHeading("There is nothing here");
  });

  it.each([
    ["Loading…", { at: "loading" }],
    ["This phone has no copy yet", { at: "failed", offline: true, message: "" }],
    ["BowerShelf did not answer", { at: "failed", offline: false, message: "No" }],
  ])("signed out: %s", async (words, state) => {
    await page.draw(out(state as State));
    oneHeading(words);
  });

  it("is a title that is not here", async () => {
    vi.spyOn(api, "get").mockRejectedValue(new ApiError(404, "not_found", "There is no such title"));
    await page.draw(createElement(TitlePage, { id: "x" }));
    oneHeading("This title is not here");
  });

  it("is a title on its way", async () => {
    vi.spyOn(api, "get").mockReturnValue(new Promise(() => {}));
    await page.draw(createElement(TitlePage, { id: "x" }));
    oneHeading("Loading…");
  });

  it("is a type that is not there", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ items: [], total: 0 } as never);
    const query = new URLSearchParams();
    await page.draw(createElement(Collection, { type: "nowhere", query }));
    await page.draw(createElement(Collection, { type: "nowhere", query }));
    oneHeading("There is no type like that here");
    expect(page.box.querySelector("input, select, ul")).toBeNull();
  });
});
