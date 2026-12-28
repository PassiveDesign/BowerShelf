// The small picture of every cover, kept so that the collection has them offline.
import { PICTURES } from "./copy";
import { coverOf } from "./answers";
import { lost } from "./reach";
import type { Snapshot } from "./snapshot";

const AT_ONCE = 4;
const FOLDERS = { photo: "photos", cover: "covers" } as const;

/** False when the phone had no room for them all. Without a cache (plain HTTP): nothing. */
export async function keepPictures(held: Snapshot): Promise<boolean> {
  if (typeof caches === "undefined") return true;
  const cache = await caches.open(PICTURES);
  const have = new Set((await cache.keys()).map((request) => new URL(request.url).pathname));
  const wanted: string[] = [];
  for (const title of held.titles.values()) {
    const cover = coverOf(held, title);
    if (!cover) continue;
    const path = `/api/v1/${FOLDERS[cover.type]}/${cover.id}`;
    if (!(await cache.match(`${path}?size=small`))) wanted.push(`${path}?size=small`);
  }

  let full = false;
  async function fetchNext(): Promise<void> {
    for (let address = wanted.pop(); address && !full; address = wanted.pop()) {
      try {
        const response = await fetch(address, { credentials: "same-origin" });
        if (response.status === 200) await cache.put(address, response);
      } catch (error) {
        // Anything else is tried again at the next sync.
        if ((error as Error).name === "QuotaExceededError") full = true;
        else await lost();
      }
    }
  }
  await Promise.all(Array.from({ length: AT_ONCE }, fetchNext));

  // Pictures of photos and covers that are gone.
  const live = new Set<string>();
  for (const photos of held.photosOf.values()) {
    for (const photo of photos) live.add(`/api/v1/photos/${photo.id}`);
  }
  for (const cover of held.coverOf.values()) live.add(`/api/v1/covers/${cover.id}`);
  for (const request of await cache.keys()) {
    const path = new URL(request.url).pathname;
    if (have.has(path) && !live.has(path)) await cache.delete(request);
  }
  return !full;
}
