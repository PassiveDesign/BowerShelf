// @vitest-environment jsdom
// One tap records a play, with Undo; the list says when and by whom.
import "fake-indexeddb/auto";

import { act, createElement } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { Play, Title, User } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { PLAYED } from "../src/categories/contract";
import { showDay, today } from "../src/lib/days";
import { closeCopy, database } from "../src/local/copy";
import { link } from "../src/local/link";
import { queued } from "../src/local/queue";
import { takeBack, MAY_HAVE } from "../src/parts/playing";
import { Plays, playsSummary } from "../src/parts/Plays";
import { ToastProvider } from "../src/parts/Toast";
import { drawing } from "./drawn";

const users = [
  { id: "u1", display_name: "First" },
  { id: "u2", display_name: "Second" },
] as User[];
vi.mock("../src/session", () => ({
  useSession: () => ({ user: users[0], users }),
}));

const calls = vi.hoisted(() => ({
  post: vi.fn(),
  remove: vi.fn(async () => null),
}));
vi.mock("../src/api/client", async (real) => {
  const client = await real<typeof import("../src/api/client")>();
  return { ...client, api: { ...client.api, post: calls.post, remove: calls.remove } };
});
vi.mock("../src/local/sync", () => ({
  countQueue: async () => {},
  run: async () => {},
  exclusive: (work: () => Promise<unknown>) => work(),
}));

const play = (id: string, played_on: string, user_ids: string[]) =>
  ({ id, played_on, user_ids, title_id: "t", version: 1 }) as Play;
const title = (plays: Play[]) => ({ id: "t", name: "Blue Hour", plays }) as unknown as Title;

let page: ReturnType<typeof drawing>;
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent === words);
const draw = (plays: Play[], spec = PLAYED, onChanged = () => {}) =>
  page.draw(
    createElement(ToastProvider, null, createElement(Plays, { title: title(plays), spec, onChanged })),
  );
/** Let the phone's database finish. */
const settled = () => act(async () => void (await new Promise((done) => setTimeout(done, 30))));

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
beforeEach(() => {
  calls.post.mockReset();
  calls.post.mockImplementation(async (_: string, body: { entries: { id: string }[] }) => ({
    results: body.entries.map(({ id }) => ({ id, status: "added" })),
  }));
  calls.remove.mockClear();
  page = drawing();
});
afterEach(async () => {
  page.done();
  link.reset();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
});

describe("the summary", () => {
  it("says when, by whom and how often", () => {
    const plays = [
      play("b", "2026-12-31", ["u1"]),
      play("a", "2026-01-02", ["u1", "u2"]),
    ];
    expect(playsSummary(plays, PLAYED, users)).toBe(
      `Last played ${showDay("2026-12-31")} by First. 2 plays: First 2, Second 1`,
    );
    expect(playsSummary([], moduleFor("book")!.plays!, users)).toBe("No reads yet");
  });
});

describe("plays on a title's page", () => {
  it("records today for the person signed in with one tap, and takes it back", async () => {
    await draw([]);
    await page.press(button("Played"));
    await settled();
    const [, sent] = calls.post.mock.calls[0]!;
    expect(sent).toMatchObject({
      user_id: "u1",
      entries: [{ type: "play", data: { title_id: "t", played_on: today(), user_ids: ["u1"] } }],
    });
    expect(page.text()).toContain("Played today");
    await page.press(button("Undo"));
    await settled();
    const id = (sent as { entries: { id: string }[] }).entries[0]!.id;
    expect(calls.remove.mock.calls).toEqual([[`/plays/${id}?version=1`]]);
  });

  it("takes a waiting play off the phone, and keeps one that was tried", async () => {
    link.set("offline");
    await draw([]);
    await page.press(button("Played"));
    await settled();
    const db = (await database())!;
    const [entry] = await queued(db);
    expect(entry).toMatchObject({ type: "play", state: "waiting" });
    expect(entry!.tried).toBeUndefined();
    await takeBack(entry!.id);
    expect(await queued(db)).toEqual([]);
    expect(calls.remove).not.toHaveBeenCalled();

    await page.press(button("Played"));
    await settled();
    const [again] = await queued(db);
    await db.put("queue", { ...again!, tried: true });
    await expect(takeBack(again!.id)).rejects.toThrow(MAY_HAVE);
    expect(await queued(db)).toHaveLength(1);
  });

  it("uses the type's words", async () => {
    await draw([], moduleFor("book")!.plays!);
    expect(button("Finished reading")).toBeTruthy();
    expect(page.box.querySelector("h2")!.textContent).toBe("Reads");
    expect(moduleFor("magic")!.plays).toBeUndefined();
  });

  it("shows ten and the rest when asked, with Edit and Delete only online", async () => {
    const many = Array.from({ length: 12 }, (_, n) =>
      play(`p${n}`, `2026-01-${String(20 - n).padStart(2, "0")}`, ["u1"]),
    );
    await draw(many);
    expect(page.box.querySelectorAll("li.play")).toHaveLength(10);
    await page.press(button("Show all"));
    expect(page.box.querySelectorAll("li.play")).toHaveLength(12);
    expect(button("Edit")!.disabled).toBe(false);
    await act(async () => link.set("offline"));
    expect(button("Edit")!.disabled).toBe(true);
    expect(button("Delete")!.disabled).toBe(true);
    expect(button("Played")!.disabled).toBe(false);
  });

  it("says offline that only Edit and Delete need a connection, below the plays", async () => {
    link.set("offline");
    await draw([play("a", "2026-01-02", ["u1"])]);
    const note = () =>
      [...page.box.querySelectorAll("p")].find((one) => /connection/.test(one.textContent!));
    expect(note()!.textContent).toBe("Edit and Delete need a connection");
    const list = page.box.querySelector("ul.list")!;
    expect(list.compareDocumentPosition(note()!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    await act(async () => link.set("online"));
    expect(note()).toBeUndefined();
  });

  it("keeps at least one person in the sheet", async () => {
    await draw([]);
    await page.press(button("Another day or people"));
    const boxes = () => [...page.box.querySelectorAll<HTMLInputElement>("dialog input[type=checkbox]")];
    expect(boxes().map((box) => [box.checked, box.disabled])).toEqual([
      [true, true],
      [false, false],
    ]);
    expect(page.text()).toContain("At least one person stays ticked");
    await page.press(boxes()[1]);
    expect(boxes().map((box) => box.disabled)).toEqual([false, false]);
    expect(page.box.querySelector<HTMLInputElement>("dialog input[type=date]")!.max).toBe(today());
  });
});

describe("where a play came from", () => {
  it("names the app, and says nothing for a person's play or an older copy's", async () => {
    await draw([
      { ...play("a", "2026-01-03", ["u1"]), app: "Tiebreaker" },
      { ...play("b", "2026-01-02", ["u1"]), app: null },
      play("c", "2026-01-01", ["u1"]),
    ]);
    const rows = [...page.box.querySelectorAll("li")].map((row) => row.textContent ?? "");
    expect(rows[0]).toContain("From the app Tiebreaker");
    expect(rows[1]).not.toContain("From the app");
    expect(rows[2]).not.toContain("From the app");
  });
});
