// Acceptance 8 and requirement 35: the web app of v1.5.0 against this server, and then the
// change to this version's app. The server "old" serves the folder this test fills.
import { cpSync, readdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { expect, request as requests, test, type Page } from "@playwright/test";

import { api, named, openAdd, record, state, url } from "./helpers";
import { phone, settled, upToDate } from "./offline";
import { account, app, imported } from "./steam";

test.setTimeout(240_000);

/** Make the served folder hold this build and nothing else. */
function serve(build: string): void {
  const served = process.env.E2E_OLD_WEB!;
  for (const one of readdirSync(served)) rmSync(join(served, one), { recursive: true });
  cpSync(build, served, { recursive: true });
}

async function addOffline(page: Page, name: string): Promise<void> {
  await openAdd(page, "Vinyl");
  await page.getByLabel("Title (required)").fill(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

test("@old-app v1.5.0's app loses nothing against this server", async ({}, info) => {
  serve(process.env.E2E_OLD_DIST!);
  const home = await api(
    await requests.newContext({ baseURL: url("old"), storageState: state("old", "first") }),
  );
  const made = await home.post("/titles", record(named("Known", info)));
  const game = await home.post("/titles", {
    category: "video_game",
    name: named("Known Quest", info),
    details: { platform: "Console One" },
    copies: [{ owner: "shared" }],
  });
  const count = async (name: string) =>
    (await home.get(`/titles?q=${encodeURIComponent(name)}`)).total as number;
  const first = named("Added By Old", info);
  const second = named("Waiting In Old", info);

  const device = await phone(info, "old");
  let page = await device.start();
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  await settled(page);
  // A program records a play while the old app is open: a field it has never heard of.
  const board = await home.post("/titles", {
    category: "board_game",
    name: named("Known Game", info),
    details: {},
    copies: [{ owner: "shared" }],
  });
  const keeper = named("Tiebreaker", info);
  const { key } = await home.post("/keys", { name: keeper, permissions: ["record"] });
  const program = await requests.newContext({
    baseURL: url("old"),
    extraHTTPHeaders: { Authorization: `Bearer ${key}` },
  });
  const sent = await program.post("/api/v1/app/plays", {
    data: {
      id: crypto.randomUUID(),
      title_id: board.id,
      played_on: "2025-11-03",
      user_ids: [home.user.id],
    },
  });
  expect(sent.status()).toBe(201);
  await program.dispose();
  await page.goto("/");
  await upToDate(page);
  await page.goto(`/title/${board.id}`);
  await expect(page.locator("section.plays li.play")).toContainText("3 Nov 2025");
  await expect(page.locator("section.plays li.play")).toContainText("First");
  expect(errors).toEqual([]);
  await page.goto("/");
  // Other records arrive in the feed.
  await home.post("/plays", { title_id: made.id, played_on: "2025-11-02" });
  const put = async (path: string, data: object) => {
    const session = await (await home.raw.get("/api/v1/session")).json();
    const response = await home.raw.put(`/api/v1${path}`, {
      headers: { "X-BowerShelf-CSRF": session.csrf_token },
      data,
    });
    expect(response.ok(), `${response.status()} ${path}`).toBe(true);
  };
  await put(`/titles/${made.id}/rating`, { version: 0, half_stars: 9 });
  await put(`/titles/${game.id}/status`, { version: 0, status: "active" });
  // Playing times and digital copies too, which an import makes.
  const n = account();
  await imported(home, `pretend-${n}`);
  await page.goto("/");
  await upToDate(page);

  await device.line.cut();
  await addOffline(page, first);
  await device.line.mend();
  await page.goto("/");
  await upToDate(page);
  await expect.poll(() => count(first)).toBe(1);

  await device.line.cut();
  await addOffline(page, second);
  await device.close();

  serve(process.env.E2E_NEW_DIST!);
  await device.line.mend();
  page = await device.start();
  await page.goto("/");
  await expect(page.getByText("A new version is ready")).toBeVisible({ timeout: 90_000 });
  await page.getByRole("button", { name: "Reload" }).click();
  await upToDate(page);
  await expect(page.getByText("A new version is ready")).toHaveCount(0);
  await expect.poll(() => count(second)).toBe(1);
  expect(await count(first)).toBe(1);

  // All of it is on the phone, read with no connection.
  await device.line.cut();
  await page.goto(`/title/${board.id}`);
  await expect(page.locator("section.plays li.play")).toContainText(`From the app ${keeper}`);
  await page.goto(`/title/${made.id}`);
  await expect(page.locator("section.plays li.play")).toContainText("2 Nov 2025");
  await expect(page.getByText("4 and a half stars").first()).toBeVisible();
  await page.goto(`/title/${game.id}`);
  await expect(page.getByRole("button", { name: "My status: Active" })).toBeVisible();
  const brought = await home.get(`/titles?category=video_game&q=Pretend+Steam+${app(n, 1)}`);
  await page.goto(`/title/${brought.items[0].id}`);
  await expect(page.getByText(/1\.5 hours.*from Steam/)).toBeVisible();
  await device.done();
});
