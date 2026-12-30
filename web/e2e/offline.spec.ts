// Acceptance 1, 2 and 4: offline, and back again, at both widths.
//
// Only `phone()` has the service worker. The other tests keep one page open and move
// between pages by clicking links: without the worker nothing can be loaded offline.
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { bars, ean13, film } from "./bars";
import { api, dialog, named, openAdd, openType, record, state, titles } from "./helpers";
import { phone, settled, upToDate } from "./offline";
import { png } from "./picture";

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });

async function addRecord(page: Page, name: string): Promise<void> {
  await page.getByLabel("Title (required)").fill(name);
  await page.getByLabel("Artists").fill("Artist One");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

/** Someone's view of the server, apart from the browser under test. */
async function server(info: TestInfo, who: "first" | "second" = "first") {
  const { request } = await import("@playwright/test");
  const context = await request.newContext({
    baseURL: info.project.use.baseURL,
    storageState: state("main", who),
  });
  return api(context);
}

const count = async (at: Awaited<ReturnType<typeof server>>, name: string) =>
  (await at.get(`/titles?q=${encodeURIComponent(name)}`)).total as number;

test("browses and adds offline, and uploads each thing once", async ({}, info) => {
  const home = await server(info);
  const name = named("Held Offline", info);
  const added = named("Added Offline", info);
  const made = await home.post("/titles", record(name));
  await home.upload(made.copies[0].id, png());
  const held = async () => home.get(`/titles/${made.id}`);

  const device = await phone(info);
  let page = await device.start();
  await settled(page);

  await device.line.cut();
  await page.reload();
  await expect(page.getByText(/^Offline\. Showing the copy/)).toBeVisible();
  await page.goto(`/t/vinyl?q=${encodeURIComponent(name)}`);
  await expect(page.getByText("1 title", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: new RegExp(name) }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  const cover = page.locator("img.cover.large");
  await expect.poll(() => cover.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(320);

  await page.getByRole("button", { name: "Add a copy" }).click();
  await dialog(page, "Add a copy").getByRole("button", { name: "Save" }).click();
  await expect(dialog(page, "Add a copy")).toHaveCount(0);
  await page.getByRole("button", { name: "Add to my wishlist" }).click();
  await dialog(page, "Add to my wishlist").getByRole("button", { name: "Save" }).click();
  await expect(dialog(page, "Add to my wishlist")).toHaveCount(0);
  await link(page, "Add").click();
  await addRecord(page, added);

  // Nothing has reached the server.
  expect(await count(home, added)).toBe(0);
  expect((await held()).copies).toHaveLength(1);
  expect((await held()).wishlist).toHaveLength(0);

  await device.close();
  page = await device.start({ offline: true });
  await page.goto("/waiting");
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(3);
  await expect(page.getByRole("main").getByText(added)).toBeVisible();
  await page.goto(`/title/${made.id}`);
  await expect(page.getByRole("heading", { level: 3 })).toHaveCount(2);
  await expect(page.getByRole("heading", { name: "Wanted by" })).toBeVisible();

  await device.line.mend();
  await page.goto("/");
  await upToDate(page);
  await expect(page.getByText(/waiting to upload/)).toHaveCount(0);
  expect(await count(home, added)).toBe(1);
  expect((await held()).copies).toHaveLength(2);
  expect((await held()).wishlist).toHaveLength(1);
  await device.done();
});

test("a queue sent twice adds nothing twice", async ({ page, context }, info) => {
  const home = await server(info);
  const name = named("Sent Twice", info);
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  await openAdd(page, "Vinyl");
  await addRecord(page, name);

  const sent: string[][] = [];
  let delivered = 0;
  await page.route("**/api/v1/sync/additions", async (route) => {
    const body = route.request().postDataJSON() as { entries: { id: string }[] };
    sent.push(body.entries.map((entry) => entry.id));
    if (sent.length > 1) return route.continue();
    // It arrives, and the reply is lost on the way back.
    await route.fetch();
    delivered += 1;
    return route.abort();
  });
  await context.setOffline(false);
  // Counted only once the server has answered, so it has saved.
  await expect.poll(() => delivered, { timeout: 30_000 }).toBeGreaterThanOrEqual(1);
  expect(await count(home, name)).toBe(1);
  await link(page, "Home").click();
  await page.getByRole("button", { name: /^(Sync now|Try again)$/ }).click();
  await upToDate(page);
  expect(sent.length).toBeGreaterThanOrEqual(2);
  expect(sent[1]).toEqual(sent[0]);
  expect(await count(home, name)).toBe(1);
});

test("a sync cut off half-way keeps the copy", async ({ page, context }, info) => {
  const home = await server(info);
  const names = [named("Kept One", info), named("Kept Two", info)];
  for (const name of names) await home.post("/titles", record(name));
  await page.goto("/");
  await upToDate(page);

  let asked = 0;
  let cutting = true;
  await page.route("**/api/v1/sync?*", async (route) => {
    if (!cutting) return route.continue();
    asked += 1;
    if (asked === 1) {
      // Start again from the beginning.
      const detail = { code: "resync_required", message: "Start again" };
      return route.fulfill({ status: 410, json: { detail } });
    }
    if (asked === 2) {
      const url = new URL(route.request().url());
      url.searchParams.set("limit", "2");
      return route.continue({ url: url.href });
    }
    return route.abort();
  });
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect.poll(() => asked).toBeGreaterThanOrEqual(3);

  await context.setOffline(true);
  await openType(page, "Vinyl");
  for (const name of names) {
    await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
    await expect(titles(page).getByRole("link", { name: new RegExp(name) })).toBeVisible();
  }

  cutting = false;
  await context.setOffline(false);
  await link(page, "Home").click();
  await upToDate(page);
});

test("flags what someone else added meanwhile", async ({ page, context }, info) => {
  const home = await server(info);
  const name = named("Both Added", info);
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  await openAdd(page, "Vinyl");
  await addRecord(page, name);
  await (await server(info, "second")).post("/titles", record(name));

  await context.setOffline(false);
  await link(page, "Home").click();
  await upToDate(page);
  expect(await count(home, name)).toBe(2);
  await link(page, "More").click();
  await page.getByRole("link", { name: /^Needs details/ }).click();
  const flag = page.getByRole("listitem").filter({ hasText: name });
  await expect(flag.getByRole("link", { name })).toHaveCount(2);
  await flag.getByRole("button", { name: "Keep both" }).click();
  await expect(flag).toHaveCount(0);
  expect(await count(home, name)).toBe(2);
});

test("opens offline with an expired session", async ({}, info) => {
  const home = await server(info);
  const name = named("Before Expiry", info);
  const added = named("After Expiry", info);
  await home.post("/titles", record(name));

  const device = await phone(info);
  const page = await device.start();
  await settled(page);
  await device.context().clearCookies();
  await device.line.cut();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Home" })).toBeVisible();
  await page.goto(`/t/vinyl?q=${encodeURIComponent(name)}`);
  await expect(page.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  await link(page, "Add").click();
  await addRecord(page, added);

  await device.line.mend();
  await expect(page.getByText("Your session has ended")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("heading", { level: 1, name: added })).toBeVisible();
  expect(await count(home, added)).toBe(0);

  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("1 addition is waiting")).toBeVisible();
  await page.getByLabel("Username").fill("first");
  await page.getByLabel("Password").fill(process.env.E2E_PASSPHRASE!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await link(page, "Home").click();
  await upToDate(page);
  expect(await count(home, added)).toBe(1);
  await device.done();
});

test("shows what needs a connection", async ({ page, context }, info) => {
  const home = await server(info);
  const name = named("Read Only", info);
  await home.post("/titles", record(name));
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  await openType(page, "Vinyl");
  await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
  await titles(page).getByRole("link", { name: new RegExp(name) }).click();
  for (const words of ["Edit title", "Delete title"]) {
    await expect(page.getByRole("button", { name: words })).toBeVisible();
    await expect(page.getByRole("button", { name: words })).toBeDisabled();
  }
  for (const words of [/^Edit .*’s copy$/, /^Delete .*’s copy$/]) {
    await expect(page.getByRole("button", { name: words })).toBeDisabled();
  }
  await expect(page.getByText("Needs a connection").first()).toBeVisible();
  await page.getByRole("button", { name: "Add a copy" }).click();
  await dialog(page, "Add a copy").getByRole("button", { name: "Save" }).click();
  await expect(dialog(page, "Add a copy")).toHaveCount(0);

  // Online, but the server cannot save it yet, so the queue stays.
  await page.route("**/api/v1/sync/additions", (route) => {
    const body = route.request().postDataJSON() as { entries: { id: string }[] };
    const results = body.entries.map(({ id }) => ({ id, status: "failed", errors: [] }));
    return route.fulfill({ json: { results } });
  });
  await context.setOffline(false);
  await link(page, "Home").click();
  await upToDate(page);
  await link(page, "More").click();
  await page.getByRole("link", { name: /^Settings/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  const confirm = dialog(page, "Sign out?");
  await expect(confirm).toContainText("1 addition has not been uploaded");
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
});

test("scans offline without having opened Scan before", async ({}, info) => {
  const home = await server(info);
  const code = ean13();
  const name = named("Scanned Offline", info);
  await home.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));

  const device = await phone(info);
  let page = await device.start();
  await film(device.context(), bars(code));
  await settled(page);
  const held = await page.evaluate(async () => {
    const cache = await caches.open("bowershelf-reader");
    return (await cache.keys()).length;
  });
  expect(held).toBe(2);
  await device.close();

  page = await device.start({ offline: true });
  await film(device.context(), bars(code));
  await page.goto("/");
  await page.getByRole("link", { name: "Scan a barcode" }).click();
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByRole("region", { name: "Result" }).getByRole("link", { name })).toBeVisible();
  await device.done();
});
