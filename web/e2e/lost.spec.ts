// Losing the connection while the app is open, without a reload. A relay between the browser
// and the server is cut, so that requests really fail. "event" is a browser that says it went
// offline; "silent" is a server that is gone while the browser still says it is online.
import { execFileSync } from "node:child_process";
import {
  expect,
  request,
  test as base,
  type BrowserContext,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { ean13, film } from "./bars";
import { api, named, record, state, url } from "./helpers";
import { line, type Line } from "./line";
import { upToDate } from "./offline";

const test = base.extend<{ wire: Line }>({
  wire: async ({}, use) => {
    const wire = await line(url("main"));
    await use(wire);
    await wire.close();
  },
  baseURL: async ({ wire }, use) => use(wire.url),
});

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

type Way = "event" | "silent";
const WAYS: Way[] = ["event", "silent"];

const NOT_HERE =
  /This barcode is not in the collection on this phone, and it cannot be looked up now/;

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });

const notice = (page: Page) => page.getByText(/^Offline\. /);

/** A name no other run of any test uses. */
const fresh = (base: string, info: TestInfo) =>
  `${named(base, info)} ${Math.random().toString(36).slice(2, 8)}`;

/** Someone's view of the server, which the cut does not touch. */
async function server() {
  const context = await request.newContext({
    baseURL: url("main"),
    storageState: state("main", "first"),
  });
  return api(context);
}

const count = async (name: string) =>
  (await (await server()).get(`/titles?q=${encodeURIComponent(name)}`)).total as number;

async function open(page: Page): Promise<void> {
  // A reader that sees nothing and a camera on a white wall: codes are typed here.
  await film(page, "");
  await page.addInitScript(() => {
    class Reader {
      static async getSupportedFormats() {
        return ["ean_13", "upc_a"];
      }
      async detect() {
        return [];
      }
    }
    Object.assign(window, { BarcodeDetector: Reader });
  });
  await page.goto("/");
  await upToDate(page);
}

async function lose(way: Way, context: BrowserContext, wire: Line): Promise<void> {
  if (way === "event") await context.setOffline(true);
  else await wire.cut();
}

async function back(way: Way, context: BrowserContext, wire: Line): Promise<void> {
  if (way === "event") await context.setOffline(false);
  else await wire.mend();
}

async function home(page: Page): Promise<void> {
  await link(page, "Home").click();
  await upToDate(page);
}

/** Only a browser that says so can be known about before anything is asked. */
async function noticeAtOnce(way: Way, page: Page): Promise<void> {
  if (way === "event") await expect.soft(notice(page)).toBeVisible({ timeout: 2000 });
}

async function noticeAfterwards(way: Way, page: Page): Promise<void> {
  if (way === "silent") await expect.soft(notice(page)).toBeVisible({ timeout: 15_000 });
}

/** What the screen says, for the report of what each thing did. */
async function observed(page: Page, what: string): Promise<void> {
  await page.waitForTimeout(1500);
  const read = async (selector: string) =>
    (await page.locator(selector).allInnerTexts()).join(" / ").replace(/\s+/g, " ").trim();
  console.log(
    `OBSERVED ${what}: heading [${await read("main h1, main h2")}]` +
      ` notice [${await read(".banners, header .notice")}]` +
      ` status [${await read('main [role="status"], .toast')}]` +
      ` alert [${await read('[role="alert"]')}]`,
  );
}

async function toScan(page: Page): Promise<void> {
  await page.getByRole("link", { name: "Scan a barcode" }).click();
  await expect(page.getByRole("textbox", { name: "Barcode" })).toBeVisible();
}

async function typed(page: Page, code: string): Promise<void> {
  await page.getByRole("textbox", { name: "Barcode" }).fill(code);
  await page.getByRole("button", { name: "Look up" }).first().click();
}

async function cannotLookUp(page: Page, within = 10_000): Promise<void> {
  await expect.soft(page.getByText(NOT_HERE)).toBeVisible({ timeout: within });
  await expect.soft(page.getByRole("button", { name: "Save for later" })).toBeVisible();
  await expect.soft(page.getByRole("link", { name: "Add by hand" })).toBeVisible();
  await expect.soft(page.getByRole("alert")).toHaveCount(0);
  await expect.soft(page.getByText(/Could not reach BowerShelf/)).toHaveCount(0);
}

async function toAdd(page: Page): Promise<void> {
  await link(page, "Add").click();
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
}

async function addByHand(page: Page, name: string): Promise<void> {
  await page.getByLabel("Title (required)").fill(name);
  await page.getByLabel("Artists").fill("Artist One");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible({ timeout: 20_000 });
}

