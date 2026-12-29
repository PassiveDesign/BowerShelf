// @vitest-environment jsdom
// The Scan page's own address keeps the type it was opened in.
import { act, createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { placeOf, PlaceContext } from "../src/place";
import { useRoute } from "../src/router";
import { Scan } from "../src/screens/Scan";
import { drawing } from "./drawn";

const seen = vi.hoisted(() => ({ type: "" as string | undefined }));
vi.mock("../src/scan/Camera", () => ({
  cameraMissing: () => "",
  Camera: ({ onCode }: { onCode: (code: string) => void }) =>
    createElement("button", { type: "button", onClick: () => onCode("4006381333931") }, "Read"),
}));
vi.mock("../src/scan/detector", () => ({ makeDetector: async () => ({ detect: async () => [] }) }));
vi.mock("../src/scan/Found", () => ({
  Found: ({ type }: { type?: string }) => {
    seen.type = type;
    return null;
  },
}));

function Page({ type }: { type: string | null }) {
  const route = useRoute();
  return createElement(
    PlaceContext.Provider,
    { value: placeOf(type) },
    createElement(Scan, { query: route.query }),
  );
}

let page: ReturnType<typeof drawing>;
beforeEach(() => (page = drawing()));
afterEach(() => page.done());

const address = () => window.location.pathname + window.location.search;
const button = (words: string) =>
  [...page.box.querySelectorAll("button")].find((one) => one.textContent === words);

async function type(words: string) {
  const input = page.box.querySelector<HTMLInputElement>('input[aria-label="Barcode"]')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, words);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await page.press(button("Look up"));
}

describe("the Scan page", () => {
  it("keeps the type when a code is read, typed or cleared", async () => {
    window.history.replaceState(null, "", "/t/vinyl/scan");
    const length = window.history.length;
    await page.draw(createElement(Page, { type: "vinyl" }));
    await page.press(button("Read"));
    expect(address()).toBe("/t/vinyl/scan?code=4006381333931");
    expect(seen.type).toBe("vinyl");
    await page.press(button("Scan another"));
    expect(address()).toBe("/t/vinyl/scan");
    await type("4006381333931");
    expect(address()).toBe("/t/vinyl/scan?code=4006381333931");
    expect(window.history.length).toBe(length);
  });

  it("stays at /scan outside a type", async () => {
    window.history.replaceState(null, "", "/scan");
    await page.draw(createElement(Page, { type: null }));
    await page.press(button("Read"));
    expect(address()).toBe("/scan?code=4006381333931");
    expect(seen.type).toBeUndefined();
  });
});
