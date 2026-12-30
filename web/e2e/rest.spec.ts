// The rest of the unit's scope, at both widths.
import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { api, dialog, named, record, state } from "./helpers";
import { png } from "./picture";

test.describe("signed out", () => {
  test("sign-in form, wrong password and sign-out", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await page.getByLabel("Username").fill("first");
    await page.getByLabel("Password").fill("not the right one");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("The username or password is not right")).toBeVisible();

    await page.getByLabel("Password").fill(process.env.E2E_PASSPHRASE!);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Home" })).toBeVisible();

    await page.goto("/settings");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  });
});

test.describe("signed in", () => {
  test.use({ storageState: state("main", "first") });

  test("backs up from Settings", async ({ page }) => {
    await page.goto("/settings");
    const backups = page.getByRole("region", { name: "Backups" });
    await expect(backups.getByText("Backups are on the same disk")).toBeVisible();
    await backups.getByRole("button", { name: "Back up now" }).click();
    await expect(backups.getByRole("button", { name: "Back up now" })).toBeEnabled({
      timeout: 30_000,
    });
    await expect(backups.getByText(/· .* titles, .* pictures/)).toBeVisible();
    await expect(backups.getByRole("alert")).toHaveCount(0);
  });

  test("downloads an export", async ({ page, request }, info) => {
    const server = await api(request);
    await server.post("/titles", record(named("Exported", info)));
    await page.goto("/settings");
    const exports = page.getByRole("region", { name: "Export" });
    const fetched = async (button: RegExp) => {
      const download = page.waitForEvent("download");
      await exports.getByRole("button", { name: button }).click();
      const file = await download;
      return { name: file.suggestedFilename(), data: await readFile(await file.path()) };
    };
    const zip = await fetched(/^Everything \(JSON and photos\): /);
    expect(zip.name).toMatch(/^bowershelf-\d{4}-\d\d-\d\d\.zip$/);
    expect(zip.data.subarray(0, 2).toString()).toBe("PK");
    const csv = await fetched(/^Vinyl \(CSV\): /);
    expect(csv.name).toMatch(/^bowershelf-vinyl-.*\.csv$/);
    expect(csv.data.toString()).toContain('"Title","Year","Barcodes","Artists"');
    await expect(exports.getByRole("alert")).toHaveCount(0);
  });

  test("photo upload and cover", async ({ page, request }, info) => {
    const server = await api(request);
    const title = await server.post("/titles", record(named("Photographed", info)));
    await page.goto(`/title/${title.id}`);
    await page
      .getByLabel("Add photos")
      .setInputFiles({ name: "sleeve.png", mimeType: "image/png", buffer: png() });
    await page.getByRole("button", { name: "View photo 1" }).click();
    await dialog(page, "Photo").getByRole("button", { name: "Use as cover" }).click();

    await expect(dialog(page, "Photo")).toHaveCount(0);
    const cover = page.locator("img.cover.large");
    await expect(cover).toBeVisible();
    await expect.poll(() => cover.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(320);
    const saved = await server.get(`/titles/${title.id}`);
    expect(saved.cover_photo_id).toBe(saved.photos[0].id);
  });

  test("moving several copies", async ({ page, request }, info) => {
    const server = await api(request);
    const shelf = await server.post("/locations", { name: named("Shelf", info) });
    const names = [named("Move A", info), named("Move B", info)];
    for (const name of names) await server.post("/titles", record(name));

    await page.goto("/locations/none");
    for (const name of names) await page.getByLabel(`Select ${name}`).check();
    await page.getByRole("button", { name: "Move to…" }).click();
    const move = dialog(page, "Move 2");
    await move.getByLabel("Move to").selectOption(shelf.id);
    await move.getByRole("button", { name: "Move", exact: true }).click();

    await expect(page.locator(".toast").getByText("Moved 2")).toBeVisible();
    for (const name of names) await expect(page.getByLabel(`Select ${name}`)).toHaveCount(0);
    expect((await server.get("/locations/counts"))[shelf.id]).toBe(2);
  });

  test("restoring from the bin", async ({ page, request }, info) => {
    const server = await api(request);
    const name = named("Binned", info);
    const title = await server.post("/titles", record(name));
    await server.remove(`/titles/${title.id}?version=1`);

    await page.goto("/bin");
    await page.getByRole("button", { name: `Restore ${name}` }).click();
    await expect(page.locator(".toast").getByText(`Restored ${name}`)).toBeVisible();
    await expect(page.getByRole("button", { name: `Restore ${name}` })).toHaveCount(0);
    expect((await server.get(`/titles/${title.id}`)).copies).toHaveLength(1);
  });

  test("asks before making a second stack of the same card", async ({ page, request }, info) => {
    const server = await api(request);
    const title = await server.post("/titles", {
      category: "magic",
      name: named("Card", info),
      details: { set_code: "abc", collector_number: "7" },
      copies: [{ owner: server.user.id, quantity: 2, details: { finish: "nonfoil" } }],
    });
    await page.goto(`/title/${title.id}`);
    await page.getByRole("button", { name: "Add a copy" }).click();
    await dialog(page, "Add a copy").getByRole("button", { name: "Save" }).click();
    await page.getByRole("button", { name: "Add to that stack" }).click();

    await expect(dialog(page, "Add a copy")).toHaveCount(0);
    const saved = await server.get(`/titles/${title.id}`);
    expect(saved.copies.map((copy: { quantity: number }) => copy.quantity)).toEqual([3]);
  });

  test("the theme choice survives a reload", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await page.goto("/settings");
    await page.getByLabel("Theme").selectOption("light");
    await expect(page.locator("html")).toHaveAttribute("data-mode", "light");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-mode", "light");
    await expect(page.getByLabel("Theme")).toHaveValue("light");
  });

  test("main screens do not scroll sideways or log errors", async ({ page, request }, info) => {
    test.setTimeout(120_000);
    const server = await api(request);
    const long = `${named("Unbroken", info)} ${"x".repeat(120)}`;
    const title = await server.post("/titles", record(long));
    const problems: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") problems.push(message.text());
    });
    page.on("pageerror", (error) => problems.push(error.message));
    const screens = [
      "/",
      "/?q=Unbroken",
      "/add?barcode=4006381333931",
      "/t/vinyl",
      "/t/vinyl/add",
      "/t/vinyl/wishlist",
      "/t/vinyl/more",
      "/t/magic/import",
      `/title/${title.id}`,
      "/wishlists",
      "/more",
      "/settings",
      "/locations",
      "/bin",
      "/scan",
      "/needs",
      "/waiting",
    ];
    // The narrowest phone the brief names, then this project's own width.
    for (const width of [360, page.viewportSize()!.width]) {
      await page.setViewportSize({ width, height: 740 });
      for (const path of screens) {
        await page.goto(path);
        await page.waitForLoadState("networkidle");
        const wider = await page.evaluate(() => {
          const main = document.querySelector("main")!;
          return Math.max(
            main.scrollWidth - main.clientWidth,
            document.documentElement.scrollWidth - window.innerWidth,
          );
        });
        expect(wider, `${path} at ${width} px`).toBeLessThanOrEqual(0);
      }
    }
    expect(problems).toEqual([]);
  });
});
