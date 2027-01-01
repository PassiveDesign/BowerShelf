// @vitest-environment jsdom
// App keys in Settings: the list, a new key shown once, copying and revoking.
import { act, createElement } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { AppKey, User } from "../src/api/types";
import { AppKeys } from "../src/parts/AppKeys";
import { drawing } from "./drawn";

const users = [
  { id: "u1", display_name: "First", is_admin: true },
  { id: "u2", display_name: "Second", is_admin: false },
] as User[];
const session = vi.hoisted(() => ({ me: 0, link: "online" }));
vi.mock("../src/session", () => ({
  useSession: () => ({ user: users[session.me], users }),
}));
vi.mock("../src/local/link", async (real) => ({
  ...(await real<typeof import("../src/local/link")>()),
  useLink: () => ({ state: session.link, version: 0 }),
}));

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), remove: vi.fn() }));
vi.mock("../src/api/client", async (real) => {
  const client = await real<typeof import("../src/api/client")>();
  return { ...client, api: { ...client.api, ...calls } };
});

const key = (name: string, more: Partial<AppKey> = {}): AppKey => ({
  id: name,
  name,
  user_id: "u1",
  permissions: ["read", "record"],
  created_at: "2026-01-01T12:00:00Z",
  last_used_at: null,
  ...more,
});
const KEYS = [
  key("Both", { last_used_at: "2026-01-02T12:00:00Z" }),
  key("Reader", { user_id: "u2", permissions: ["read"] }),
  key("Writer", { permissions: ["record"] }),
];
const SHOWN = "bowershelf_invented-for-this-test";

let page: ReturnType<typeof drawing>;
let items: AppKey[];
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find(
    (one) => (one.getAttribute("aria-label") ?? one.textContent) === words,
  );
const field = (label: string) => {
  const found = [...page.box.querySelectorAll("label")].find((one) => one.textContent === label);
  return page.box.querySelector<HTMLInputElement>(`[id="${found?.htmlFor}"]`);
};
const boxes = () => [...page.box.querySelectorAll<HTMLInputElement>("input[type=checkbox]")];
const type = (input: HTMLInputElement, value: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
const draw = () => page.draw(createElement(AppKeys));

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
beforeEach(() => {
  session.me = 0;
  session.link = "online";
  items = KEYS;
  calls.get.mockReset();
  calls.get.mockImplementation(async () => ({ items }));
  calls.post.mockReset();
  calls.post.mockImplementation(async (_: string, body: { name: string }) => ({
    ...key(body.name),
    key: SHOWN,
  }));
  calls.remove.mockReset();
  calls.remove.mockImplementation(async () => null);
  page = drawing();
});
afterEach(() => {
  page.done();
  vi.unstubAllGlobals();
});

describe("the list", () => {
  it("says who made each, when, when it was used and what it may do", async () => {
    await draw();
    const rows = [...page.box.querySelectorAll("li")].map((row) => row.textContent);
    expect(rows[0]).toContain("BothMade by First on 1 Jan 2026Last used 2 Jan 2026");
    expect(rows[0]).toContain("May read games and people, and record plays");
    expect(rows[1]).toContain("Made by Second");
    expect(rows[1]).toContain("Never usedMay read games and people");
    expect(rows[2]).toContain("May record plays");
  });

  it("lets the first account revoke any, and another only their own", async () => {
    await draw();
    for (const name of ["Both", "Reader", "Writer"]) expect(button(`Revoke ${name}`)).toBeDefined();
    session.me = 1;
    await draw();
    expect(button("Revoke Reader")).toBeDefined();
    expect(button("Revoke Both")).toBeUndefined();
    expect(button("Revoke Writer")).toBeUndefined();
  });

  it("revokes after asking", async () => {
    await draw();
    await page.press(button("Revoke Reader"));
    expect(page.text()).toContain("It stops working at once. The plays it recorded stay.");
    expect(calls.remove).not.toHaveBeenCalled();
    items = [KEYS[0]!];
    await page.press(button("Revoke"));
    expect(calls.remove.mock.calls).toEqual([["/keys/Reader"]]);
    expect(page.box.querySelectorAll("li")).toHaveLength(1);
    expect(page.box.querySelector("dialog")).toBeNull();
  });

  it("changes nothing without a connection", async () => {
    session.link = "offline";
    await draw();
    expect(button("New key")!.disabled).toBe(true);
    expect(button("Revoke Both")!.disabled).toBe(true);
    expect(page.text()).toContain("Needs a connection");
  });
});

describe("a new key", () => {
  async function make() {
    await draw();
    await page.press(button("New key"));
    await type(field("Name")!, "Tiebreaker");
    await page.press(button("Make key"));
  }

  it("is sent with its name and permissions, shown once and dropped", async () => {
    await make();
    expect(calls.post.mock.calls).toEqual([
      ["/keys", { name: "Tiebreaker", permissions: ["read", "record"] }, { quiet: true }],
    ]);
    expect(page.text()).toContain("Key for Tiebreaker");
    expect(page.text()).toContain("It is not shown again.");
    expect(field("Key")!.value).toBe(SHOWN);
    expect(field("Key")!.readOnly).toBe(true);
    const loads = calls.get.mock.calls.length;
    await page.press(button("Done"));
    expect(page.box.innerHTML).not.toContain(SHOWN);
    expect(calls.get.mock.calls.length).toBe(loads + 1);
  });

  it("keeps the last box ticked", async () => {
    await draw();
    await page.press(button("New key"));
    expect(boxes().map((box) => [box.checked, box.disabled])).toEqual([
      [true, false],
      [true, false],
    ]);
    await page.press(boxes()[0]);
    expect(boxes().map((box) => [box.checked, box.disabled])).toEqual([
      [false, false],
      [true, true],
    ]);
    await type(field("Name")!, "Writer");
    await page.press(button("Make key"));
    expect(calls.post.mock.calls[0]![1]).toEqual({ name: "Writer", permissions: ["record"] });
  });

  it("is copied by the clipboard", async () => {
    const writeText = vi.fn(async () => {});
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    await make();
    await page.press(button("Copy"));
    expect(writeText.mock.calls).toEqual([[SHOWN]]);
    expect(page.text()).toContain("Copied");
  });

  it("is copied the older way where there is no clipboard", async () => {
    vi.stubGlobal("navigator", {});
    let selected = "";
    document.execCommand = vi.fn(() => {
      const input = document.activeElement as HTMLInputElement;
      selected = input.value.slice(input.selectionStart!, input.selectionEnd!);
      return true;
    });
    await make();
    await page.press(button("Copy"));
    expect(selected).toBe(SHOWN);
    expect(page.text()).toContain("Copied");
  });

  it("stays selected and says so when neither works", async () => {
    vi.stubGlobal("navigator", {
      clipboard: { writeText: () => Promise.reject(new Error("refused")) },
    });
    await make();
    await page.press(button("Copy"));
    expect(page.text()).toContain("Could not copy. The key is selected: copy it yourself");
    const input = field("Key")!;
    expect([input.selectionStart, input.selectionEnd]).toEqual([0, SHOWN.length]);
  });
});
