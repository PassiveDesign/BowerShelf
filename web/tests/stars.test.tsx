// @vitest-environment jsdom
// My rating: ten radio buttons, saved once they settle, and never offline.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/api/client";
import type { Rating, Title } from "../src/api/types";
import { link } from "../src/local/link";
import { SETTLE, Stars } from "../src/parts/Stars";
import { drawing } from "./drawn";

const put = vi.hoisted(() => vi.fn());
vi.mock("../src/api/client", async (real) => {
  const client = await real<typeof import("../src/api/client")>();
  return { ...client, api: { ...client.api, put } };
});
vi.mock("../src/session", () => ({
  useSession: () => ({ user: { id: "u1" }, users: [{ id: "u2", display_name: "Second" }] }),
}));

const rating = (user_id: string, half_stars: number | null, version = 1): Rating => ({
  id: `r-${user_id}`,
  title_id: "t",
  user_id,
  half_stars,
  version,
  created_at: "",
  updated_at: "",
  deleted_at: null,
});

const title = (ratings: Rating[] = []) => ({ id: "t", ratings }) as unknown as Title;

let page: ReturnType<typeof drawing>;
const radios = () => [...page.box.querySelectorAll<HTMLInputElement>("input[type=radio]")];
const clear = () =>
  [...page.box.querySelectorAll("button")].find((b) => b.textContent === "Clear my rating")!;
const settle = () => act(async () => void vi.advanceTimersByTime(SETTLE));

beforeEach(() => {
  vi.useFakeTimers();
  put.mockReset();
  put.mockImplementation(async (_: string, body: { version: number; half_stars: number | null }) =>
    rating("u1", body.half_stars, body.version + 1),
  );
  page = drawing();
});

afterEach(() => {
  page.done();
  link.reset();
  vi.useRealTimers();
});

describe("my rating", () => {
  it("names each half star, and says the other person's in words", async () => {
    await page.draw(createElement(Stars, { title: title([rating("u2", 7)]), onChanged: () => {} }));
    const named = radios().map((radio) => radio.parentElement!.querySelector("span")!.textContent);
    expect(named.slice(0, 4)).toEqual(["Half a star", "1 star", "1 and a half stars", "2 stars"]);
    expect(named).toHaveLength(10);
    expect(page.box.querySelector("legend")!.textContent).toBe("My rating");
    expect(page.text()).toContain("Second: 3 and a half stars");
    expect(page.text()).toContain("Not rated");
    expect(clear().disabled).toBe(true);
  });

  it("saves the last of several choices once", async () => {
    const onChanged = vi.fn();
    await page.draw(createElement(Stars, { title: title(), onChanged }));
    await page.press(radios()[2]);
    await page.press(radios()[6]);
    expect(put).not.toHaveBeenCalled();
    await settle();
    expect(put.mock.calls).toEqual([["/titles/t/rating", { version: 0, half_stars: 7 }]]);
    expect(onChanged).toHaveBeenCalled();
    await page.press(clear());
    expect(put.mock.calls[1]).toEqual(["/titles/t/rating", { version: 1, half_stars: null }]);
  });

  it("saves what was chosen when the page is left at once", async () => {
    await page.draw(createElement(Stars, { title: title(), onChanged: () => {} }));
    await page.press(radios()[0]);
    page.done();
    await act(async () => {});
    expect(put.mock.calls).toEqual([["/titles/t/rating", { version: 0, half_stars: 1 }]]);
    page = drawing();
  });

  it("shows what was saved elsewhere and says so", async () => {
    put.mockRejectedValue(
      new ApiError(409, "stale_version", "stale", [], { current: rating("u1", 2, 5) }),
    );
    await page.draw(createElement(Stars, { title: title(), onChanged: () => {} }));
    await page.press(radios()[8]);
    await settle();
    expect(page.text()).toContain("This was changed on another device");
    expect(radios()[1]!.checked).toBe(true);
  });

  it("cannot be changed without a connection, and says so", async () => {
    link.set("offline");
    await page.draw(createElement(Stars, { title: title(), onChanged: () => {} }));
    expect(page.box.querySelector("fieldset")!.disabled).toBe(true);
    expect(page.text()).toContain("Needs a connection");
  });
});
