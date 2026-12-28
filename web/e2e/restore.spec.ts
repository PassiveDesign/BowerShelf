// A phone meeting a restored server: told to start again, it takes a full new copy and
// still uploads what waits, once.
import { expect, request, test } from "@playwright/test";

import { api, named, record, state, url } from "./helpers";
import { upToDate } from "./offline";

test.use({ storageState: state("main", "first") });

test("a full new copy arrives, and what waited is uploaded once", async ({ page, context }, info) => {
  test.skip(!info.project.name.match(/^(phone|desktop)$/), "Chromium is enough for this");
  const home = await api(
    await request.newContext({ baseURL: url("main"), storageState: state("main", "first") }),
  );
  const kept = named("Kept Over Restore", info);
  const name = named("Waiting Over Restore", info);
  await home.post("/titles", record(kept));
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  const link = (words: string) =>
    page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: words, exact: true });
  await link("Add").click();
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Title (required)").fill(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();

  const asked: string[] = [];
  await page.route("**/api/v1/sync?*", (route) => {
    asked.push(new URL(route.request().url()).searchParams.get("since")!);
    if (asked.length > 1) return route.continue();
    const detail = { code: "resync_required", message: "Start again" };
    return route.fulfill({ status: 410, json: { detail } });
  });
  await context.setOffline(false);
  await link("Home").click();
  await upToDate(page);
  expect(asked[0]).not.toBe("0");
  expect(asked[1]).toBe("0");
  await expect(page.getByText(/waiting to upload/)).toHaveCount(0);
  const count = async (words: string) =>
    (await home.get(`/titles?q=${encodeURIComponent(words)}`)).total as number;
  await expect.poll(() => count(name)).toBe(1);
  await context.setOffline(true);
  await link("Collection").click();
  await page.getByRole("searchbox", { name: "Search your collection" }).fill(kept);
  await expect(page.getByRole("link", { name: new RegExp(kept) })).toBeVisible();
});
