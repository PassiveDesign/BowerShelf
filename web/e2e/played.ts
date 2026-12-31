// Titles that have been played, rated and given a status, for the screens that show them.
import { expect, request as requests, type APIRequestContext } from "@playwright/test";

import { api, record, state, url, type Server } from "./helpers";

export interface Played {
  record: string;
  game: string;
  tag: string; // in the name of every title made here, and of no other
}

async function put(request: APIRequestContext, path: string, data: object): Promise<void> {
  const session = await (await request.get("/api/v1/session")).json();
  const headers = { "X-BowerShelf-CSRF": session.csrf_token as string };
  const response = await request.put(`/api/v1${path}`, { headers, data });
  expect(response.ok(), `${response.status()} ${path}`).toBe(true);
}

/**
 * A record with plays and games with statuses, said by the first person and, when `people` is
 * two, by the second as well, differently. One game has no status, one was played since it
 * went to the Backlog.
 */
export async function played(server: Server, people: "one" | "two"): Promise<Played> {
  const open = (who: "first" | "second") =>
    requests.newContext({ baseURL: url(server), storageState: state(server, who) });
  const request = await open("first");
  const first = await api(request);
  const tag = `Spun-${Date.now().toString(36)}`;
  const game = async (name: string, status?: string) => {
    const made = await first.post("/titles", {
      category: "video_game",
      name: `${tag} ${name}`,
      year: 2001,
      details: { platform: "Console One" },
      copies: [{ owner: "shared" }],
    });
    if (status) await put(request, `/titles/${made.id}/status`, { version: 0, status });
    return made.id as string;
  };
  const made = await first.post("/titles", record(`${tag} Album`));
  const quest = await game("Quest", "finished");
  await game("Unsorted Voyage");
  const backlog = await game("Waiting Tale", "backlog");
  // "Played since" is told by times kept to the second.
  await new Promise((done) => setTimeout(done, 1100));
  await first.post("/plays", { title_id: backlog });
  await first.post("/plays", { title_id: quest, played_on: "2025-12-20" });
  await first.post("/plays", { title_id: made.id, played_on: "2025-11-02" });
  await put(request, `/titles/${made.id}/rating`, { version: 0, half_stars: 7 });
  await put(request, `/titles/${quest}/rating`, { version: 0, half_stars: 9 });

  if (people === "two") {
    const other = await open("second");
    const second = await api(other);
    await second.post("/plays", { title_id: made.id, played_on: "2025-12-24" });
    await first.post("/plays", {
      title_id: made.id,
      played_on: "2025-10-10",
      user_ids: [first.user.id, second.user.id],
    });
    await put(other, `/titles/${made.id}/rating`, { version: 0, half_stars: 4 });
    await put(other, `/titles/${quest}/status`, { version: 0, status: "shelved" });
    await other.dispose();
  }
  await request.dispose();
  return { record: made.id as string, game: quest, tag };
}
