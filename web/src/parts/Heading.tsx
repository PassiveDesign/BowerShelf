// The one heading of a page: it names the browser's tab, and takes the focus after a move.
import { useEffect, useLayoutEffect, useRef } from "react";

import { usePlace } from "../place";
import { takeFocus } from "../router";

export function Heading({ children }: { children: string }) {
  const { label } = usePlace();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const parts = [children, label, "BowerShelf"].filter(Boolean);
    document.title = [...new Set(parts)].join(" · ");
  }, [children, label]);
  useLayoutEffect(() => {
    if (takeFocus()) heading.current?.focus({ preventScroll: true });
  }, []);
  return (
    <h1 ref={heading} tabIndex={-1}>
      {children}
    </h1>
  );
}
