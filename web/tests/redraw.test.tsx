// @vitest-environment jsdom
// A page draws itself again for many reasons. What was asked for, and what was said, stays.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../src/api/client";
import type { Candidate, Comparison, ScanReply } from "../src/api/types";
import { forgetAsked } from "../src/scan/ask";
import { Result } from "../src/scan/Result";

vi.mock("../src/session", () => ({
  useSession: () => ({
    categories: [
      { key: "vinyl", label: "Vinyl", lookups: [{ key: "discogs", compare: true }] },
      { key: "video_game", label: "Video games", lookups: [{ key: "igdb" }] },
    ],
  }),
}));

const candidate = (ref: string): Candidate => ({
  ref,
  name: `Album ${ref}`,
  detail: "",
  link: `https://example.test/${ref}`,
  image: null,
  categories: ["vinyl"],
});
const reply = (matches: number, over: Partial<ScanReply> = {}): ScanReply => ({
  code: "4006381333931",
  remembered: [],
  found: [
    {
      lookup: "discogs",
      label: "Discogs",
      categories: ["vinyl"],
      candidates: Array.from({ length: matches }, (_, place) => candidate(`A${place + 1}`)),
      more: false,
      problem: null,
    },
  ],
  shop: null,
  by_title: [],
  ...over,
});
const held = (ref: string): Comparison => ({
  ref,
  year: null,
  date: "",
  country: "Nowhere",
  format: "Vinyl, LP",
  companies: [],
  codes: [{ text: `CODE-${ref}`, where: "", kind: "Matrix / Runout" }],
  notes: "",
});

let box: HTMLDivElement;
let root: Root;
let waiting: { ref: string; answer: () => void }[];

const settle = () => act(() => new Promise<void>((done) => setTimeout(done)));
// New callbacks each time, as a page that draws itself again hands over.
const draw = (scan: ScanReply) =>
  act(async () => root.render(createElement(Result, { reply: scan, go: () => {}, onAgain() {} })));
const answerAll = async () => {
  while (waiting.length) {
    waiting.shift()!.answer();
    await settle();
  }
};

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  waiting = [];
  vi.spyOn(api, "post").mockImplementation(
    (_, body) =>
      new Promise((done) => {
        const { ref } = body as { ref: string };
        waiting.push({ ref, answer: () => done(held(ref) as never) });
      }),
  );
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
});

afterEach(async () => {
  await act(async () => root.unmount());
  box.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const asked = () => vi.mocked(api.post).mock.calls.map(([, body]) => (body as { ref: string }).ref);

describe("a scan's answer that is drawn again", () => {
  it("asks for each match's details once", async () => {
    const scan = reply(9);
    await draw(scan);
    for (let turn = 0; turn < 3; turn += 1) {
      await settle();
      await draw(scan);
    }
    await answerAll();
    await draw(scan);
    await settle();
    expect(asked()).toEqual(scan.found[0]!.candidates.map((item) => item.ref));
    expect(box.textContent).toContain("Details for 9 of 9");
  });

  it("keeps a press of Show details that is on its way", async () => {
    const scan = reply(13);
    await draw(scan);
    const show = box.querySelector<HTMLButtonElement>('[aria-label="Show details: Album A2"]')!;
    await act(async () => show.click());
    await settle();
    await draw(scan);
    await answerAll();
    expect(asked()).toEqual(["A2"]);
    expect(box.textContent).toContain("CODE-A2");
  });

  it("takes the shop's answer from a newer reply over an older one", async () => {
    const shop = { asked: false, label: "UPCitemdb", title: "", problem: null };
    const by_title = [{ category: "video_game", lookup: "igdb", label: "IGDB" }];
    await draw(reply(0, { shop, by_title }));
    expect(box.textContent).toContain("Is it one of these?");
    await draw(reply(0, { shop: { ...shop, asked: true, title: "Invented Quest" }, by_title }));
    expect(box.querySelector<HTMLInputElement>('input[type="search"]')!.value).toBe(
      "Invented Quest",
    );
  });
});

describe("the lists for a shop title", () => {
  const by_title = [
    { category: "video_game", lookup: "igdb", label: "IGDB" },
    { category: "vinyl", lookup: "discogs", label: "Discogs" },
  ];
  const shop = { asked: true, label: "UPCitemdb", title: "Invented Quest", problem: null };
  let searches: {
    category: string;
    text: string;
    answer: (name: string) => void;
    refuse: () => void;
  }[];

  beforeEach(() => {
    forgetAsked();
    searches = [];
    vi.mocked(api.post).mockImplementation(
      (_, body) =>
        new Promise((done, fail) => {
          const { category, text } = body as { category: string; text: string };
          searches.push({
            category,
            text,
            answer: (name) =>
              done({ candidates: [{ ...candidate(name), name }], more: false } as never),
            refuse: () => fail(new ApiError(503, "lookup_busy", "Busy for a while")),
          });
        }),
    );
  });

  const list = (name: string) => box.querySelector(`section[aria-label="${name}"]`)?.textContent;
  const press = (name: string) =>
    act(async () =>
      [...box.querySelectorAll("button")].find((one) => one.textContent === name)!.click(),
    );
  const type = (words: string) =>
    act(async () => {
      const input = box.querySelector<HTMLInputElement>('input[type="search"]')!;
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, words);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });

  it("searches each once however often the page is drawn", async () => {
    const scan = reply(0, { shop, by_title });
    for (let turn = 0; turn < 3; turn += 1) {
      await draw(scan);
      await settle();
    }
    expect(searches.map((one) => one.category)).toEqual(["video_game", "vinyl"]);
    expect(list("Video games")).toContain("Looking on IGDB…");
  });

  it("searches again for a new answer with the same shop title", async () => {
    await draw(reply(0, { shop, by_title }));
    await act(async () => searches[0]!.answer("Old"));
    await act(async () => searches[1]!.answer("Old"));
    expect(list("Vinyl")).toContain("Old");
    forgetAsked(); // as asking about the code again does
    await draw(reply(0, { shop, by_title }));
    await settle();
    expect(searches).toHaveLength(4);
    expect(list("Vinyl")).not.toContain("Old");
  });

  it("leaves the other list when one fails, and searches one category again", async () => {
    await draw(reply(0, { shop, by_title }));
    await act(async () => searches[0]!.refuse());
    await act(async () => searches[1]!.answer("Record One"));
    expect(list("Video games")).toContain("Busy for a while");
    expect(list("Vinyl")).toContain("Record One");
    await type("Towers");
    await press("Video games");
    expect(searches).toHaveLength(3);
    await act(async () => searches[2]!.answer("Game Two"));
    expect(list("Video games")).toContain("Searched for “Towers”");
    expect(list("Video games")).toContain("Game Two");
    expect(list("Vinyl")).toContain("Searched for “Invented Quest”");
    expect(list("Vinyl")).toContain("Record One");
  });

  it("does not show a late reply to older words", async () => {
    await draw(reply(0, { shop: { ...shop, categories: ["video_game"] }, by_title }));
    expect(list("Vinyl")).toBeUndefined();
    await type("Towers");
    await press("Video games");
    await act(async () => searches[1]!.answer("New words"));
    await act(async () => searches[0]!.answer("Old words"));
    expect(list("Video games")).toContain("New words");
    expect(list("Video games")).not.toContain("Old words");
  });
});
