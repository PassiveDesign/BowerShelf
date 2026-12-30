// The one heading of a page: it names the browser's tab, and takes the focus after a move.
import { useEffect, useLayoutEffect, useRef } from "react";

import { usePlace } from "../place";
import { passFocus, takeFocus } from "../router";
import { useToastPlace } from "./Toast";

export function Heading({ children }: { children: string }) {
  const { label } = usePlace();
  const message = useToastPlace();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const parts = [children, label, "BowerShelf"].filter(Boolean);
    document.title = [...new Set(parts)].join(" · ");
  }, [children, label]);
  useLayoutEffect(() => {
    const own = heading.current;
    if (takeFocus()) own?.focus({ preventScroll: true });
    // Replaced while it has the focus, as "Loading…" is: the next heading takes it.
    return () => {
      if (document.activeElement === own) passFocus();
    };
  }, []);
  return (
    <>
      <h1 ref={heading} tabIndex={-1}>
        {children}
      </h1>
      <div className="toast-place" ref={message} />
    </>
  );
}
