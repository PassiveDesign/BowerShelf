// A pretend Steam account and a whole import through the API, for the browser tests.
import { expect } from "@playwright/test";

import type { api } from "./helpers";

/** A number no other test uses. The account ``pretend-<n>`` owns games n001 to n030. */
export const account = () => (Date.now() % 900_000) + 1;
export const app = (n: number, one: number) => n * 1000 + one;

type Server = Awaited<ReturnType<typeof api>>;

/** Bring in what is ticked to begin with, as the person the server object is. */
export async function imported(server: Server, name: string): Promise<void> {
  const id = crypto.randomUUID();
  await server.post("/imports/jobs", {
    id,
    category: "video_game",
    importer: "steam",
    account: name,
    owner: server.user.id,
    agreed: true,
  });
  await expect
    .poll(async () => (await server.get("/imports/jobs/current")).state, { timeout: 90_000 })
    .toBe("ready");
  const preview = await server.get(`/imports/jobs/${id}/preview`);
  const add = [...preview.new, ...preview.joined, ...preview.unmatched]
    .filter((row: { options: unknown[] }) => !row.options.length)
    .map((row: { line: number }) => row.line);
  await server.post(`/imports/jobs/${id}/confirm`, { digest: preview.digest, add });
}
