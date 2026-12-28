// Telling pressings apart, at both widths. The scan and the Discogs replies are invented and
// given to the browser; adding and saving are done by the real server.
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";

import { ean13 } from "./bars";
import { api, named, state } from "./helpers";
import { copied, upToDate } from "./offline";
import { comparison, pressing, searched } from "./pressings";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

const refOf = (route: Route) => (route.request().postDataJSON() as { ref: string }).ref;

/** Answers for a search and for each release. Returns the releases that were asked about. */
async function vendor(
  page: Page,
  count = 9,
  answer: (route: Route, ref: string, asked: string[]) => Promise<void> = (route, ref) =>
    route.fulfill({ json: comparison(ref) }),
): Promise<string[]> {
  const asked: string[] = [];
  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({ json: searched(count) }),
  );
  await page.route("**/api/v1/lookups/details", (route) => {
    asked.push(refOf(route));
    return answer(route, refOf(route), asked);
  });
  await page.route("**/api/v1/lookups/fetch", (route) => {
    const ref = refOf(route);
    return route.fulfill({
      json: {
        ref,
        link: `https://www.discogs.com/release/${ref}`,
        draft: {
          name: `Pressing ${ref}`,
          year: 1987,
          barcodes: [],
          details: { artists: ["Artist One"] },
        },
        image: null,
      },
    });
  });
  return asked;
}

async function search(page: Page): Promise<void> {
  await copied(page, "/add");
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Look for").fill("album");
  await page.getByLabel("Look for").press("Enter");
  await expect(page.getByText("Data provided by Discogs.")).toBeVisible();
}

const uses = (where: Page | Locator) => where.getByRole("button", { name: /^Use this/ });
const box = (page: Page) => page.getByLabel("What is etched near the label?");

/** A request that is held back until it is let go. */
function gate() {
  let open = () => {};
  const passed = new Promise<void>((resolve) => (open = resolve));
  return { open, passed };
}

test("nine pressings show at once and gain their details", async ({ page }) => {
  const held = gate();
  await vendor(page, 9, async (route, ref) => {
    await held.passed;
    await route.fulfill({ json: comparison(ref) });
  });
  await search(page);
  await expect(uses(page)).toHaveCount(9);
  await expect(page.getByText("Details for 0 of 9")).toBeVisible();
  held.open();
  await expect(page.getByText("Details for 9 of 9")).toBeVisible();
  await expect(page.locator(".about").getByText(/^Year not given/)).toHaveCount(3);
  await expect(page.getByText("Pressed By: Plant One").first()).toBeVisible();
  // Six variants a side start folded.
  await expect(page.getByText("12 runout and matrix codes")).toBeVisible();
  await expect(page.getByText("INV-1005-A1")).toBeHidden();
  await page.unrouteAll({ behavior: "wait" });
});

test("a typed code moves its pressing up and chooses nothing", async ({ page }) => {
  await vendor(page);
  await search(page);
  await expect(page.getByText("Details for 9 of 9")).toBeVisible();
  await box(page).fill("m inv-1003");
  const top = page.getByRole("region", { name: "Matches what you typed" });
  await expect(top.getByText("Pressing 3", { exact: true })).toBeVisible();
  await expect(top.locator("mark").first()).toContainText("INV-1003-A");
  await expect(uses(top)).toHaveCount(1);
  await expect(page.getByRole("region", { name: "No code listed" })).toContainText("Pressing 4");
  await expect(page.getByText("Other matches (7)")).toBeVisible();
  // One is left, and the form is still empty.
  await expect(page.getByLabel("Title (required)")).toHaveValue("");

  await box(page).fill("zz99");
  await expect(top).toContainText("None of these list that code");
});

test("a 429 half-way pauses and goes on", async ({ page }) => {
  let refused = false;
  const asked = await vendor(page, 9, (route, ref) => {
    if (ref === "5" && !refused) {
      refused = true;
      const detail = { code: "lookup_busy", message: "Discogs is busy", seconds: 2 };
      return route.fulfill({ status: 503, json: { detail } });
    }
    return route.fulfill({ json: comparison(ref) });
  });
  await search(page);
  await expect(page.getByText("Busy. Going on in 2 seconds")).toBeVisible();
  await expect(uses(page)).toHaveCount(9);
  await expect(page.getByText("Details for 9 of 9")).toBeVisible();
  expect(asked).toEqual(["1", "2", "3", "4", "5", "5", "6", "7", "8", "9"]);
});

