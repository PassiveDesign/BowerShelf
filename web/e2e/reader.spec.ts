// Acceptance 2: the real bundled reader reads drawn barcodes from a pretend camera.
import { expect, test } from "@playwright/test";

import { bars, ean13, film, upcA } from "./bars";
import { api, named, record, state } from "./helpers";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

for (const [kind, make] of [
  ["EAN-13", ean13],
  ["UPC-A", upcA],
] as const) {
  test(`reads a drawn ${kind} with the bundled reader`, async ({ page, request }, info) => {
    const server = await api(request);
    const code = make();
    // A UPC-A is kept as the EAN-13 with a leading zero.
    const stored = code.padStart(13, "0");
    const name = named(`Drawn ${kind}`, info);
    await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
    await film(page, bars(code));
    await page.goto("/scan");
    expect(await page.evaluate(() => "BarcodeDetector" in window)).toBe(false);
    await expect(page).toHaveURL(new RegExp(`/scan\\?code=${stored}$`), { timeout: 60_000 });
    await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
    await expect(
      page.getByRole("region", { name: "Result" }).getByRole("link", { name }),
    ).toBeVisible();
    // Reading is off the page's thread.
    expect(page.workers()).toHaveLength(1);
    await expect(page.getByText("This browser cannot scan")).toHaveCount(0);
  });
}
