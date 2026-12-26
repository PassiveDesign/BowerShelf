// Lookups and the import, at both widths. The server has no network, so the replies that
// would need a vendor are supplied here; everything else is the real server.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

import { api, dialog, named, record, state } from "./helpers";
import { png } from "./picture";

test.use({ storageState: state("main", "first") });

const candidate = (ref: string, name: string) => ({
  ref,
  name,
  detail: "1987 · Nowhere",
  link: `https://www.discogs.com/release/${ref}`,
  image: null,
});

const fetched = (ref: string, name: string) => ({
  ref,
  link: `https://www.discogs.com/release/${ref}`,
  draft: {
    name,
    year: 1987,
    barcodes: [],
    details: { label: "Label One", artists: ["Artist One"], discogs_id: Number(ref) },
  },
  image: null,
});

async function pressings(page: Page): Promise<void> {
  const names: Record<string, string> = { "1": "First Pressing", "2": "Second Pressing" };
  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({
      json: {
        candidates: Object.entries(names).map(([ref, name]) => candidate(ref, name)),
        more: false,
      },
    }),
  );
  await page.route("**/api/v1/lookups/fetch", (route) => {
    const { ref } = route.request().postDataJSON() as { ref: string };
    return route.fulfill({ json: fetched(ref, names[ref]!) });
  });
  await page.goto("/add");
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Look for").fill("album");
  await page.getByLabel("Look for").press("Enter");
  await expect(page.getByText("Data provided by Discogs.")).toBeVisible();
}

test("offers several pressings and picks none", async ({ page }) => {
  await pressings(page);
  await expect(page.getByRole("button", { name: /^Use this/ })).toHaveCount(2);
  await expect(page.getByLabel("Title (required)")).toHaveValue("");

  await page.getByRole("button", { name: "Use this: Second Pressing" }).click();
  await expect(page.getByLabel("Title (required)")).toHaveValue("Second Pressing");
  await expect(page.getByLabel("Year")).toHaveValue("1987");
});

test("keeps typed values until they are chosen", async ({ page }) => {
  await pressings(page);
  await page.getByLabel("Label", { exact: true }).fill("My Label");
  await page.getByRole("button", { name: "Use this: First Pressing" }).click();

  const sheet = dialog(page, "What Discogs says");
  await expect(sheet.getByText("My Label")).toBeVisible();
  await expect(sheet.getByText("Label One")).toBeVisible();
  await sheet.getByRole("button", { name: "Use ticked" }).click();

  await expect(sheet).toHaveCount(0);
  await expect(page.getByLabel("Label", { exact: true })).toHaveValue("My Label");
  await expect(page.getByLabel("Title (required)")).toHaveValue("First Pressing");
});

test("shows a live image and the credit", async ({ page, request }, info) => {
  const server = await api(request);
  const body = record(named("Live Image", info), [{ owner: "shared" }], {
    details: { artists: ["Artist One"], discogs_id: 1 },
  });
  const title = await server.post("/titles", body);
  const address = "https://i.discogs.com/signed/invented.png";
  const release = "https://www.discogs.com/release/1";
  await page.route("**/api/v1/titles/*/live-image", (route) =>
    route.fulfill({ json: { url: address, link: release } }),
  );
  await page.route(address, (route) =>
    route.fulfill({ contentType: "image/png", body: png() }),
  );

  await page.goto(`/title/${title.id}`);
  const cover = page.locator("img.cover.large");
  await expect(cover).toHaveAttribute("src", address);
  // It loads under the server's own content policy.
  await expect.poll(() => cover.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(320);
  const credit = page.getByRole("link", { name: "Data provided by Discogs." });
  await expect(credit).toHaveAttribute("href", release);
  await expect(credit).toHaveAttribute("rel", "noopener");
});

test("says which key is missing", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByText("No key. Set BOWERSHELF_DISCOGS_TOKEN")).toBeVisible();

  await page.goto("/add");
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Look for").fill("album");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(
    page.getByText("Discogs needs a key. You can still add this by hand"),
  ).toBeVisible();
});

test("previews and confirms an import", async ({ page }) => {
  const row = (line: number, name: string) => ({ line, name, detail: "ABC 1" });
  const fresh = { quantity: 1, price_cents: 150, have: 0 };
  // Held back until the form has been looked at with the preview still being made.
  let answer = () => {};
  const held = new Promise<void>((resolve) => (answer = resolve));
  await page.route("**/api/v1/imports/preview", async (route) => {
    await held;
    await route.fulfill({
      json: {
        digest: "invented-digest",
        currency: "AUD",
        counts: {
          rows: 3,
          cards: 3,
          titles: 2,
          new: 2,
          same: 0,
          changed: 0,
          removed: 0,
          missing: 0,
          unmatched: 1,
        },
        new: [
          { ...row(1, "Card One"), ...fresh, similar: false },
          { ...row(2, "Card Two"), ...fresh, similar: true },
        ],
        changed: [],
        removed: [],
        missing: [],
        unmatched: [{ ...row(3, "Card Three"), reason: "There is no such card" }],
        unmatched_csv: "Name,Reason\r\nCard Three,There is no such card\r\n",
        earlier: [],
      },
    });
  });
  const sent: unknown[] = [];
  await page.route("**/api/v1/imports", (route) => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({
      status: 201,
      json: { batch_id: "b", titles_added: 1, added: 1, changed: 0 },
    });
  });

  await page.goto("/import");
  await page.getByLabel("Moxfield CSV file").setInputFiles({
    name: "haves.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("invented file"),
  });
  await page.getByLabel("Owner").selectOption("shared");
  await page.getByRole("button", { name: "Preview" }).click();

  // The reply must not end up beside choices it was not made with.
  const choices = ["Moxfield CSV file", "Owner", "Currency"];
  for (const label of choices) await expect(page.getByLabel(label)).toBeDisabled();
  answer();

  await expect(page.getByLabel("Add row 1: Card One")).toBeChecked();
  await expect(page.getByLabel("Add row 2: Card Two")).not.toBeChecked();
  await expect(page.getByText("There is no such card")).toBeVisible();
  for (const label of choices) await expect(page.getByLabel(label)).toBeEnabled();

  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download as CSV" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("unmatched.csv");
  expect(readFileSync(await download.path(), "utf8")).toContain("Card Three,There is no such");

  await page.getByRole("button", { name: "Import 1 row" }).click();
  await expect(page.getByRole("heading", { name: "Imported" })).toBeVisible();
  expect(sent).toEqual([
    {
      category: "magic",
      importer: "moxfield",
      text: "invented file",
      owner: "shared",
      currency: "AUD",
      location_id: null,
      digest: "invented-digest",
      add: [1],
      change: [],
    },
  ]);
});
