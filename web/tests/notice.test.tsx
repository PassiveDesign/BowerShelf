// One notice in the top bar, the first that applies.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SyncBanner } from "../src/parts/SyncBanner";

const now = vi.hoisted(() => ({
  state: "online",
  progress: null as { done: number; total: number } | null,
  refused: 0,
  syncedAt: "",
  update: null as (() => void) | null,
}));
vi.mock("../src/session", () => ({ useSession: () => ({ signInAgain: () => {} }) }));
vi.mock("../src/local/link", () => ({ useLink: () => ({ state: now.state, version: 0 }) }));
vi.mock("../src/local/sync", () => ({ useSync: () => now }));
vi.mock("../src/worker", () => ({ useUpdate: () => now.update }));

const show = () => renderToString(createElement(SyncBanner)).replaceAll("<!-- -->", "");

const WORDS = [
  "Your session has ended",
  "Offline. Showing the copy",
  "Copying the collection to this phone: 1 of 3",
  "1 addition was not accepted",
  "A new version is ready",
];

describe("the notice", () => {
  beforeEach(() => {
    Object.assign(now, { state: "online", progress: null, refused: 0, syncedAt: "" });
    now.update = null;
  });

  it("is nothing when there is nothing to say", () => {
    expect(show()).toBe("");
  });

  it("is one, in this order", () => {
    Object.assign(now, { progress: { done: 1, total: 3 }, refused: 1, update: () => {} });
    now.syncedAt = "2026-01-02T03:04:00Z";
    const only = (first: number) => {
      const page = show();
      expect(WORDS.filter((words) => page.includes(words))).toEqual([WORDS[first]]);
      expect(page.match(/class="notice"/g)).toHaveLength(1);
    };
    now.state = "expired";
    only(0);
    now.state = "offline";
    only(1);
    now.state = "online";
    only(2);
    now.progress = null;
    only(3);
    now.refused = 0;
    only(4);
  });

  it("says offline differently without a copy", () => {
    now.state = "offline";
    expect(show()).toContain("Offline. This phone has no copy yet");
  });
});
