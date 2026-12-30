// @vitest-environment jsdom
// A page's heading names the browser's tab, and takes the focus after a move.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { Heading } from "../src/parts/Heading";
import { placeOf, PlaceContext } from "../src/place";
import { navigate, takeFocus } from "../src/router";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let box: HTMLDivElement;
let root: Root;

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  takeFocus();
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
});

afterEach(() => {
  act(() => root.unmount());
  box.remove();
});

const draw = (words: string, type: string | null = null) =>
  act(() =>
    root.render(
      createElement(
        PlaceContext.Provider,
        { value: placeOf(type, [{ key: "k", label: "Vinyl" } as never]) },
        createElement(Heading, { key: window.location.pathname, children: words }),
      ),
    ),
  );

describe("a page's heading", () => {
  it("takes the focus after a page change", () => {
    navigate("/bin");
    draw("Bin");
    expect(document.activeElement?.textContent).toBe("Bin");
    expect(document.title).toBe("Bin · BowerShelf");
  });

  it("does not take it on the first page or when only the search changes", () => {
    draw("Home");
    expect(document.activeElement).toBe(document.body);
    navigate("/?q=a");
    draw("Home");
    navigate("/?q=ab", { replace: true });
    draw("Home");
    expect(document.activeElement).toBe(document.body);
  });

  it("passes the focus to the next when it goes while having it", () => {
    navigate("/bin");
    draw("Loading…");
    expect(document.activeElement?.textContent).toBe("Loading…");
    act(() => root.render(createElement(Heading, { key: "next", children: "Loaded" })));
    expect(document.activeElement?.textContent).toBe("Loaded");
  });

  it("names the type, and says no word twice", () => {
    draw("Collection", "k");
    expect(document.title).toBe("Collection · Vinyl · BowerShelf");
    draw("Vinyl", "k");
    expect(document.title).toBe("Vinyl · BowerShelf");
  });
});
