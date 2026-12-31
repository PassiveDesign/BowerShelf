// Make the two people on each server, keep their sessions, and fill the large one.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { request } from "@playwright/test";

import { folder, state, url, type Server } from "./helpers";

/** The two people on a server, or only the first: how one person's screens look. */
async function prepare(server: Server): Promise<void> {
  const passphrase = process.env.E2E_PASSPHRASE!;
  const first = await request.newContext({ baseURL: url(server) });
  const made = await first.post("/api/v1/setup", {
    headers: { "X-BowerShelf-CSRF": "1" },
    data: {
      code: process.env[`E2E_${server.toUpperCase()}_CODE`],
      username: "first",
      display_name: "First",
      password: passphrase,
    },
  });
  if (!made.ok()) throw new Error(`${server}: setup answered ${made.status()}`);
  const { csrf_token: csrf } = await made.json();
  await first.storageState({ path: state(server, "first") });
  if (server === "alone") return void (await first.dispose());
  const added = await first.post("/api/v1/users", {
    headers: { "X-BowerShelf-CSRF": csrf },
    data: { username: "second", display_name: "Second", password: passphrase },
  });
  if (!added.ok()) throw new Error(`${server}: adding a person answered ${added.status()}`);

  const second = await request.newContext({ baseURL: url(server) });
  const signed = await second.post("/api/v1/session", {
    headers: { "X-BowerShelf-CSRF": "1" },
    data: { username: "second", password: passphrase },
  });
  if (!signed.ok()) throw new Error(`${server}: sign-in answered ${signed.status()}`);
  await second.storageState({ path: state(server, "second") });
  await first.dispose();
  await second.dispose();
}

export default async function globalSetup(): Promise<void> {
  mkdirSync(folder, { recursive: true });
  const servers = ["main", "unknown", "big", "vendors", "covers", "old", "alone", "games"] as const;
  for (const server of servers) {
    await prepare(server);
  }
  const seed = readFileSync(fileURLToPath(new URL("../../scripts/ci/seed.py", import.meta.url)));
  for (const [container, what] of [
    [process.env.E2E_BIG_CONTAINER!, "big"],
    [process.env.E2E_GAMES_CONTAINER!, "games"],
  ] as const) {
    execFileSync("docker", ["exec", "-i", "-u", "12345:23456", container, "python", "-", what], {
      input: seed,
      stdio: ["pipe", "inherit", "inherit"],
    });
  }
}
