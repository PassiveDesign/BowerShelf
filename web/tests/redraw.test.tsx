// @vitest-environment jsdom
// A page draws itself again for many reasons. What was asked for, and what was said, stays.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../src/api/client";
import type { Candidate, Comparison, ScanReply } from "../src/api/types";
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
