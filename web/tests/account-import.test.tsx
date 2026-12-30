// @vitest-environment jsdom
// The page of an account's import: every state of the job the server works on.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import type { AccountPreview, ImportJob, Service } from "../src/api/types";
import { Import } from "../src/screens/Import";

const session = vi.hoisted(() => ({
  user: { id: "u1", display_name: "First" },
  users: [
    { id: "u1", display_name: "First" },
    { id: "u2", display_name: "Second" },
  ],
  settings: { currency: "AUD" },
  locations: [{ id: "shelf", name: "Shelf" }],
  categories: [
    { key: "magic", label: "MTG", imports: [{ key: "csv", label: "Moxfield", hint: "A file" }] },
    {
      key: "board_game",
      label: "Board games",
      imports: [],
      lookups: [{ key: "bgg", pictures: true }],
      accounts: [
        {
          key: "bgg",
          label: "BoardGameGeek",
          hint: "Games you own there",
          service: "bgg",
          account_label: "BoardGameGeek username",
        },
      ],
    },
  ],
}));

vi.mock("../src/session", () => ({ useSession: () => session }));

const job = (over: Partial<ImportJob> = {}): ImportJob => ({
  id: "j1",
  category: "board_game",
  importer: "bgg",
  owner: "u2",
  location_id: "shelf",
  state: "ready",
  done: 0,
  total: 0,
  pause: 0,
  code: "",
  message: "",
  result: null,
  ...over,
});

const row = (line: number, over = {}) => ({
  line,
  name: `Game ${line}`,
  detail: "1995",
  quantity: 1,
  price_cents: null,
  have: 0,
  similar: false,
  namesake: false,
  ...over,
});

const preview = (over: Partial<AccountPreview> = {}): AccountPreview => ({
  digest: "d1",
  currency: "AUD",
  counts: {
    rows: 4,
    cards: 4,
    titles: 4,
    new: 3,
    same: 0,
    changed: 0,
    removed: 0,
    missing: 0,
    unmatched: 1,
  },
  new: [row(1), row(2, { have: 1 }), row(3, { namesake: true })],
  changed: [],
  removed: [],
  missing: [],
  unmatched: [{ line: 4, name: "Game 4", detail: "", reason: "No details" }],
  unmatched_csv: "Name,Reason\r\n",
  earlier: [],
  notes: ["A note from the server"],
  again: 1,
  ...over,
});

const service = (configured: boolean): Service => ({
  key: "bgg",
  label: "BoardGameGeek",
  needs: ["BOWERSHELF_BGG_TOKEN"],
  configured,
  state: configured ? "ok" : "no_key",
  notice: "",
});

let box: HTMLDivElement;
let root: Root;
let current: ImportJob | null;
let configured: boolean;
let shown: AccountPreview;
let polls: number;

const settle = () => act(() => vi.advanceTimersByTimeAsync(1));
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const open = async (type = "board_game") => {
  await act(async () => root.render(createElement(Import, { type })));
  await settle();
};
const text = () => box.textContent ?? "";
const button = (name: string) =>
  [...box.querySelectorAll("button")].find((one) => one.textContent === name);
const press = async (name: string) => {
  await act(async () => button(name)!.click());
  await settle();
};
const type = async (words: string) => {
  await act(async () => {
    const input = box.querySelector<HTMLInputElement>('input[autocapitalize="none"]')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, words);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
const field = <E extends Element = HTMLSelectElement>(label: string) => {
  const found = [...box.querySelectorAll("label")].find((one) => one.textContent === label);
  return box.querySelector(`[id="${found!.htmlFor}"]`) as unknown as E;
};
// With one importer there is no choice to read, so the form says which it is.
const importer = () =>
  box.querySelector('input[type="file"]') ? "Moxfield" : "BoardGameGeek";

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  current = null;
  configured = true;
  shown = preview();
  polls = 0;
  vi.spyOn(api, "get").mockImplementation(async () => [service(configured)] as never);
  vi.spyOn(api, "fetch").mockImplementation(async (path: string) => {
    if (path.endsWith("/preview")) return shown as never;
    polls += 1;
    return current as never;
  });
  vi.spyOn(api, "post").mockImplementation(async () => ({}) as never);
  vi.spyOn(api, "remove").mockImplementation(async () => null);
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
});

