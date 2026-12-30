// A browser that can be closed and opened again, as a phone's can, with the worker allowed.
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  chromium,
  expect,
  firefox,
  type BrowserContext,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { state, url, type Server } from "./helpers";
import { line } from "./line";

/** `target` stands between the phone and the server, when a test needs it to. */
export async function phone(info: TestInfo, server: Server = "main", target = url(server)) {
  const folder = mkdtempSync(join(tmpdir(), "bowershelf-phone-"));
  const { cookies } = JSON.parse(readFileSync(state(server, "first"), "utf8"));
  const engine = info.project.use.browserName === "firefox" ? firefox : chromium;
  // The phone's own way to the server, which the test can take away.
  const wire = await line(target);
  let context: BrowserContext | undefined;
  return {
    line: wire,
    /** Open the browser on the same folder. */
    async start(options: { offline?: boolean } = {}): Promise<Page> {
      if (options.offline) await wire.cut();
      context = await engine.launchPersistentContext(folder, {
        baseURL: wire.url,
        viewport: info.project.use.viewport,
        hasTouch: info.project.use.hasTouch,
        serviceWorkers: "allow",
      });
      await context.addCookies(cookies);
      return context.pages()[0] ?? context.newPage();
    },
    context: () => context!,
    /** Close the browser. The line stays as it is. */
    async close(): Promise<void> {
      await context?.close();
      context = undefined;
    },
    async done(): Promise<void> {
      await context?.close();
      context = undefined;
      await wire.close();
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