test("an unknown code cannot be looked up now", async ({ page, context, wire }) => {
  await open(page);
  for (const way of WAYS) {
    await toScan(page);
    await lose(way, context, wire);
    await noticeAtOnce(way, page);
    await typed(page, ean13());
    await observed(page, `(a) scan an unknown code, ${way}`);
    await noticeAfterwards(way, page);
    await cannotLookUp(page);
    if (way === "event") {
      await back(way, context, wire);
      await home(page);
    }
  }
});

test("Search waits for a connection", async ({ page, context, wire }) => {
  await open(page);
  for (const way of WAYS) {
    await toAdd(page);
    const lookup = page.getByRole("region", { name: /^Look up on/ });
    const search = lookup.getByRole("button", { name: "Search", exact: true });
    await lookup.getByLabel("Look for").fill("Blue Words");
    await lose(way, context, wire);
    await noticeAtOnce(way, page);
    if (way === "silent" || (await search.isEnabled())) await search.click();
    await observed(page, `(b) Search on Add, ${way}`);
    await noticeAfterwards(way, page);
    await expect.soft(search).toBeDisabled();
    await expect.soft(lookup.getByText("Needs a connection")).toBeVisible();
    await expect.soft(page.getByRole("alert")).toHaveCount(0);
    await expect.soft(lookup.getByLabel("Look for")).toHaveValue("Blue Words");
    if (way === "event") {
      await back(way, context, wire);
      await home(page);
    }
  }
});

test("adding by hand goes on", async ({ page, context, wire }, info) => {
  await open(page);
  for (const way of WAYS) {
    const name = fresh(`Lost Hand ${way}`, info);
    await toAdd(page);
    await lose(way, context, wire);
    await noticeAtOnce(way, page);
    await addByHand(page, name);
    await observed(page, `(c) add by hand, ${way}`);
    await noticeAfterwards(way, page);
    await link(page, "Home").click();
    await expect(page.getByRole("link", { name: "1 waiting to upload" })).toBeVisible();
    await back(way, context, wire);
    await upToDate(page);
    await expect(page.getByText(/waiting to upload/)).toHaveCount(0);
    expect(await count(name)).toBe(1);
  }
});

test("a barcode is saved for later", async ({ page, context, wire }) => {
  await open(page);
  for (const way of WAYS) {
    const code = ean13();
    await toScan(page);
    await lose(way, context, wire);
    await noticeAtOnce(way, page);
    await typed(page, code);
    await page.getByRole("button", { name: "Save for later" }).click();
    await observed(page, `(d) save a barcode for later, ${way}`);
    await noticeAfterwards(way, page);
    await link(page, "Home").click();
    await expect(page.getByRole("link", { name: "1 waiting to upload" })).toBeVisible();
    await back(way, context, wire);
    await upToDate(page);
    await expect(page.getByText(/waiting to upload/)).toHaveCount(0);
    const scans = (await (await server()).get("/scans")).items as { code: string }[];
    expect(scans.filter((scan) => scan.code === code)).toHaveLength(1);
  }
});

