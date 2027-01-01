// Acceptance 4: app keys made, copied, used by another program, and revoked.
import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  request as requests,
  test,
  type Locator,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { api, dialog, named, state, url } from "./helpers";

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** Someone's view of the server, apart from the browser under test. */
async function server(who: "first" | "second" = "first") {
  return api(await requests.newContext({ baseURL: url("main"), storageState: state("main", who) }));
}

/** Another program: no cookie, only its key. */
const program = (key: string) =>
  requests.newContext({
    baseURL: url("main"),
    extraHTTPHeaders: { Authorization: `Bearer ${key}` },
  });

const row = (page: Page, name: string) =>
  page.getByRole("region", { name: "App keys" }).getByRole("listitem").filter({ hasText: name });
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

/** Chromium asks before a page may use the clipboard; Firefox does not know these words. */
async function allowClipboard(page: Page, info: TestInfo): Promise<void> {
  if (info.project.use.browserName !== "firefox") {
    await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  }
}

/** Make a key in Settings, up to the dialog that shows it. */
async function make(page: Page, name: string): Promise<Locator> {
  await button(page, "New key").click();
  const sheet = dialog(page, "New app key");
  await sheet.getByLabel("Name", { exact: true }).fill(name);
  await sheet.getByRole("button", { name: "Make key" }).click();
  const shown = dialog(page, `Key for ${name}`);
  await expect(shown).toBeVisible();
  return shown;
}

/** What the clipboard holds, put into a field as a person would. */
async function pasted(page: Page): Promise<string> {
  await button(page, "New key").click();
  const sheet = dialog(page, "New app key");
  const field = sheet.getByLabel("Name", { exact: true });
  await field.evaluate((input) => input.removeAttribute("maxlength"));
  await field.focus();
  await page.keyboard.press("ControlOrMeta+v");
  await expect(field).not.toHaveValue("");
  const value = await field.inputValue();
  await sheet.getByRole("button", { name: "Cancel" }).click();
  return value;
}

test("a key is made, copied, used and revoked", async ({ page }, info) => {
  const home = await server();
  const game = await home.post("/titles", {
    category: "board_game",
    name: named("Keyed Game", info),
    details: {},
    copies: [{ owner: "shared" }],
  });
  const name = named("Tiebreaker", info);
  await allowClipboard(page, info);
  await page.goto("/settings");
  const shown = await make(page, name);
  const held = await shown.getByLabel("Key", { exact: true }).inputValue();
  await shown.getByRole("button", { name: "Copy" }).click();
  await expect(shown.getByRole("status")).toHaveText("Copied");
  await shown.getByRole("button", { name: "Done" }).click();
  await expect(row(page, name)).toContainText("Never used");
  const copied = await pasted(page);
  expect(copied).toBe(held);
  expect(copied).toMatch(/^bowershelf_/);

  const other = await program(copied);
  const games = await (await other.get("/api/v1/app/games?limit=500")).json();
  expect(games.items.map((item: { id: string }) => item.id)).toContain(game.id);
  const sent = await other.post("/api/v1/app/plays", {
    data: { id: crypto.randomUUID(), title_id: game.id, user_ids: [home.user.id] },
  });
  expect(sent.status()).toBe(201);
  await page.goto(`/title/${game.id}`);
  const plays = page.locator("section.plays li.play");
  await expect(plays).toContainText(`From the app ${name}`);

  await page.goto("/settings");
  await expect(row(page, name)).toContainText("Last used");
  await button(page, `Revoke ${name}`).click();
  await dialog(page, `Revoke ${name}?`).getByRole("button", { name: "Revoke" }).click();
  await expect(row(page, name)).toHaveCount(0);
  expect((await other.get("/api/v1/app/games")).status()).toBe(401);
  await page.goto(`/title/${game.id}`);
  await expect(plays).toContainText(`From the app ${name}`);
  await other.dispose();
});

test("a key is copied where there is no clipboard API", async ({ page }, info) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  });
  const name = named("Plain", info);
  await page.goto("/settings");
  const shown = await make(page, name);
  const held = await shown.getByLabel("Key", { exact: true }).inputValue();
  await shown.getByRole("button", { name: "Copy" }).click();
  await expect(shown.getByRole("status")).toHaveText("Copied");
  await shown.getByRole("button", { name: "Done" }).click();
  expect(await pasted(page)).toBe(held);
});

test("each person revokes their own, and the first account any", async ({ page, browser }, info) => {
  const theirs = named("Of First", info);
  const other = named("Of Second", info);
  const permissions = ["read"];
  await (await server()).post("/keys", { name: theirs, permissions });
  await (await server("second")).post("/keys", { name: other, permissions });
  await page.goto("/settings");
  await expect(button(page, `Revoke ${other}`)).toBeVisible();
  await expect(button(page, `Revoke ${theirs}`)).toBeVisible();

  const context = await browser.newContext({
    ...info.project.use,
    baseURL: url("main"),
    storageState: state("main", "second"),
  });
  const second = await context.newPage();
  await second.goto("/settings");
  await expect(row(second, theirs)).toContainText("Made by First");
  await expect(button(second, `Revoke ${other}`)).toBeVisible();
  await expect(button(second, `Revoke ${theirs}`)).toHaveCount(0);
  await context.close();
});

/** Press Tab until this has the focus. */
async function tabTo(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeVisible();
  await expect(target).toBeEnabled();
  for (let press = 0; press < 200; press += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab never reached ${target}`);
}

const press = async (page: Page, target: Locator, key = "Enter") => {
  await tabTo(page, target);
  await page.keyboard.press(key);
};

test("a key is made, copied and revoked by keyboard alone", async ({ page }, info) => {
  const name = named("Keyboard", info);
  await allowClipboard(page, info);
  await page.goto("/settings");
  const opener = button(page, "New key");
  await press(page, opener);
  const sheet = dialog(page, "New app key");
  await tabTo(page, sheet.getByLabel("Name", { exact: true }));
  await page.keyboard.type(name);
  const record = sheet.getByLabel("Record plays");
  await press(page, record, "Space");
  await expect(record).not.toBeChecked();
  await expect(sheet.getByLabel("Read games and people")).toBeDisabled();
  await page.keyboard.press("Space");
  await expect(record).toBeChecked();
  await press(page, sheet.getByRole("button", { name: "Make key" }));
  const shown = dialog(page, `Key for ${name}`);
  await press(page, shown.getByRole("button", { name: "Copy" }));
  await expect(shown.getByRole("status")).toHaveText("Copied");
  await press(page, shown.getByRole("button", { name: "Done" }));
  await expect(shown).toHaveCount(0);
  await expect(opener).toBeFocused();

  await press(page, button(page, `Revoke ${name}`));
  const confirm = dialog(page, `Revoke ${name}?`);
  await press(page, confirm.getByRole("button", { name: "Revoke" }));
  await expect(confirm).toHaveCount(0);
  await expect(row(page, name)).toHaveCount(0);
  // The row and its button are gone, so the focus goes to the button below the list.
  await expect(opener).toBeFocused();
});

test("the dialog that shows a key is accessible, light and dark", async ({ page }, info) => {
  await page.goto("/settings");
  await make(page, named("Seen", info));
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
    const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    for (const found of violations) console.log(`AXE key shown ${scheme}: ${found.impact} ${found.id}`);
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
  }
});
