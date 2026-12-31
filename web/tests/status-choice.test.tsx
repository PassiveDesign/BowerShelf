// @vitest-environment jsdom
// My status: the words with their meanings, "No status" among them.
import { createElement } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/api/client";
import type { Status, Title } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { link } from "../src/local/link";
import { StatusChoice } from "../src/parts/StatusChoice";
import { drawing } from "./drawn";

const put = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("../src/api/client", async (real) => {
  const client = await real<typeof import("../src/api/client")>();
  return { ...client, api: { ...client.api, put } };
});
vi.mock("../src/session", () => ({
  useSession: () => ({ user: { id: "u1" }, users: [{ id: "u2", display_name: "Second" }] }),
}));

const status = (user_id: string, value: string | null) =>
  ({ id: `s-${user_id}`, user_id, status: value, version: 3 }) as Status;
const title = (statuses: Status[]) => ({ id: "t", statuses }) as unknown as Title;
const statuses = moduleFor("video_game")!.statuses!;

let page: ReturnType<typeof drawing>;
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent === words);

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
beforeEach(() => {
  put.mockClear();
  page = drawing();
});
afterEach(() => {
  page.done();
  link.reset();
});

const draw = (held: Status[], onChanged = () => {}) =>
  page.draw(createElement(StatusChoice, { title: title(held), statuses, onChanged }));

describe("my status", () => {
  it("offers every word with its meaning, and no status", async () => {
    await draw([status("u1", "finished"), status("u2", "active")]);
    expect(page.text()).toContain("Second: Active");
    await page.press(button("My status: Finished"));
    const offered = [...page.box.querySelectorAll("dialog label")].map((one) => one.textContent);
    expect(offered).toEqual([
      "BacklogNot played yet",
      "ActivePlaying now",
      "ShelvedPaused, means to return",
      "FinishedReached the end, or done with it",
      "AbandonedStopped, not going back",
      "No status",
    ]);
  });

  it("saves against the version that was seen", async () => {
    const onChanged = vi.fn();
    await draw([status("u1", "finished")], onChanged);
    await page.press(button("My status: Finished"));
    await page.press(page.box.querySelectorAll("dialog input")[5]);
    await page.press(button("Save"));
    expect(put.mock.calls).toEqual([["/titles/t/status", { version: 3, status: null }]]);
    expect(onChanged).toHaveBeenCalled();
    expect(page.box.querySelector("dialog")).toBeNull();
  });

  it("says when it was changed elsewhere", async () => {
    put.mockRejectedValueOnce(new ApiError(409, "stale_version", "stale"));
    await draw([]);
    await page.press(button("My status: No status"));
    await page.press(button("Save"));
    expect(page.text()).toContain("This was changed on another device");
  });

  it("needs a connection", async () => {
    link.set("offline");
    await draw([]);
    expect(button("My status: No status")!.disabled).toBe(true);
    expect(page.text()).toContain("Needs a connection");
  });
});