test("a lookup already running ends the same way", async ({ page, wire }) => {
  await open(page);
  await toScan(page);
  // Never answered, as a request that was on its way when the server went.
  await page.route("**/api/v1/scan", () => {});
  await typed(page, ean13());
  await expect(page.getByText("Looking it up…")).toBeVisible();
  await wire.cut();
  await cannotLookUp(page, 20_000);
  await expect(page.getByText("Looking it up…")).toHaveCount(0);
  await observed(page, "a lookup already running");
  await noticeAfterwards("silent", page);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("nothing typed is lost either way", async ({ page, context, wire }, info) => {
  await open(page);
  await toAdd(page);
  const name = page.getByLabel("Title (required)");
  const artists = page.getByLabel("Artists");
  const wished = page.getByRole("radio", { name: "On my wishlist" });
  const notes = page.getByLabel("Notes");
  const words = page.getByRole("region", { name: /^Look up on/ }).getByLabel("Look for");
  const typedName = fresh("Still Typing", info);
  await name.fill(typedName);
  await artists.fill("Artist One");
  await wished.check();
  await notes.fill("Ask at the market");
  await words.fill("Blue Words");
  const allThere = async () => {
    await expect(name).toHaveValue(typedName);
    await expect(artists).toHaveValue("Artist One");
    await expect(wished).toBeChecked();
    await expect(notes).toHaveValue("Ask at the market");
    await expect(words).toHaveValue("Blue Words");
  };
  await lose("event", context, wire);
  await noticeAtOnce("event", page);
  await observed(page, "a half-filled form");
  await allThere();
  await back("event", context, wire);
  await expect(notice(page)).toHaveCount(0, { timeout: 30_000 });
  await allThere();
});

test("the app knows within a second", async ({ page, context }) => {
  await open(page);
  await page.evaluate(() => {
    const seen = window as unknown as { took?: number };
    addEventListener(
      "offline",
      () => {
        const from = performance.now();
        const look = () => {
          if (/Offline\. /.test(document.body.innerText)) seen.took = performance.now() - from;
          else setTimeout(look, 20);
        };
        look();
      },
      { once: true },
    );
  });
  await context.setOffline(true);
  const took = () => page.evaluate(() => (window as unknown as { took?: number }).took);
  await expect.poll(took, { timeout: 2000 }).toBeDefined();
  expect(await took()).toBeLessThan(1000);
});

test("coming back uploads without a reload", async ({ page, context, wire }, info) => {
  await open(page);
  for (const way of WAYS) {
    const name = fresh(`Came Back ${way}`, info);
    await lose(way, context, wire);
    await noticeAtOnce(way, page);
    await toAdd(page);
    await addByHand(page, name);
    await noticeAfterwards(way, page);
    expect(await count(name)).toBe(0);
    await back(way, context, wire);
    await expect(notice(page)).toHaveCount(0, { timeout: 30_000 });
    await expect.poll(() => count(name), { timeout: 30_000 }).toBe(1);
    await home(page);
    await expect(page.getByText(/waiting to upload/)).toHaveCount(0);
    expect(await count(name)).toBe(1);
  }
});

test("one failed request is not a lost connection", async ({ page }, info) => {
  const name = fresh("Still There", info);
  await (await server()).post("/titles", record(name));
  await open(page);
  // Kept by the page itself, so that a notice that comes and goes is seen too.
  await page.evaluate(() => {
    const seen = window as unknown as { offlineSeen: boolean };
    seen.offlineSeen = false;
    new MutationObserver(() => {
      if (/Offline\. /.test(document.body.innerText)) seen.offlineSeen = true;
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  const offlineSeen = () =>
    page.evaluate(() => (window as unknown as { offlineSeen: boolean }).offlineSeen);
  let failed = 0;
  await page.route("**/api/v1/titles?*", (route) =>
    failed++ ? route.continue() : route.abort(),
  );
  await link(page, "Collection").click();
  await expect.poll(() => failed).toBeGreaterThan(0);
  await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
  await expect(page.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  await page.waitForTimeout(2000);
  expect(await offlineSeen()).toBe(false);

  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: { code: "lookup_busy", message: "Discogs is busy. Try again shortly" } },
    }),
  );
  await toAdd(page);
  const lookup = page.getByRole("region", { name: /^Look up on/ });
  await lookup.getByLabel("Look for").fill("Blue Words");
  await lookup.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("busy");
  await page.waitForTimeout(2000);
  expect(await offlineSeen()).toBe(false);
});

test("a server that never answers", async ({ page, wire }) => {
  await open(page);
  await toScan(page);
  wire.hang();
  await typed(page, ean13());
  await expect(page.getByText(NOT_HERE)).toBeVisible({ timeout: 15_000 });
  await expect(notice(page)).toBeVisible();
  await expect(page.getByText(/Could not reach BowerShelf/)).toHaveCount(0);
});

test("starting with no copy says what to do", async ({ browser, wire }, info) => {
  const context = await browser.newContext({
    baseURL: wire.url,
    viewport: info.project.use.viewport,
    serviceWorkers: "block",
    storageState: state("main", "first"),
  });
  const page = await context.newPage();
  // The app's own files, as a browser would have kept them.
  await page.route(new RegExp(`^${wire.url}/(assets/.*)?$`), async (route) => {
    const real = route.request().url().replace(wire.url, url("main"));
    await route.fulfill({ response: await route.fetch({ url: real }) });
  });
  await wire.cut();
  await page.goto("/");
  await expect.soft(page.getByText(/Connect once/)).toBeVisible({ timeout: 20_000 });
  await expect.soft(page.getByText("Up to date")).toBeVisible();
  await observed(page, "started with no copy");
  await wire.mend();
  await expect(page.getByRole("heading", { level: 1, name: "Home" })).toBeVisible({
    timeout: 30_000,
  });
  await context.close();
});

test("the server itself is stopped", async ({ page }) => {
  const container = process.env.E2E_MAIN_CONTAINER!;
  await open(page);
  await toScan(page);
  execFileSync("docker", ["stop", container]);
  try {
    await typed(page, ean13());
    await observed(page, "the server itself is stopped");
    await noticeAfterwards("silent", page);
    await cannotLookUp(page);
  } finally {
    execFileSync("docker", ["start", container]);
    const health = async () =>
      (await fetch(`${url("main")}/api/health`).catch(() => undefined))?.status;
    await expect.poll(health, { timeout: 60_000 }).toBe(200);
  }
});
