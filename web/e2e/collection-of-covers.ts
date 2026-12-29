// One title of each category on the server that stores covers, and a record with an album cover.
import { expect } from "@playwright/test";

import type { api } from "./helpers";

type Server = Awaited<ReturnType<typeof api>>;

export interface Made {
  id: string;
  name: string;
  category: string;
}

/** The last digit of a Discogs number says how the pretend services find its cover. */
export async function title(
  server: Server,
  category: string,
  name: string,
  details: object,
  copy: object = {},
): Promise<Made> {
  const copies = [{ owner: "shared", details: copy }];
  const made = await server.post("/titles", { category, name, details, copies });
  return { id: made.id, name, category };
}

/** The id of the stored cover, once the server has it. */
export async function stored(server: Server, made: Made): Promise<string> {
  let id = "";
  await expect
    .poll(
      async () => {
        const { cover } = await server.get(`/titles/${made.id}`);
        id = cover?.type === "cover" ? cover.id : "";
        return id;
      },
      { timeout: 120_000, message: `a stored cover for ${made.name}` },
    )
    .not.toBe("");
  return id;
}

/** `base` keeps the ids of one run apart from another's: a multiple of 100. */
export async function collection(server: Server, mark: string, base: number) {
  const card = `00000000-0000-4000-8000-${String(base + 1).padStart(12, "0")}`;
  return {
    vinyl: await title(server, "vinyl", `${mark} vinyl`, { discogs_id: base + 1 }),
    cd: await title(server, "cd", `${mark} cd`, { discogs_id: base + 11 }),
    book: await title(server, "book", `${mark} book`, { open_library_id: `OL${base + 1}M` }),
    game: await title(server, "board_game", `${mark} board game`, { bgg_id: base + 1 }),
    card: await title(
      server,
      "magic",
      `${mark} card`,
      { set_code: "inv", collector_number: "1", scryfall_id: card },
      { finish: "nonfoil" },
    ),
    album: await title(server, "vinyl", `${mark} album`, { discogs_id: base + 2 }),
    video: await title(server, "video_game", `${mark} video game`, { platform: "Console One" }),
  };
}
