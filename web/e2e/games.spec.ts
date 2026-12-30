// Game scans and a BoardGameGeek import, against a server whose vendors are pretend ones
// (tests/e2e_vendors). Each project has codes, games and an owner of its own.
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { ean13, shopCode } from "./bars";
import { api, named, state, url } from "./helpers";
import { copied } from "./offline";
import { png } from "./picture";

test.use({ baseURL: url("vendors"), storageState: state("vendors", "first") });
test.setTimeout(240_000);

const PROJECTS = ["phone", "desktop", "firefox", "firefox-wide"];
const own = (info: TestInfo) => PROJECTS.indexOf(info.project.name) + 1;

test.beforeEach(async ({ page }) => {
  // Their logo is loaded from them: here it is a stand-in.
  await page.route("https://cf.geekdo-images.com/**", (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
});

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });
const list = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const matches = (page: Page, name: string) =>
  list(page, name).getByRole("button", { name: /^Use this: / });

async function scanned(page: Page, code: string): Promise<void> {
  await copied(page, "/scan");
  const box = page.getByRole("textbox", { name: "Barcode" });
  await box.fill(code);
  // By Enter: the camera's line comes in above and can move the button from under a click.
  await box.press("Enter");
}

test("a scan that names a video game shows its matches", async ({ page }, info) => {
  await scanned(page, shopCode("401"));
  await expect(matches(page, "Video games").first()).toBeVisible({ timeout: 90_000 });
  await expect(list(page, "Board games")).toHaveCount(0);
  await expect(page.getByLabel("Search for")).toHaveValue("Invented Quest");
  await expect(page).toHaveURL(/\/scan/); // nothing was chosen

  await page.getByLabel("Search for").fill(`Invented Towers ${own(info)}`);
  await page.getByRole("button", { name: "Board games", exact: true }).click();
  await expect(matches(page, "Board games").first()).toBeVisible({ timeout: 90_000 });
  await expect(matches(page, "Video games").first()).toBeVisible();
});

test("a scan with no category shows both lists", async ({ page }) => {
  await scanned(page, shopCode("403"));
  for (const name of ["Video games", "Board games"]) {
    await expect(matches(page, name).first()).toBeVisible({ timeout: 90_000 });
    await expect(list(page, name).getByRole("heading", { name })).toBeVisible();
  }
});

