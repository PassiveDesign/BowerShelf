// Acceptance 1: "someone is on it" is never shown to the person whose list it is.
import { expect, test, type Page } from "@playwright/test";

import { api, named, record, state } from "./helpers";

test.use({ storageState: state("main", "first") });

// "Someone is on it", "I’m on it" and "I’m not on it after all".
const MARK_WORDS = /(is|m|not) on it/i;

async function settled(page: Page, path: string) {
  await page.goto(path);
  await page.waitForLoadState("networkidle");
}

test("hides the mark from the list's owner", async ({ page, request, browser }, info) => {
  const server = await api(request);
  const name = named("Surprise", info);
  const title = await server.post("/titles", record(name, [], { wishlist: {} }));

  const other = await browser.newContext({
    baseURL: info.project.use.baseURL,
    storageState: state("main", "second"),
    viewport: page.viewportSize(),
  });
  const theirs = await other.newPage();
  // The same entry on the type's own list.
  await theirs.goto(`/t/vinyl/wishlist?user=${server.user.id}`);
  await expect(theirs.getByRole("button", { name: `I’m on it: ${name}` })).toBeVisible();
  await theirs.goto(`/wishlists?user=${server.user.id}`);
  await theirs.getByRole("button", { name: `I’m on it: ${name}` }).click();
  const row = theirs.getByRole("listitem").filter({ hasText: name });
  await expect(row.getByText("Someone is on it")).toBeVisible();
  await expect(row).toContainText("not First");
  await theirs.goto(`/t/vinyl/wishlist?user=${server.user.id}`);
  await expect(row.getByText("Someone is on it")).toBeVisible();
  await other.close();

  const replies: Promise<string>[] = [];
  page.on("response", (response) => {
    if (response.url().includes("/api/")) replies.push(response.text().catch(() => ""));
  });
  const screens = [
    "/",
    `/?q=${encodeURIComponent(name)}`,
    "/wishlists",
    "/t/vinyl",
    "/t/vinyl?status=wanted",
    "/t/vinyl/wishlist",
    `/title/${title.id}`,
    "/t/vinyl/add",
    "/more",
    "/settings",
    "/locations",
    "/locations/none",
    "/bin",
  ];
  for (const path of screens) {
    await settled(page, path);
    await expect(page.locator("body"), path).not.toContainText(MARK_WORDS);
  }
  await settled(page, "/wishlists");
  await page.getByRole("button", { name: `Edit ${name}` }).click();
  await expect(page.locator("body")).not.toContainText(MARK_WORDS);

  const seen = await Promise.all(replies);
  expect(seen.length).toBeGreaterThan(screens.length);
  for (const path of [
    "/sync?limit=500",
    `/history/title/${title.id}`,
    "/wishlist",
    "/home",
    "/recent?category=vinyl",
    `/search?q=${encodeURIComponent(name)}`,
  ]) {
    seen.push(await (await request.get(`/api/v1${path}`)).text());
  }
  expect(seen.filter((text) => text.includes("marked"))).toEqual([]);
});
