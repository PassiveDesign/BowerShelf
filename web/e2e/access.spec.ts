// An automated accessibility check of every main page and dialog, light and dark.
import AxeBuilder from "@axe-core/playwright";
import { expect, request as requests, test, type Page } from "@playwright/test";

import { api, menu, named, record, state, tile, url } from "./helpers";
import { upToDate } from "./offline";
import { DIALOGS, furnish, SCREENS } from "./pages";

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** No rule is switched off. Serious and critical findings fail; lesser ones are printed. */
async function check(page: Page, where: string): Promise<string[]> {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const found = violations.map(
    (v) =>
      `${where}: ${v.impact} ${v.id} on ${v.nodes.map((node) => node.target.join(" ")).join(", ")}`,
  );
  for (const line of found) console.log(`AXE ${line}`);
  return found.filter((line) => /: (serious|critical) /.test(line));
}

/** One heading, a name for the tab, and nothing sideways on a narrow screen or in large text. */
async function shape(page: Page, where: string): Promise<string[]> {
  const faults: string[] = [];
  const headings = await page.getByRole("heading", { level: 1 }).count();
  if (headings !== 1) faults.push(`${where}: ${headings} h1 headings`);
  const title = await page.title();
  if (!title.endsWith("BowerShelf")) faults.push(`${where}: the page is titled ${title}`);
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: 320, height: size.height });
  for (const text of ["100%", "200%"]) {
    const wider = await page.evaluate((text) => {
      document.documentElement.style.fontSize = text;
      const main = document.querySelector("main")!;
      return Math.max(
        main.scrollWidth - main.clientWidth,
        document.documentElement.scrollWidth - window.innerWidth,
      );
    }, text);
    if (wider > 0) faults.push(`${where}: ${wider} px sideways at 320 px, text at ${text}`);
  }
  return faults;
}

test.skip(({ browserName }) => browserName !== "chromium", "Chromium is enough for this");

for (const scheme of ["light", "dark"] as const) {
  test(`pages, ${scheme}`, async ({ browser, contextOptions }, info) => {
    test.setTimeout(600_000);
    const server = await requests.newContext({
      baseURL: url("main"),
      storageState: state("main", "first"),
    });
    const data = await furnish(server, info, `page ${scheme}`);
    const bad: string[] = [];
    for (const screen of SCREENS) {
      const context = await browser.newContext({
        ...contextOptions,
        ...info.project.use,
        baseURL: url("main"),
        colorScheme: scheme,
        storageState: screen.signedOut ? undefined : state("main", "first"),
      });
      context.setDefaultTimeout(30_000);
      const page = await context.newPage();
      await test.step(screen.name, async () => {
        await screen.open(page, data);
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        const where = `${screen.name} ${scheme} ${info.project.name}`;
        bad.push(...(await check(page, where)));
        bad.push(...(await shape(page, where)));
      });
      await context.close();
    }
    expect(bad).toEqual([]);
  });

  test(`dialogs, ${scheme}`, async ({ browser, contextOptions }, info) => {
    test.setTimeout(600_000);
    const server = await requests.newContext({
      baseURL: url("main"),
      storageState: state("main", "first"),
    });
    const data = await furnish(server, info, `dialog ${scheme}`);
    const bad: string[] = [];
    for (const dialog of DIALOGS) {
      if (dialog.phoneOnly && info.project.name !== "phone") continue;
      const context = await browser.newContext({
        ...contextOptions,
        ...info.project.use,
        baseURL: url("main"),
        colorScheme: scheme,
        storageState: state("main", "first"),
      });
      context.setDefaultTimeout(30_000);
      const page = await context.newPage();
      await test.step(dialog.name, async () => {
        console.log(`DIALOG ${dialog.name}`);
        await (await dialog.opener(page, data, server)).click();
        await expect(page.getByRole("dialog", { name: dialog.title })).toBeVisible();
        bad.push(...(await check(page, `${dialog.name} ${scheme} ${info.project.name}`)));
      });
      await context.close();
    }
    expect(bad).toEqual([]);
  });
}

test("after a move the heading has the focus and names the page", async ({ browser, contextOptions }, info) => {
  const context = await browser.newContext({
    ...contextOptions,
    ...info.project.use,
    baseURL: url("main"),
    storageState: state("main", "first"),
  });
  const page = await context.newPage();
  await page.goto("/");
  await upToDate(page);
  const landed = async (name: string, title: string) => {
    await expect(page.getByRole("heading", { level: 1, name, exact: true })).toBeFocused();
    await expect(page).toHaveTitle(title);
  };
  await tile(page, "Vinyl").click();
  await landed("Collection", "Collection · Vinyl · BowerShelf");
  const server = await api(page.request);
  const name = named("Landed", info);
  await server.post("/titles", record(name));
  await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
  await page.getByRole("main").getByRole("link", { name: new RegExp(name) }).first().click();
  await landed(name, `${name} · Vinyl · BowerShelf`);
  await menu(page, "Collection").click();
  await landed("Collection", "Collection · Vinyl · BowerShelf");
  await menu(page, "Add").click();
  await landed("Add", "Add · Vinyl · BowerShelf");
  await menu(page, "Wishlist").click();
  await landed("Wishlist", "Wishlist · Vinyl · BowerShelf");
  await menu(page, "More").click();
  await landed("More", "More · Vinyl · BowerShelf");
  await page.getByRole("main").getByRole("link", { name: /^Bin/ }).click();
  await landed("Bin", "Bin · Vinyl · BowerShelf");
  await page.goBack();
  await landed("More", "More · Vinyl · BowerShelf");
  await menu(page, "Home").click();
  await landed("Home", "Home · BowerShelf");
  await page.getByRole("main").getByRole("link", { name: /^Wishlists/ }).click();
  await landed("Wishlists", "Wishlists · BowerShelf");
  await context.close();
});
