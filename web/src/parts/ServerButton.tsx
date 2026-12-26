// Changing or deleting what exists needs the server. The controls stay where they are.
import type { ButtonHTMLAttributes } from "react";

import { useLink } from "../local/link";

export const NEEDS = "Needs a connection";

export function ServerButton({ disabled, title, ...rest }: ButtonHTMLAttributes<HTMLButtonElement>) {
  const offline = useLink().state !== "online";
  return (
    <button
      type="button"
      {...rest}
      disabled={offline || disabled}
      title={offline ? NEEDS : title}
    />
  );
}

/** One line for a group of such buttons. */
export function NeedsConnection() {
  return useLink().state === "online" ? null : <p className="muted">{NEEDS}</p>;
}