test("a code nobody knows is added by name, and found the next time", async ({ page }, info) => {
  const code = ean13();
  await scanned(page, code);
  await expect(
    page.getByText(
      "This barcode is not in the lists BowerShelf can ask. Searching by name works.",
    ),
  ).toBeVisible({ timeout: 90_000 });
  await page.getByLabel("Search for").fill(`Invented Towers ${own(info)}`);
  await page.getByRole("button", { name: "Board games", exact: true }).click();
  await matches(page, "Board games").first().click({ timeout: 90_000 });
  const name = `Pretend Game ${own(info) * 1000 + 901}`;
  await expect(page.getByLabel("Title (required)")).toHaveValue(name, { timeout: 90_000 });
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();

  await scanned(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
});

test("a saved barcode is looked for by name on Needs details", async ({ page, request }) => {
  const server = await api(request);
  const code = shopCode("401");
  const entry = { type: "scan", id: crypto.randomUUID(), data: { code, owner: "shared" } };
  await server.post("/sync/additions", { user_id: server.user.id, entries: [entry] });

  await copied(page, "/needs");
  // Among the first five, so it is looked up by itself, without the shop.
  await expect(page.getByText("Not found so far.")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByLabel("Search for")).toBeVisible();
  await expect(page.getByRole("button", { name: "Look up", exact: true })).toHaveCount(0);
  await expect(list(page, "Video games")).toHaveCount(0);

  await page.getByRole("button", { name: "Look for its name in a shop list" }).click();
  await expect(matches(page, "Video games").first()).toBeVisible({ timeout: 90_000 });

  const { items } = await server.get("/scans");
  const saved = items.find((item: { code: string }) => item.code === code);
  await server.remove(`/scans/${saved.id}?version=${saved.version}`);
});

async function noJob(server: Awaited<ReturnType<typeof api>>): Promise<void> {
  const job = await server.get("/imports/jobs/current");
  if (job) await server.remove(`/imports/jobs/${job.id}`);
}

async function ownerOf(server: Awaited<ReturnType<typeof api>>, n: number): Promise<string> {
  const name = `Owner ${n}`;
  if (!(await server.person(name))) {
    const password = process.env.E2E_PASSPHRASE!;
    await server.post("/users", { username: `owner-${n}`, display_name: name, password });
  }
  return (await server.person(name)).id;
}

/** The form filled in and Preview pressed. */
async function asked(page: Page, username: string, owner: string, place = ""): Promise<void> {
  await copied(page, "/t/board_game/import");
  // The one way in for its type, so there is nothing to choose.
  await expect(page.getByLabel("BoardGameGeek username")).toBeVisible();
  await page.getByLabel("BoardGameGeek username").fill(username);
  await page.getByLabel("Owner").selectOption({ label: owner });
  if (place) await page.getByLabel("Location").selectOption({ label: place });
  await page.getByRole("button", { name: "Preview" }).click();
}

test.describe.serial("an import", () => {
  test("a whole import, left and come back to", async ({ page, request }, info) => {
    const n = own(info);
    const server = await api(request);
    await noJob(server);
    const owner = await ownerOf(server, n);
    const place = named("Shelf", info);
    const shelf = await server.post("/locations", { name: place });
    const held = n * 1000 + 1;
    await server.post("/titles", {
      category: "board_game",
      name: `Pretend Game ${held}`,
      details: { bgg_id: held },
      copies: [{ owner: "shared" }],
    });
    const slow: string[] = [];
    const began = new Map<unknown, number>();
    page.on("request", (sent) => began.set(sent, Date.now()));
    page.on("requestfinished", (sent) => {
      const took = Date.now() - (began.get(sent) ?? Date.now());
      if (sent.url().includes("/imports/jobs") && took > 10_000) slow.push(sent.url());
    });

    await asked(page, `pretend-${n}`, `Owner ${n}`, place);
    await expect(page.getByText("Waiting for BoardGameGeek")).toBeVisible();
    await link(page, "Home").click();
    await page.goBack();
    await expect(page.getByText(/^(20|40) of 45$/)).toBeVisible({ timeout: 120_000 });
    await page.reload();

    await expect(page.getByRole("button", { name: "Import 43 games" })).toBeVisible({
      timeout: 120_000,
    });
    await expect(page.getByText(`For Owner ${n}`)).toBeVisible();
    await expect(page.getByLabel("Location")).toHaveValue(shelf.id);
    const first = page.getByRole("checkbox", { name: `Add row 1: Pretend Game ${held}` });
    await expect(first).not.toBeChecked();
    await expect(page.getByText("you have 1")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Not matched (1)" })).toBeVisible();
    await page.getByRole("button", { name: "Import 43 games" }).click();
    await expect(page.getByText("43 added, 0 changed, 43 new titles.")).toBeVisible({
      timeout: 60_000,
    });

    const listed = await server.get(`/titles?location_id=${shelf.id}&limit=200`);
    expect(listed.total).toBe(43);
    for (const item of listed.items) {
      const title = await server.get(`/titles/${item.id}`);
      expect(title.copies.map((copy: { owner: string }) => copy.owner)).toEqual([owner]);
    }
    expect(slow).toEqual([]);
  });

  test("the same import again offers nothing", async ({ page, request }, info) => {
    const n = own(info);
    await noJob(await api(request));
    await asked(page, `pretend-${n}`, `Owner ${n}`);
    await expect(page.getByRole("button", { name: "Import 0 games" })).toBeDisabled({
      timeout: 120_000,
    });
    await expect(page.getByRole("checkbox", { checked: true })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /No longer on/ })).toHaveCount(0);
  });

  test("an unknown username has its own words", async ({ page, request }) => {
    await noJob(await api(request));
    await asked(page, "nobody", "Shared");
    const words = page.getByText("BoardGameGeek does not know that username. Check the spelling");
    await expect(words).toBeVisible({ timeout: 60_000 });
    await expect(page.getByLabel("BoardGameGeek username")).toHaveValue("nobody");
    await link(page, "Home").click();
    await page.goBack();
    // The one way in for its type, so there is nothing to choose.
  await expect(page.getByLabel("BoardGameGeek username")).toBeVisible();
    await expect(words).toBeVisible();
    await page.getByRole("button", { name: "Dismiss" }).click();
    await expect(words).toHaveCount(0);
  });
});
