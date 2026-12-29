// Draw a component in jsdom, for the tests that need effects.
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

export function drawing() {
  const box = document.body.appendChild(document.createElement("div"));
  const root: Root = createRoot(box);
  const draw = async (node: ReactNode) => {
    await act(async () => root.render(node));
    await act(async () => {});
  };
  return {
    box,
    draw,
    text: () => box.textContent ?? "",
    links: (within = "") =>
      [...box.querySelectorAll<HTMLAnchorElement>(`${within} a`)].map((link) => [
        link.textContent,
        link.getAttribute("href"),
      ]),
    press: async (element: Element | null | undefined) => {
      if (!element) throw new Error("Nothing to press");
      await act(async () => (element as HTMLElement).click());
      await act(async () => {});
    },
    done: () => {
      act(() => root.unmount());
      box.remove();
    },
  };
}
