// "Pick one for me": from the collection and back, with and without a connection.
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { api, dialog, isPhone, named, record, state } from "./helpers";
import { phone, settled, upToDate } from "./offline";

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

const h2 = (page: Page) => page.locator(".title-head h2");
const again = (page: Page) => page.getByRole("button", { name: "Pick again" });
const counted = (page: Page, count: number) =>
  expect(
    page.getByText(`Choosing from ${count} ${count === 1 ? "title" : "titles"}`, { exact: true }),
  ).toBeVisible();
const picker = (tag: string, type = "vinyl") => `/t/${type}/p/pick?q=${encodeURIComponent(tag)}`;

/** Records that only this test's search finds. */
async function shelf(page: Page, info: TestInfo, count: number): Promise<string> {
  const server = await api(page.request);
  const tag = named("Chosen", info);
  for (let number = 1; number <= count; number += 1) {
    await server.post("/titles", record(`${tag} ${number}`));
  }
  return tag;
}

async function shown(page: Page): Promise<string> {
  await expect(h2(page)).toBeVisible();
  return (await h2(page).textContent())!;
}

/** Press Pick again and wait for another title. */
async function another(page: Page): Promise<string> {
  const before = await shown(page);
  await again(page).click();
  await expect(h2(page)).not.toHaveText(before);
  return shown(page);
}

/** What the device remembers: the keys of its picks, and how many showings in all. */
const remembered = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<{ keys: string[]; shown: number }>((done) => {
        const opening = indexedDB.open("bowershelf");
        opening.onsuccess = () => {
          const db = opening.result;
          const store = db.transaction("meta").objectStore("meta");
          const keys = store.getAllKeys();
          const values = store.getAll();
          values.onsuccess = () => {
            const mine = keys.result.map(String).filter((key) => key.startsWith("picks:"));
            const shown = keys.result.reduce<number>((sum, key, at) => {
              if (!String(key).startsWith("picks:")) return sum;
              const counts = Object.values<number>(values.result[at].shown);
              return sum + counts.reduce((a, b) => a + b, 0);
            }, 0);
            db.close();
            done({ keys: mine, shown });
          };
        };
      }),
  );

