// @vitest-environment jsdom
// The message with its offer to undo: where it stands, how long, and what is said.
import { act, createElement, Fragment } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Heading } from "../src/parts/Heading";
import { ToastProvider, useToast, type Message } from "../src/parts/Toast";
import { drawing } from "./drawn";

let say: (message: Message) => void;
let page: ReturnType<typeof drawing>;

function Page({ words }: { words: string }) {
  say = useToast();
  return createElement(
    Fragment,
    null,
    createElement(Heading, { children: words }),
    createElement("ul", null, createElement("li", null, createElement("button", null, "A row"))),
  );
}
const draw = (words = "Collection") =>
  page.draw(createElement(ToastProvider, null, createElement(Page, { key: words, words })));

const offer = () => act(() => say({ text: "Deleted One", undo: async () => {} }));
const toast = () => page.box.querySelector(".toast");
const undo = () => toast()?.querySelector("button");
const wait = (seconds: number) => act(() => void vi.advanceTimersByTime(seconds * 1000));

beforeEach(async () => {
  vi.useFakeTimers();
  page = drawing();
  await draw();
});

afterEach(() => {
  page.done();
  vi.useRealTimers();
});

describe("the message", () => {
  it("stands between the heading and the list", () => {
    offer();
    const order = [...page.box.querySelectorAll("h1, button")].map((one) => one.textContent);
    expect(order).toEqual(["Collection", "Undo", "A row"]);
  });

  it("goes after ten seconds", () => {
    offer();
    wait(9.9);
    expect(toast()).not.toBeNull();
    wait(0.2);
    expect(toast()).toBeNull();
  });

  it("stays while the focus is on it, then ten seconds more", () => {
    offer();
    wait(5);
    act(() => undo()!.focus());
    wait(60);
    expect(toast()).not.toBeNull();
    act(() => undo()!.blur());
    wait(9.9);
    expect(toast()).not.toBeNull();
    wait(0.2);
    expect(toast()).toBeNull();
  });

  it("stays while the pointer is on it, then ten seconds more", () => {
    offer();
    const pointer = (type: string) =>
      act(() => void toast()!.dispatchEvent(new MouseEvent(type, { bubbles: true })));
    pointer("pointerover");
    wait(60);
    expect(toast()).not.toBeNull();
    pointer("pointerout");
    wait(9.9);
    expect(toast()).not.toBeNull();
    wait(0.2);
    expect(toast()).toBeNull();
  });

  it("is said once, also when the page changes", async () => {
    offer();
    const said = page.box.querySelector('[role="status"]')!;
    expect(said.textContent).toBe("Deleted One");
    expect(toast()!.querySelector("span")!.getAttribute("aria-hidden")).toBe("true");
    expect(undo()!.getAttribute("aria-describedby")).toBe(said.id);
    wait(4);
    await draw("Bin");
    expect(page.box.querySelector('[role="status"]')).toBe(said);
    expect(page.box.querySelectorAll(".toast")).toHaveLength(1);
    wait(5.9); // what is left of its ten seconds
    expect(toast()).not.toBeNull();
    wait(0.2);
    expect(toast()).toBeNull();
  });

  it("does not take the focus", () => {
    const row = [...page.box.querySelectorAll("button")].at(-1)!;
    row.focus();
    offer();
    expect(document.activeElement).toBe(row);
  });
});
