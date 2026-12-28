// An automated accessibility check of every main page and dialog, light and dark.
import AxeBuilder from "@axe-core/playwright";
import { expect, request as requests, test, type Page } from "@playwright/test";

import { state, url } from "./helpers";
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
        bad.push(...(await check(page, `${screen.name} ${scheme} ${info.project.name}`)));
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
