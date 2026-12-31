// Acceptance 1 and 2: playing, rating and statuses, by two people, and a play made offline.
import { expect, request as requests, test, type Page, type TestInfo } from "@playwright/test";

import { api, dialog, named, record, state } from "./helpers";
import { copied, phone, settled, upToDate } from "./offline";

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

/** Someone's view of the server, apart from the browser under test. */
async function server(info: TestInfo, who: "first" | "second" = "first") {
  const context = await requests.newContext({
    baseURL: info.project.use.baseURL,
    storageState: state("main", who),
  });
  return api(context);
}

const plays = (page: Page) => page.locator("section.plays li.play");
const button = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name, exact: typeof name === "string" }).first();

test("plays are recorded, changed and deleted, and both people see them", async (
  { page, browser, contextOptions },
  info,
) => {
  const home = await server(info);
  const name = named("Played Record", info);
  const made = await home.post("/titles", record(name));
  await copied(page, `/title/${made.id}`);
  await expect(page.getByText("No plays yet")).toBeVisible();

  await button(page, "Played").click();
  await expect(plays(page)).toHaveCount(1);
  await expect(page.getByText(/^Last played .* by First\. 1 play: First 1$/)).toBeVisible();
  await button(page, "Undo").click();
  await expect(plays(page)).toHaveCount(0);

  // Another day, and both people.
  await button(page, "Another day or people").click();
  const sheet = dialog(page, "Another day or people");
  await sheet.getByLabel("Date").fill("2025-03-04");
  await sheet.getByLabel("Second").check();
  await sheet.getByRole("button", { name: "Save" }).click();
  await expect(sheet).toHaveCount(0);
  await expect(plays(page)).toHaveCount(1);
  await expect(page.locator("section.plays")).toContainText("by First and Second");

  await button(page, /^Edit the play of/).click();
  const edit = dialog(page, "Edit play");
  await edit.getByLabel("Date").fill("2025-03-05");
  await edit.getByLabel("First").uncheck();
  await edit.getByRole("button", { name: "Save" }).click();
  await expect(edit).toHaveCount(0);
  await expect(plays(page)).toContainText("5 Mar 2025");
  await expect(plays(page)).not.toContainText("First");

  await button(page, /^Delete the play of/).click();
  await dialog(page, "Delete this play?").getByRole("button", { name: "Delete" }).click();
  await expect(plays(page)).toHaveCount(0);
  await button(page, "Undo").click();
  await expect(plays(page)).toHaveCount(1);

  // The other person sees the play and can change it, as any shared record.
  const other = await browser.newContext({
    ...contextOptions,
    ...info.project.use,
    storageState: state("main", "second"),
  });
  const theirs = await other.newPage();
  await copied(theirs, `/title/${made.id}`);
  await expect(plays(theirs)).toHaveCount(1);
  await button(theirs, /^Delete the play of/).click();
  await dialog(theirs, "Delete this play?").getByRole("button", { name: "Delete" }).click();
  await expect(plays(theirs)).toHaveCount(0);
  await other.close();
});

test("ratings and statuses are each person's own", async (
  { page, browser, contextOptions },
  info,
) => {
  const home = await server(info);
  const made = await home.post("/titles", {
    category: "video_game",
    name: named("Rated Quest", info),
    details: { platform: "Console One" },
    copies: [{ owner: "shared" }],
  });
  await copied(page, `/title/${made.id}`);
  const mine = async () => {
    const held = await home.get(`/titles/${made.id}`);
    const own = (rows: any[]) => rows.find((row) => row.user_id === home.user.id);
    return [own(held.ratings)?.half_stars ?? null, own(held.statuses)?.status ?? null];
  };

  // By touch or mouse.
  await page.getByRole("radio", { name: "3 and a half stars" }).check();
  await expect.poll(mine).toEqual([7, null]);
  // By keyboard: the arrows move to the next half star.
  await page.getByRole("radio", { name: "3 and a half stars" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "4 stars", exact: true })).toBeChecked();
  await expect.poll(mine).toEqual([8, null]);

  const choose = async (from: string, word: RegExp) => {
    await button(page, `My status: ${from}`).click();
    const sheet = dialog(page, "My status");
    await sheet.getByRole("radio", { name: word }).check();
    await sheet.getByRole("button", { name: "Save" }).click();
    await expect(sheet).toHaveCount(0);
  };
  await choose("No status", /^Shelved/);
  await expect.poll(mine).toEqual([8, "shelved"]);
  await choose("Shelved", /^No status/);
  await expect.poll(mine).toEqual([8, null]);
  await choose("No status", /^Finished/);

  const other = await browser.newContext({
    ...contextOptions,
    ...info.project.use,
    storageState: state("main", "second"),
  });
  const theirs = await other.newPage();
  await copied(theirs, `/title/${made.id}`);
  await expect(theirs.getByText("First: 4 stars")).toBeVisible();
  await expect(theirs.getByText("First: Finished")).toBeVisible();
  // Their own controls are untouched by it, and there is nothing that changes First's.
  await expect(theirs.getByText("Not rated")).toBeVisible();
  await expect(button(theirs, "My status: No status")).toBeVisible();
  await other.close();

  await button(page, "Clear my rating").click();
  await expect.poll(mine).toEqual([null, "finished"]);
});

test("a play made offline is kept, and uploaded exactly once", async ({}, info) => {
  const home = await server(info);
  const second = await server(info, "second");
  const made = await home.post("/titles", record(named("Offline Play", info)));
  const recorded = async (who: typeof home) =>
    (await who.get(`/plays?title_id=${made.id}`)).total as number;

  const device = await phone(info);
  let page = await device.start();
  await settled(page);
  await device.line.cut();
  await page.goto(`/title/${made.id}`);
  await button(page, "Played").click();
  await expect(plays(page)).toHaveCount(1);
  await expect(plays(page)).toContainText("Waiting to upload");
  expect(await recorded(home)).toBe(0);

  await device.close();
  page = await device.start({ offline: true });
  await page.goto(`/title/${made.id}`);
  await expect(plays(page)).toHaveCount(1);
  for (let turn = 0; turn < 5; turn += 1) {
    await device.line.mend();
    await page.waitForTimeout(100 + turn * 150);
    await device.line.cut();
    await page.waitForTimeout(200);
  }
  await device.line.mend();
  await page.goto("/");
  await upToDate(page);
  await page.goto(`/title/${made.id}`);
  await expect(plays(page)).toHaveCount(1);
  await expect(plays(page)).not.toContainText("Waiting to upload");
  expect(await recorded(home)).toBe(1);
  expect(await recorded(second)).toBe(1);
  await device.done();
});