afterEach(async () => {
  await act(async () => root.unmount());
  box.remove();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const credited = () =>
  expect(box.querySelector('img[alt="Powered by BGG"]')).not.toBeNull();

describe("an account's import", () => {
  it("names BoardGameGeek in linked words while its pictures are off", async () => {
    const lookup = session.categories[1]!.lookups![0]!;
    lookup.pictures = false;
    try {
      await open("board_game");
      expect(box.querySelector("img")).toBeNull();
      const link = [...box.querySelectorAll("a")].find((a) => a.textContent === "Powered by BGG");
      expect(link?.getAttribute("href")).toBe("https://boardgamegeek.com/");
    } finally {
      lookup.pictures = true;
    }
  });

  it("offers only the importers of its type", async () => {
    await open("magic");
    expect(importer()).toBe("Moxfield");
    expect(text()).toContain("Currency");
    expect(text()).not.toContain("BoardGameGeek");
    expect(box.querySelector("select option")?.textContent).not.toBe("Moxfield");
  });

  it("leads back to its own collection", async () => {
    const result = { batch_id: "b", titles_added: 1, added: 1, changed: 0 };
    current = job({ state: "done", result });
    await open();
    const links = [...box.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")]);
    expect(links).toContainEqual(["See Board games", "/t/board_game"]);
  });

  it("says what is needed without a token, and offers no form", async () => {
    configured = false;
    await open("board_game");
    expect(text()).toContain("This needs a BoardGameGeek token. Set BOWERSHELF_BGG_TOKEN");
    expect(box.querySelector("form")).toBeNull();
    credited();
  });

  it("has a username, an owner and a place, but no file or currency", async () => {
    await open("board_game");
    expect(importer()).toBe("BoardGameGeek");
    expect(text()).toContain("BoardGameGeek username");
    expect(text()).not.toContain("Currency");
    expect(box.querySelector('input[type="file"]')).toBeNull();
    credited();
  });

  it("sends one request for a press, keeps the id until a job answers", async () => {
    let answer: (job: ImportJob) => void = () => {};
    const post = vi.mocked(api.post);
    post.mockRejectedValueOnce(new ApiError(0, "offline", "Could not reach BowerShelf"));
    post.mockImplementationOnce(() => new Promise((done) => (answer = done as never)));
    await open("board_game");
    await type("zyzzyva");
    await press("Preview");
    expect(text()).toContain("Could not reach BowerShelf");
    await press("Preview");
    await press("Preview"); // disabled while the request runs
    expect(post).toHaveBeenCalledTimes(2);
    const [first, second] = post.mock.calls.map(([, body]) => body as Record<string, unknown>);
    expect(second!.id).toBe(first!.id);
    expect(second).toMatchObject({ account: "zyzzyva", owner: "u1", location_id: null });
    current = job({ state: "asking", owner: "u1" });
    await act(async () => answer(current!));
    await settle();
    expect(text()).toContain("Waiting for BoardGameGeek");
    expect(window.location.href).not.toContain("zyzzyva");
    expect(JSON.stringify(window.localStorage)).not.toContain("zyzzyva");
  });

  it("shows the job that another press found at work", async () => {
    vi.mocked(api.post).mockRejectedValueOnce(
      new ApiError(409, "import_running", "Still at work", [], {
        job: job({ state: "details", done: 40, total: 200 }),
      }),
    );
    await open("board_game");
    current = job({ state: "details", done: 40, total: 200 });
    await type("zyzzyva");
    await press("Preview");
    expect(text()).toContain("40 of 200");
    expect(text()).toContain("For Second");
  });

  it.each([
    ["asking", { state: "asking" as const }, "Waiting for BoardGameGeek"],
    ["busy", { state: "asking" as const, pause: 30 }, "Going on in 30 seconds"],
    ["details", { state: "details" as const, done: 40, total: 200 }, "40 of 200"],
  ])("shows a working job: %s", async (_, over, words) => {
    current = job(over);
    await open();
    expect(importer()).toBe("BoardGameGeek");
    for (const expected of [words, "For Second", "You can leave this page", "Stop"]) {
      expect(text()).toContain(expected);
    }
    credited();
  });

  it("leaves another type's job to that type", async () => {
    current = job({ state: "asking" });
    await open("magic");
    expect(importer()).toBe("Moxfield");
    expect(text()).not.toContain("Waiting for BoardGameGeek");
  });

  it("looks again every two seconds, and no more once the page is left", async () => {
    current = job({ state: "asking" });
    await open();
    const before = polls;
    await wait(4000);
    expect(polls).toBe(before + 2);
    current = job({ state: "details", done: 1, total: 2 });
    await wait(2000);
    expect(text()).toContain("1 of 2");
    await act(async () => root.unmount());
    const left = polls;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(polls).toBe(left);
    root = createRoot(box);
  });

  it("stops a job", async () => {
    current = job({ state: "asking" });
    await open();
    await press("Stop");
    expect(api.remove).toHaveBeenCalledWith("/imports/jobs/j1");
    expect(text()).toContain("BoardGameGeek username");
  });

  describe.each(["waited_too_long", "busy", "interrupted"])("a failed job: %s", (code) => {
    it.each(["board_game"])(
      "is selected and says its words when opened for %s",
      async (type) => {
        current = job({ state: "failed", code, message: `Words for ${code}` });
        await open(type);
        expect(importer()).toBe("BoardGameGeek");
        expect(box.querySelector('[role="alert"]')!.textContent).toBe(`Words for ${code}`);
        expect(field("Owner").value).toBe("u2");
        expect(field("Location").value).toBe("shelf");
        credited();
        await press("Dismiss");
        expect(api.remove).toHaveBeenCalledWith("/imports/jobs/j1");
        expect(text()).not.toContain(`Words for ${code}`);
        expect(importer()).toBe("BoardGameGeek");
      },
    );
  });

  it("shows a ready job with its owner and place, and confirms with them", async () => {
    current = job();
    const post = vi.mocked(api.post);
    post.mockResolvedValue({ batch_id: "b", titles_added: 1, added: 1, changed: 0 } as never);
    await open();
    expect(importer()).toBe("BoardGameGeek");
    for (const words of [
      "For Second",
      "A note from the server",
      "you have 1",
      "without a BoardGameGeek ID",
      "Try these again",
      "Start again",
    ]) {
      expect(text()).toContain(words);
    }
    expect(text()).not.toContain("×1");
    expect(text()).not.toContain("Currency");
    expect(field("Location").value).toBe("shelf");
    const ticked = box.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect([...ticked].map((one) => one.checked)).toEqual([true, false, false]);
    credited();
    await press("Import 1 game");
    expect(post).toHaveBeenCalledWith(
      "/imports/jobs/j1/confirm",
      { location_id: "shelf", digest: "d1", add: [1], change: [] },
      { wait: 55_000 },
    );
    expect(text()).toContain("1 added, 0 changed, 1 new title.");
    credited();
  });

  it("says when the place chosen before is gone", async () => {
    current = job({ location_id: "gone" });
    await open();
    expect(field("Location").value).toBe("");
    expect(text()).toContain("The location chosen before is no longer there");
  });

  it("asks for the unmatched again", async () => {
    current = job();
    vi.mocked(api.post).mockResolvedValue(job({ state: "details", done: 3, total: 4 }) as never);
    await open();
    current = job({ state: "details", done: 3, total: 4 });
    await press("Try these again");
    expect(api.post).toHaveBeenCalledWith("/imports/jobs/j1/again");
    expect(text()).toContain("3 of 4");
  });

  it("looks again when something changed since the preview", async () => {
    current = job();
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, "preview_changed", "Changed"));
    await open();
    shown = preview({ digest: "d2", new: [row(1, { have: 1 })] });
    await press("Import 1 game");
    expect(text()).toContain("Something changed since the preview");
    expect(button("Import 0 games")!.disabled).toBe(true);
  });

  it("says nothing of a preview that failed once it has come", async () => {
    current = job();
    let fail = true;
    vi.mocked(api.fetch).mockImplementation(async (path: string) => {
      if (!path.endsWith("/preview")) return current as never;
      if (fail) throw new ApiError(503, "lookup_busy", "Busy for a while");
      return shown as never;
    });
    await open();
    expect(text()).toContain("Busy for a while");
    fail = false;
    await press("Ask for it again");
    expect(text()).toContain("A note from the server");
    expect(text()).not.toContain("Busy for a while");
  });

  it("ends in Imported when a confirm had no answer and was done", async () => {
    current = job();
    vi.mocked(api.post).mockImplementationOnce(async () => {
      current = job({
        state: "done",
        result: { batch_id: "b", titles_added: 2, added: 2, changed: 0 },
      });
      throw new ApiError(0, "no_answer", "No answer");
    });
    await open();
    await press("Import 1 game");
    expect(text()).toContain("2 added, 0 changed, 2 new titles.");
    expect(text()).not.toContain("No answer");
  });

  it("keeps a done job out of the way of a chosen category", async () => {
    const result = { batch_id: "b", titles_added: 1, added: 1, changed: 0 };
    current = job({ state: "done", result });
    await open("magic");
    expect(importer()).toBe("Moxfield");
  });
});
