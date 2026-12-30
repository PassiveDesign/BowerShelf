// Acceptance 3: 5,000 titles scroll and filter without all of them being loaded.
import { expect, test, type Page } from "@playwright/test";

import { isPhone, state, titles, url } from "./helpers";
import { phone, settled } from "./offline";

test.use({ baseURL: url("big"), storageState: state("big", "first") });

async function choose(page: Page, label: string, value: string) {
  if (!isPhone(page)) {
    await page.locator(".filters.on-page").getByLabel(label).selectOption(value);
    return;
  }
  await page.getByRole("button", { name: /^Filters/ }).click();
  const sheet = page.getByRole("dialog", { name: "Filters" });
  await sheet.getByLabel(label).selectOption(value);
  await sheet.getByRole("button", { name: "Done" }).click();
}

test("scrolls and filters 5,000 titles", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => {
    const address = new URL(request.url());
    if (address.pathname === "/api/v1/titles") asked.push(address.searchParams.get("offset")!);
  });
  const rows = page.locator("ul.virtual > li");

  await page.goto("/t/magic");
  await expect(page.getByText("5,000 titles")).toBeVisible();
  await expect(titles(page).getByRole("link", { name: /Title 0001/ })).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
  expect(asked.length).toBeLessThanOrEqual(3);

  await page.locator("main").evaluate((main) => main.scrollTo(0, main.scrollHeight));
  await expect(titles(page).getByRole("link", { name: /Title 5000/ })).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
  expect(new Set(asked).size).toBeLessThanOrEqual(6);

  await page.locator("main").evaluate((main) => main.scrollTo(0, 0));
  await page.getByLabel("Search your collection").fill("Title 4321");
  await expect(page.getByText("1 title", { exact: true })).toBeVisible();
  await expect(titles(page).getByRole("link", { name: /Title 4321/ })).toBeVisible();

  await page.getByLabel("Search your collection").fill("");
  await expect(page.getByText("5,000 titles")).toBeVisible();
  await choose(page, "Rarity", "rare");
  await expect(page.getByText("1,250 titles")).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
});

test("a Home search shows every type without scrolling through MTG", async ({ page }) => {
  await page.goto("/?q=title");
  const found = page.getByRole("heading", { level: 2, name: /: [\d,]+ found$/ });
  await expect(found).toHaveText([
    "Vinyl: 50 found",
    "CDs: 50 found",
    "Books: 50 found",
    "Video games: 50 found",
    "Board games: 50 found",
    "MTG: 5,000 found",
  ]);
  for (const section of await page.locator("section.block").filter({ has: found }).all()) {
    await expect(section.getByRole("listitem")).toHaveCount(5);
  }
  await page.getByRole("link", { name: "See all 5,000 in MTG" }).click();
  await expect(page).toHaveURL(/\/t\/magic\?q=title$/);
  await expect(page.getByText("5,000 titles")).toBeVisible();
});

/** Press Pick again 40 times, timing each inside the page until another name is there. */
const picks = (page: Page) =>
  page.evaluate(async () => {
    const button = [...document.querySelectorAll("button")].find(
      (one) => one.textContent === "Pick again",
    )!;
    const name = () => document.querySelector(".title-head h2")?.textContent;
    const frame = () => new Promise(requestAnimationFrame);
    const taken: number[] = [];
    for (let turn = 0; turn < 40; turn += 1) {
      while (button.getAttribute("aria-disabled") === "true") await frame();
      const before = name();
      const started = performance.now();
      button.click();
      while (name() === before) await frame();
      taken.push(performance.now() - started);
    }
    return taken.sort((a, b) => a - b);
  });

function said(what: string, taken: number[]): number {
  const [median, p95] = [taken[19]!, taken[37]!];
  console.log(`TIME ${what} median ${median.toFixed(1)} p95 ${p95.toFixed(1)}`);
  return p95;
}

async function pickerReady(page: Page): Promise<void> {
  await expect(page.getByText("Choosing from 5,050 titles")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".title-head h2")).toBeVisible();
}

test("a pick among 5,000 appears within 300 ms", async ({ page }) => {
  await page.goto("/t/vinyl/p/pick");
  await pickerReady(page);
  expect(said("pick among 5,000", await picks(page))).toBeLessThan(300);
});

test("and from the copy with no connection", async ({}, info) => {
  test.setTimeout(240_000);
  const device = await phone(info, "big");
  try {
    const page = await device.start();
    await settled(page);
    await page.goto("/t/vinyl/p/pick");
    await pickerReady(page);
    await device.line.cut();
    // The first of them finds out that the server has gone.
    const before = await page.locator(".title-head h2").textContent();
    await page.getByRole("button", { name: "Pick again" }).click();
    await expect(page.locator(".title-head h2")).not.toHaveText(before!, { timeout: 30_000 });
    await expect(page.getByText(/^Offline\./)).toBeVisible({ timeout: 30_000 });
    await pickerReady(page);
    expect(said("pick among 5,000 offline", await picks(page))).toBeLessThan(300);
  } finally {
    await device.done();
  }
});
