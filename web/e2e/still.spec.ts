// A notice never moves the page, so that a tap does not miss what it was aimed at.
import { expect, test, type Page } from "@playwright/test";

import { state } from "./helpers";
import { upToDate } from "./offline";

test.use({ storageState: state("main", "first") });

/** Where the heading and the first button of the page are. */
const tops = async (page: Page) => [
  (await page.getByRole("heading", { level: 1 }).boundingBox())!.y,
  (await page.getByRole("main").getByRole("button").first().boundingBox())!.y,
];

const header = async (page: Page) => (await page.locator("header.top").boundingBox())!.height;

test("stays put while the first copy is made and the connection goes and returns", async ({
  page,
  context,
}) => {
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  // A first page with more to come, and the rest held back, so that the progress shows.
  await page.route("**/api/v1/sync?*", async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("since") === "0") {
      url.searchParams.set("limit", "1");
      return route.continue({ url: url.href });
    }
    await held;
    return route.continue();
  });
  await page.goto("/");
  await expect(page.getByText(/^Copying the collection/)).toBeVisible();
  const during = await tops(page);
  release();
  await upToDate(page);
  await expect(page.locator(".notice")).toHaveCount(0);
  expect(await tops(page)).toEqual(during);

  await context.setOffline(true);
  await expect(page.getByText(/^Offline\. /)).toBeVisible();
  expect(await tops(page)).toEqual(during);
  await context.setOffline(false);
  await expect(page.locator(".notice")).toHaveCount(0, { timeout: 30_000 });
  expect(await tops(page)).toEqual(during);
});

test("keeps the top bar 48 px high with each notice, at 360 px", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  await upToDate(page);
  expect(await header(page)).toBe(48);
  // The longest words each notice can have, drawn as the page draws them.
  const notices = [
    ["Your session has ended", "Sign in"],
    ["Offline. Showing the copy from 28 Dec, 23:59", ""],
    ["Offline. This phone has no copy yet", ""],
    ["Copying the collection to this phone: 12,500 of 25,000", ""],
    ["125 additions were not accepted", ""],
    ["A new version is ready", "Reload"],
  ];
  for (const [words, action] of notices) {
    const fits = await page.evaluate(
      ([words, action]) => {
        const top = document.querySelector("header.top")!;
        top.querySelector(".notice")?.remove();
        const notice = top.appendChild(document.createElement("div"));
        notice.className = "notice";
        notice.appendChild(document.createElement("span")).textContent = words!;
        if (action) notice.appendChild(document.createElement("button")).textContent = action;
        const box = notice.getBoundingClientRect();
        const bar = top.getBoundingClientRect();
        const text = notice.firstElementChild!;
        return (
          box.top >= bar.top &&
          box.bottom <= bar.bottom &&
          box.right <= window.innerWidth &&
          text.scrollHeight <= text.clientHeight + 1
        );
      },
      [words, action],
    );
    expect(fits, words).toBe(true);
    expect(await header(page)).toBe(48);
  }
});