test("from the collection with its filters, to a title and back", async ({ page, request }, info) => {
  const server = await api(request);
  const tag = await shelf(page, info, 3);
  const rock = record(`${tag} rock`);
  await server.post("/titles", { ...rock, details: { ...rock.details, genres: ["Rock"] } });
  const collection = `/t/vinyl?q=${encodeURIComponent(tag)}&f.genre=Jazz&status=both&sort=year`;

  await page.goto(collection);
  await expect(page.getByText("3 titles", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Pick one for me" }).click();
  await expect(page).toHaveURL(/\/t\/vinyl\/p\/pick\?q=[^&]+&f\.genre=Jazz$/);
  await counted(page, 3);
  const name = await shown(page);

  await page.getByRole("link", { name: "Open" }).click();
  await expect(page.getByRole("heading", { level: 1, name, exact: true })).toBeVisible();
  await page.goBack();
  await expect(h2(page)).toHaveText(name);

  await page.goBack();
  await expect(page).toHaveURL(/status=both&sort=year$/);
  await expect(page.getByRole("heading", { level: 1, name: "Collection" })).toBeVisible();
});

test("the connection goes while the picker is open", async ({ page }, info) => {
  const tag = await shelf(page, info, 6);
  const device = await phone(info);
  try {
    const own = await device.start();
    await settled(own);
    await own.goto(picker(tag));
    await counted(own, 6);
    const seen = [await shown(own)];

    await device.line.cut();
    await again(own).focus();
    for (let turn = 0; turn < 5; turn += 1) {
      const before = seen.at(-1)!;
      await own.keyboard.press("Enter");
      await expect(h2(own)).not.toHaveText(before, { timeout: 30_000 });
      seen.push(await shown(own));
      await expect(again(own)).toBeFocused();
      await expect(again(own)).toBeEnabled();
    }
    expect(new Set(seen).size).toBe(6);
  } finally {
    await device.done();
  }
});

test("the picker opened offline by its address", async ({ page }, info) => {
  const tag = await shelf(page, info, 4);
  const device = await phone(info);
  try {
    const own = await device.start();
    await settled(own);
    await device.line.cut();
    await own.goto(picker(tag));
    await counted(own, 4);
    await expect(h2(own)).toBeVisible();
  } finally {
    await device.done();
  }
});

test("closed and opened again in mid-round", async ({ page }, info) => {
  const tag = await shelf(page, info, 6);
  const device = await phone(info);
  try {
    let own = await device.start();
    await settled(own);
    await own.goto(picker(tag));
    const seen = [await shown(own), await another(own), await another(own)];
    await expect.poll(async () => (await remembered(own)).shown).toBe(3);

    await device.close();
    own = await device.start();
    await settled(own);
    await own.goto(picker(tag));
    seen.push(await shown(own), await another(own), await another(own));
    expect(new Set(seen).size).toBe(6);
    const starting = own.getByText("Everything that matches has been shown. Starting again.", {
      exact: true,
    });
    await expect(starting).toHaveCount(0);
    await another(own);
    await expect(starting).toBeVisible();
  } finally {
    await device.done();
  }
});

test.describe("signed out and in", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("signing out forgets what was shown", async ({ page }, info) => {
    const signIn = async () => {
      await page.getByLabel("Username").fill("first");
      await page.getByLabel("Password").fill(process.env.E2E_PASSPHRASE!);
      await page.getByLabel("Password").press("Enter");
      await expect(page.getByRole("heading", { name: "Sign in" })).toHaveCount(0);
      await page.goto("/"); // signed in again where one signed out: the copy's state is on Home
      await upToDate(page);
    };
    await page.goto("/");
    await signIn();
    const tag = await shelf(page, info, 2);
    await page.goto(picker(tag));
    await shown(page);
    await expect.poll(async () => (await remembered(page)).keys.length).toBe(1);

    await page.goto("/settings");
    await page.getByRole("button", { name: "Sign out" }).click();
    const asked = dialog(page, "Sign out?");
    await expect(page.getByRole("heading", { name: "Sign in" }).or(asked)).toBeVisible();
    if (await asked.isVisible()) await asked.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await signIn();
    expect((await remembered(page)).keys).toEqual([]);
  });
});

test("players, time, skipped games and expansions", async ({ page, request }, info) => {
  const server = await api(request);
  const tag = named("Played", info);
  const games: [string, object][] = [
    ["fits", { min_players: 2, max_players: 4, play_time: 30 }],
    ["no most", { min_players: 2, play_time: 30 }],
    ["no time", { min_players: 2, max_players: 4 }],
    ["more", { min_players: 2, max_players: 4, play_time: 30, expansion_of: "Base One" }],
    ["long", { min_players: 2, max_players: 4, play_time: 200 }],
  ];
  for (const [name, details] of games) {
    const copies = [{ owner: "shared" }];
    await server.post("/titles", { category: "board_game", name: `${tag} ${name}`, details, copies });
  }
  await page.goto(picker(tag, "board_game"));
  await counted(page, 4);
  const expansion = page.getByText("1 expansion matches too. They are never picked.");
  await expect(expansion).toBeVisible();

  await page.getByRole("combobox", { name: "Players" }).selectOption("3");
  await page.getByRole("combobox", { name: "Time available" }).selectOption("60");
  await counted(page, 1);
  await expect(h2(page)).toHaveText(`${tag} fits`);
  await expect(
    page.getByText("2 titles skipped: they do not say the number of players or the play time."),
  ).toBeVisible();
  await expect(expansion).toBeVisible();

  // The same games on Collection, which lists expansions too.
  await page.goto(`/t/board_game?q=${encodeURIComponent(tag)}&f.players=3&f.time=60`);
  await expect(page.getByText("2 titles", { exact: true })).toBeVisible();
  if (isPhone(page)) await expect(page.getByRole("button", { name: "Filters (2)" })).toBeVisible();
});

test("nothing matches", async ({ page }) => {
  await page.goto(picker("zzzzqqq"));
  await expect(page.getByRole("heading", { level: 2, name: "Nothing matches" })).toBeVisible();
  await expect(again(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Clear the filters" }).click();
  await expect(page).toHaveURL(/\/t\/vinyl\/p\/pick$/);
});

test("MTG has no picker", async ({ page }) => {
  await page.goto("/t/magic");
  await expect(page.getByRole("heading", { level: 1, name: "Collection" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Pick one for me" })).toHaveCount(0);
  await page.goto("/t/magic/p/pick");
  await expect(page.getByRole("heading", { level: 1, name: "There is nothing here" })).toBeVisible();
});

test("nothing moves", async ({ page }, info) => {
  const tag = await shelf(page, info, 2);
  for (const reducedMotion of ["reduce", "no-preference"] as const) {
    await page.emulateMedia({ reducedMotion });
    await page.goto(picker(tag));
    await another(page);
    expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
  }
});
