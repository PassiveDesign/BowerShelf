// The categories as tabs on Collection, at both widths.
import { expect, test, type Page } from "@playwright/test";

import { api, dialog, isPhone, named, record, state } from "./helpers";
import { upToDate } from "./offline";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });
const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true });
const search = (page: Page) => page.getByRole("searchbox", { name: "Search your collection" });
const listed = (page: Page, name: string) => page.getByRole("link", { name: new RegExp(name) });
const asked = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams);

async function selected(page: Page, name: string): Promise<void> {
  await expect(tab(page, name)).toHaveAttribute("aria-selected", "true");
}

/** A Magic card of its own. */
const card = (name: string, owner: string) => ({
  category: "magic",
  name,
  details: { set_code: "tab", collector_number: String(Math.floor(Math.random() * 1e6)) },
  copies: [{ owner, quantity: 1, details: { finish: "nonfoil" } }],
});

test("the tab is in the address, and survives reload and Back", async ({ page, request }, info) => {
  const server = await api(request);
  const vinyl = named("Tabbed Record", info);
  const magic = named("Tabbed Card", info);
  await server.post("/titles", record(vinyl));
  await server.post("/titles", card(magic, server.user.id));

  await page.goto("/");
  await page.getByRole("link", { name: /^Vinyl: / }).click();
  await selected(page, "Vinyl");
  await tab(page, "Magic cards").click();
  await expect.poll(() => asked(page)).toEqual({ category: "magic" });
  await page.reload();
  await selected(page, "Magic cards");

  await search(page).fill(magic);
  await expect.poll(() => asked(page)).toEqual({ category: "magic", q: magic });
  await listed(page, magic).click();
  await expect(page.getByRole("heading", { level: 1, name: magic })).toBeVisible();
  await page.goBack();
  await selected(page, "Magic cards");
  await expect(listed(page, magic)).toBeVisible();
  // A tab replaces the address, so Back leaves Collection.
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Home" })).toBeVisible();
  await link(page, "Collection").click();
  await selected(page, "All");
});

test("a tab change keeps the general choices and clears the category's own", async ({
  page,
  request,
}, info) => {
  const server = await api(request);
  const shelf = await server.post("/locations", { name: named("Tab Shelf", info) });
  const general = {
    q: named("Kept Words", info),
    status: "both",
    owner: "shared",
    location: shelf.id as string,
    order: "desc",
  };
  const from = (sort: string) =>
    `/collection?${new URLSearchParams({ ...general, sort, category: "vinyl", "f.genre": "Jazz" })}`;

  await page.goto(from("year"));
  await selected(page, "Vinyl");
  await tab(page, "Magic cards").click();
  await expect.poll(() => asked(page)).toEqual({ ...general, sort: "year", category: "magic" });
  await expect(search(page)).toHaveValue(general.q);

  await page.goto(from("artist"));
  await selected(page, "Vinyl");
  await tab(page, "Magic cards").click();
  await expect.poll(() => asked(page)).toEqual({ ...general, category: "magic" });
});

test("choosing the selected tab changes nothing", async ({ page }) => {
  const from = "?category=vinyl&f.genre=Jazz&sort=artist";
  // Read in the page, so that a change made by the press cannot be missed.
  const search = () => page.evaluate(() => window.location.search);
  await page.goto(`/collection${from}`);
  await selected(page, "Vinyl");
  await tab(page, "Vinyl").click();
  expect(await search()).toBe(from);
  // Vinyl is the last tab, so End stays on it.
  await expect(page.getByRole("tab").last()).toHaveText("Vinyl");
  await page.keyboard.press("End");
  expect(await search()).toBe(from);
});

test("the tab is not a filter", async ({ page }) => {
  await page.goto("/collection?category=vinyl");
  await selected(page, "Vinyl");
  await expect(page.getByLabel("Category", { exact: true })).toHaveCount(0);
  const clear = page.locator(".filters.on-page").getByRole("button", { name: "Clear" });
  await expect(clear).toHaveCount(0);
  const sheet = dialog(page, "Filters");
  if (isPhone(page)) {
    await page.getByRole("button", { name: "Filters", exact: true }).click();
    await expect(sheet.getByLabel("Status")).toBeVisible();
    await expect(sheet.getByLabel("Category", { exact: true })).toHaveCount(0);
    await sheet.getByRole("button", { name: "Done" }).click();
  }

  await page.goto("/collection?category=vinyl&owner=shared");
  await selected(page, "Vinyl");
  if (isPhone(page)) {
    await page.getByRole("button", { name: "Filters (1)", exact: true }).click();
    await sheet.getByRole("button", { name: "Clear" }).click();
  } else {
    await clear.click();
  }
  await expect.poll(() => asked(page)).toEqual({ category: "vinyl" });
  await selected(page, "Vinyl");
});

