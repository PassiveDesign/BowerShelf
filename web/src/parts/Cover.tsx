import { useState } from "react";

import type { CoverRef } from "../api/types";
import { useLink } from "../local/link";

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
  const { version } = useLink();
  // What did not load is tried again once the connection changes.
  const [failed, setFailed] = useState<{ version: number; urls: string[] }>({ version, urls: [] });
  const broken = failed.version === version ? failed.urls : [];
  const className = large ? "cover large" : "cover";
  const path = cover ? `/api/v1/${FOLDERS[cover.type]}/${cover.id}?size=` : null;
  // Offline only the small picture is held, so it stands in for the large one.
  const sources = path
    ? [...(large ? [`${path}large`] : []), `${path}small`]
    : live
      ? [live]
      : [];
  const src = sources.find((url) => !broken.includes(url));
  if (src) {
    const whole = cover?.type !== "photo";
    return (
      <img
        className={whole ? `${className} whole` : className}
        src={src}
        alt={`Cover of ${name}`}
        loading="lazy"
        onError={() => setFailed({ version, urls: [...broken, src] })}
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
