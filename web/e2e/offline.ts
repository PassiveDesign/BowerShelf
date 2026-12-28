// A browser that can be closed and opened again, as a phone's can, with the worker allowed.
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  chromium,
  expect,
  type BrowserContext,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { state } from "./helpers";

export async function phone(info: TestInfo) {
  const folder = mkdtempSync(join(tmpdir(), "bowershelf-phone-"));
  const { cookies } = JSON.parse(readFileSync(state("main", "first"), "utf8"));
  let context: BrowserContext | undefined;
  return {
    /** Open the browser on the same folder. */
    async start(options: { offline?: boolean } = {}): Promise<Page> {
      context = await chromium.launchPersistentContext(folder, {
        baseURL: info.project.use.baseURL,
        viewport: info.project.use.viewport,
        hasTouch: info.project.use.hasTouch,
        serviceWorkers: "allow",
      });
      await context.addCookies(cookies);
      if (options.offline) await context.setOffline(true);
      return context.pages()[0] ?? context.newPage();
    },
    context: () => context!,
    async close(): Promise<void> {
      await context?.close();
      context = undefined;
    },
  };
}

/** The copy is complete and current. */
export async function upToDate(page: Page): Promise<void> {
  await expect(page.getByText("Up to date", { exact: true })).toBeVisible({ timeout: 60_000 });
}

/**
 * Open a page once the phone's first copy is made. Its progress line appears above the page and
 * moves everything down, so that a click already on its way can miss its button.
 */
export async function copied(page: Page, path: string): Promise<void> {
  await page.goto("/");
  await upToDate(page);
  await page.goto(path);
}

/** On the home page, synced, and with the worker in charge. */
export async function settled(page: Page): Promise<void> {
  await page.goto("/");
  await upToDate(page);
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}