test("choosing before loading ends stops the rest", async ({ page }) => {
  const held = gate();
  const asked = await vendor(page, 9, async (route, ref) => {
    if (ref !== "1") await held.passed;
    await route.fulfill({ json: comparison(ref) });
  });
  await search(page);
  await expect.poll(() => asked).toEqual(["1", "2"]);
  await page.getByRole("button", { name: "Use this: Pressing 1", exact: true }).click();
  await expect(page.getByLabel("Title (required)")).toHaveValue("Pressing 1");
  held.open();
  await expect(page.getByRole("button", { name: "Load the rest" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(asked).toEqual(["1", "2"]);
  await page.unrouteAll({ behavior: "wait" });
});

test("thirteen pressings wait for a button", async ({ page }) => {
  const asked = await vendor(page, 13);
  await search(page);
  const show = page.getByRole("button", { name: /^Show details/ });
  await expect(show).toHaveCount(13);
  expect(asked).toEqual([]);
  await page.getByRole("button", { name: "Show details: Pressing 2", exact: true }).click();
  await expect(show).toHaveCount(12);
  expect(asked).toEqual(["2"]);
});

test("the typed code is offered for the copy and saved", async ({ page, request }, info) => {
  const server = await api(request);
  const name = named("Etched Copy", info);
  await vendor(page);
  await search(page);
  await box(page).fill("INV-1002");
  await page.getByRole("button", { name: "Use this: Pressing 2", exact: true }).click();
  await expect(page.getByLabel("Title (required)")).toHaveValue("Pressing 2");
  const field = page.getByLabel("Matrix / runout", { exact: true });
  // Never filled by itself.
  await expect(field).toHaveValue("");
  await page.getByRole("button", { name: "Use it as Matrix / runout" }).click();
  await expect(field).toHaveValue("INV-1002");
  await page.getByLabel("Title (required)").fill(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.locator(".copy")).toContainText("INV-1002");
  const found = await server.get(`/titles?q=${encodeURIComponent(name)}`);
  const title = await server.get(`/titles/${found.items[0].id}`);
  expect(title.copies[0].details.matrix_runout).toBe("INV-1002");
});

test("a matrix code is added offline", async ({ page, context, request }, info) => {
  const server = await api(request);
  const name = named("Etched Offline", info);
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  await page
    .getByRole("navigation", { name: "Pages" })
    .getByRole("link", { name: "Add", exact: true })
    .click();
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Title (required)").fill(name);
  await page.getByLabel("Matrix / runout", { exact: true }).fill("INV-7007-A");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.locator(".copy")).toContainText("INV-7007-A");

  await context.setOffline(false);
  await page
    .getByRole("navigation", { name: "Pages" })
    .getByRole("link", { name: "Home", exact: true })
    .click();
  await upToDate(page);
  const found = await server.get(`/titles?q=${encodeURIComponent(name)}`);
  const title = await server.get(`/titles/${found.items[0].id}`);
  expect(title.copies[0].details.matrix_runout).toBe("INV-7007-A");
});

test("pressings are offered on Needs details too", async ({ page }) => {
  const code = ean13();
  const scan = {
    id: "44444444-4444-4444-8444-444444444444",
    user_id: "nobody",
    code,
    owner: "shared",
    note: null,
    title_id: null,
    version: 1,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    deleted_at: null,
  };
  await vendor(page);
  await page.route("**/api/v1/scans", (route) => route.fulfill({ json: { items: [scan] } }));
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: {
        code,
        remembered: [],
        found: [
          {
            lookup: "discogs",
            label: "Discogs",
            categories: ["vinyl"],
            candidates: Array.from({ length: 9 }, (_, place) => ({
              ...pressing(place + 1),
              categories: ["vinyl"],
            })),
            more: false,
            problem: null,
          },
        ],
        shop: null,
        by_title: [],
      },
    }),
  );
  await copied(page, "/needs");
  await expect(page.getByText("Details for 9 of 9")).toBeVisible();
  await box(page).fill("INV-1002");
  await page.getByRole("button", { name: "Use this: Pressing 2", exact: true }).click();
  await expect(page).toHaveURL(/etched=INV-1002/);
});