test("an unknown category shows everything", async ({ page, request }, info) => {
  const server = await api(request);
  const name = named("Nowhere Record", info);
  await server.post("/titles", record(name));
  const query = new URLSearchParams({
    category: "nowhere",
    "f.genre": "Jazz",
    sort: "artist",
    q: name,
  });
  await page.goto(`/collection?${query}`);
  await selected(page, "All");
  await expect(
    page.getByText("That category is not here, so everything is shown"),
  ).toBeVisible();
  await expect(listed(page, name)).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await tab(page, "Vinyl").click();
  await expect.poll(() => asked(page)).toEqual({ category: "vinyl", q: name });
  await expect(listed(page, name)).toBeVisible();
});

test("the tabs work offline", async ({ page, context, request }, info) => {
  const server = await api(request);
  const name = named("Offline Tab", info);
  await server.post("/titles", record(name));
  await page.goto("/");
  await upToDate(page);
  await context.setOffline(true);
  await link(page, "Collection").click();
  await search(page).fill(name);
  await tab(page, "Vinyl").click();
  await selected(page, "Vinyl");
  await expect(listed(page, name)).toBeVisible();
  await tab(page, "Magic cards").click();
  await selected(page, "Magic cards");
  await expect(page.getByText("Nothing matches")).toBeVisible();
  await expect(listed(page, name)).toHaveCount(0);
});

test("the tabs work from the keyboard", async ({ page }) => {
  await page.goto("/collection");
  const tabs = page.getByRole("tab");
  await selected(page, "All");
  const last = (await tabs.count()) - 1;
  expect(last).toBeGreaterThanOrEqual(2);

  async function at(index: number): Promise<void> {
    const chosen = tabs.nth(index);
    await expect(chosen).toBeFocused();
    await expect(chosen).toHaveAttribute("aria-selected", "true");
    await expect(chosen).toHaveAttribute("tabindex", "0");
    await expect(page.locator('[role="tab"][tabindex="0"]')).toHaveCount(1);
    await expect(page.getByRole("tabpanel")).toHaveAttribute(
      "aria-labelledby",
      (await chosen.getAttribute("id"))!,
    );
  }

  await tabs.first().focus();
  await page.keyboard.press("ArrowRight");
  await at(1);
  await page.keyboard.press("End");
  await at(last);
  await page.keyboard.press("ArrowRight");
  await at(0);
  await page.keyboard.press("ArrowLeft");
  await at(last);
  await page.keyboard.press("Home");
  await at(0);
});

test("eight categories fit without scrolling the page", async ({ page, request }) => {
  // Read before any route, so the handler waits for nothing and cannot outlive the test.
  const [first] = await (await api(request)).get("/categories");
  const eight = Array.from({ length: 8 }, (_, place) => ({
    ...first,
    key: `invented_${place + 1}`,
    label: `Invented Category ${place + 1}`,
  }));
  await page.route("**/api/v1/categories", (route) => route.fulfill({ json: eight }));
  await page.route("**/api/v1/titles?*", (route) =>
    route.fulfill({ json: { items: [], total: 0 } }),
  );
  await page.goto("/collection?category=invented_8");
  const chosen = tab(page, "Invented Category 8");
  await selected(page, "Invented Category 8");
  await expect(page.getByRole("tab")).toHaveCount(9);
  await expect(chosen).toBeInViewport({ ratio: 1 });
  const sizes = await page.getByRole("tablist").evaluate((strip) => {
    const main = document.querySelector("main")!;
    return {
      strip: strip.scrollWidth - strip.clientWidth,
      main: main.scrollWidth - main.clientWidth,
      document: document.documentElement.scrollWidth - window.innerWidth,
      down: main.scrollTop,
      smallest: Math.min(
        ...[...strip.children].flatMap((child) => {
          const box = child.getBoundingClientRect();
          return [box.width, box.height];
        }),
      ),
    };
  });
  expect(sizes.strip).toBeGreaterThan(0);
  expect(sizes.main).toBeLessThanOrEqual(0);
  expect(sizes.document).toBeLessThanOrEqual(0);
  expect(sizes.down).toBe(0);
  expect(sizes.smallest).toBeGreaterThanOrEqual(44);

  await chosen.focus();
  await page.keyboard.press("Home");
  await selected(page, "All");
  await expect(tab(page, "All")).toBeInViewport({ ratio: 1 });
  await page.unrouteAll({ behavior: "wait" });
});
