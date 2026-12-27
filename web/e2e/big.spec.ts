// Acceptance 3: 5,000 titles scroll and filter without all of them being loaded.
import { expect, test, type Page } from "@playwright/test";

import { isPhone, state, url } from "./helpers";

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

  await page.goto("/collection");
  await expect(page.getByText("5,000 titles")).toBeVisible();
  await expect(page.getByRole("link", { name: /Title 0001/ })).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
  expect(asked.length).toBeLessThanOrEqual(3);

  await page.locator("main").evaluate((main) => main.scrollTo(0, main.scrollHeight));
  await expect(page.getByRole("link", { name: /Title 5000/ })).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
  expect(new Set(asked).size).toBeLessThanOrEqual(6);

  await page.locator("main").evaluate((main) => main.scrollTo(0, 0));
  await page.getByLabel("Search your collection").fill("Title 4321");
  await expect(page.getByText("1 title", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /Title 4321/ })).toBeVisible();

  await page.getByLabel("Search your collection").fill("");
  await expect(page.getByText("5,000 titles")).toBeVisible();
  await page.getByRole("tab", { name: "Vinyl", exact: true }).click();
  await choose(page, "Genre", "Rock");
  await expect(page.getByText("1,250 titles")).toBeVisible();
  expect(await rows.count()).toBeLessThanOrEqual(60);
});
