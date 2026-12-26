// Acceptance 4: home, a list, a detail page and the add form, light and dark. And scanning.
import { expect, test } from "@playwright/test";

import { api, record, state } from "./helpers";
import { png } from "./picture";

test.use({ storageState: state("main", "first") });

test("takes screenshots", async ({ page, request }) => {
  const server = await api(request);
  const second = await server.person("Second");
  const copies = [
    {
      owner: server.user.id,
      price_cents: 3500,
      notes: "Gatefold sleeve",
      details: { media_condition: "VG+", sleeve_condition: "VG" },
    },
    { owner: second.id },
  ];
  const title = await server.post("/titles", record("Invented Sessions", copies, { year: 1973 }));
  const saved = await server.get(`/titles/${title.id}`);
  await server.upload(saved.copies[0].id, png());

  const screens = [
    ["home", "/", "Recently added"],
    ["list", "/collection?sort=created_at&order=desc", "Invented Sessions"],
    ["detail", `/title/${title.id}`, "Gatefold sleeve"],
    ["add", "/add", "What is this?"],
    ["scan", "/scan", "This browser cannot scan"],
  ];
  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ]) {
    await page.setViewportSize({ width: width!, height: height! });
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      for (const [name, path, text] of screens) {
        await page.goto(path!);
        await expect(page.getByText(text!).first()).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
      }
    }
  }
});
