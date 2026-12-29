// @vitest-environment jsdom
// The type's own list found nothing: the other services are asked once, and the page stays.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import type { ScanReply } from "../src/api/types";
import { forgetAsked } from "../src/scan/ask";
import { FoundView } from "../src/scan/Found";
import { drawing } from "./drawn";

const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [{ id: "u1", display_name: "First" }],
  locations: [],
  categories: [
    { key: "video_game", label: "Video games", lookups: [{ key: "igdb" }] },
    { key: "board_game", label: "Board games", lookups: [{ key: "bgg" }] },
  ],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const CODE = "4006381333931";
const reply = (over: Partial<ScanReply> = {}): ScanReply => ({
  code: CODE,
  remembered: [],
  found: [],
  shop: { asked: true, label: "UPCitemdb", title: "Invented Quest", problem: null },
  by_title: [
    { category: "video_game", lookup: "igdb", label: "IGDB" },
    { category: "board_game", lookup: "bgg", label: "BoardGameGeek" },
  ],
  ...over,
});

let page: ReturnType<typeof drawing>;
let scans: object[];
let remembered: boolean;
let release: () => void;
let held: boolean;

beforeEach(() => {
  scans = [];
  remembered = false;
  held = false;
  forgetAsked();
  vi.spyOn(api, "post").mockImplementation(async (path: string, body) => {
    if (path !== "/scan") return { candidates: [], more: false } as never;
    const sent = body as { again: boolean; category?: string };
    scans.push(sent);
    if (remembered && !sent.again) {
      const item = { category: "video_game", name: "Old", lookup: null, ref: null, title_id: null };
      return reply({ remembered: [item], shop: null, by_title: [] }) as never;
    }
    if (!sent.category && held) await new Promise<void>((done) => (release = done));
    return reply() as never;
  });
  page = drawing();
});

afterEach(() => {
  page.done();
  vi.restoreAllMocks();
});

const draw = () =>
  page.draw(
    createElement(FoundView, {
      code: CODE,
      known: { titles: [], savedForLater: false },
      online: true,
      type: "video_game",
      onAddCopy: () => {},
    }),
  );
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent === words);

describe("going wider", () => {
  it("asks the other services once, without the type and without the shop", async () => {
    await draw();
    await act(async () => {});
    expect(scans).toEqual([
      { code: CODE, again: false, shop: true, category: "video_game" },
      { code: CODE, again: false, shop: false },
    ]);
  });

  it("passes on that it was looked up again", async () => {
    remembered = true;
    await draw();
    await page.press(button("Look it up again"));
    await act(async () => {});
    expect(scans.slice(1)).toEqual([
      { code: CODE, again: true, shop: true, category: "video_game" },
      { code: CODE, again: true, shop: false },
    ]);
  });

  it("keeps the typed words and the type's list while going wider", async () => {
    held = true;
    await draw();
    const input = page.box.querySelector<HTMLInputElement>('input[type="search"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(
        input,
        "my words",
      );
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(page.text()).toContain("Looking in the other lists…");
    await act(async () => release());
    expect(page.box.querySelector('input[type="search"]')).toBe(input);
    expect(input.value).toBe("my words");
    expect(page.box.querySelector('section[aria-label="Video games"]')).not.toBeNull();
    expect(page.text()).not.toContain("Looking in the other lists…");
  });
});
