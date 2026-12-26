import { useState } from "react";

import type { CoverRef } from "../api/types";

const FOLDERS = { photo: "photos", cover: "covers" } as const;

/**
 * A stored picture, a vendor's picture shown while online, or a tile with the title and its
 * creators. A vendor's picture is shown whole: it may not be cropped.
 */
export function Cover({
  cover,
  live,
  name,
  creators,
  large = false,
}: {
  cover: CoverRef | null;
  live?: string | null;
  name: string;
  creators?: string;
  large?: boolean;
}) {
  const [failed, setFailed] = useState("");
  const className = large ? "cover large" : "cover";
  const stored = cover
    ? `/api/v1/${FOLDERS[cover.type]}/${cover.id}?size=${large ? "large" : "small"}`
    : null;
  const src = stored ?? (live && live !== failed ? live : null);
  if (src) {
    const whole = cover?.type !== "photo";
    return (
      <img
        className={whole ? `${className} whole` : className}
        src={src}
        alt={`Cover of ${name}`}
        loading="lazy"
        onError={stored ? undefined : () => setFailed(src)}
      />
    );
  }
  return (
    <span className={`${className} tile`} aria-hidden="true">
      <b>{name}</b>
      {creators ? <span>{creators}</span> : null}
    </span>
  );
}
