// 10,000 video games on a phone: how long its first copy takes and how much room it needs.
// Measured and reported, with no limit of its own.
import { expect, test } from "@playwright/test";

import { openType, titles } from "./helpers";
import { phone } from "./offline";

test("@many the first copy of 10,000 games", async ({}, info) => {
  test.setTimeout(900_000);
  const device = await phone(info, "games");
  const page = await device.start();
  const took = (from: number) => Math.round(Date.now() - from);

  let started = Date.now();
  await page.goto("/");
  await expect(page.getByText("Up to date", { exact: true })).toBeVisible({ timeout: 600_000 });
  console.log(`TIME first copy of 10,000 games ${took(started)} (${info.project.name})`);
  const size = await page.evaluate(async () => (await navigator.storage.estimate()).usage);
  console.log(`SIZE phone copy ${size} bytes (${info.project.name})`);
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);

  await device.line.cut();
  started = Date.now();
  await openType(page, "Video games");
  await expect(titles(page).getByRole("link", { name: /Game 00001/ })).toBeVisible({
    timeout: 120_000,
  });
  console.log(`TIME Collection of 10,000 games with no connection ${took(started)}`);
  await device.done();
});
