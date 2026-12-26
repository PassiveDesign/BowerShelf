// Acceptance 3, with a pretend barcode reader and a pretend camera. No real camera is used.
import { expect, test, type Page } from "@playwright/test";

import { api, named, record, state } from "./helpers";
import { upToDate } from "./offline";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

/** A valid EAN-13 that no other test uses. */
function barcode(): string {
  const body = `20${String(Math.floor(Math.random() * 1e10)).padStart(10, "0")}`;
  const total = [...body]
    .reverse()
    .reduce((sum, digit, place) => sum + Number(digit) * (place % 2 ? 1 : 3), 0);
  return body + String((10 - (total % 10)) % 10);
}

/** A reader that sees `code`, and a camera that shows a redrawn square. */
async function pretend(page: Page, code: string, refused = false): Promise<void> {
  await page.addInitScript(
    ([seen, refuse]) => {
      class Reader {
        static async getSupportedFormats() {
          return ["ean_13", "upc_a"];
        }
        async detect() {
          return [{ format: "ean_13", rawValue: seen as string }];
        }
      }
      Object.assign(window, { BarcodeDetector: Reader });
      navigator.mediaDevices.getUserMedia = async () => {
        if (refuse) throw new DOMException("No", "NotAllowedError");
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 64;
        const draw = canvas.getContext("2d")!;
        let turn = 0;
        setInterval(() => {
          draw.fillStyle = turn++ % 2 ? "#222" : "#ddd";
          draw.fillRect(0, 0, 64, 64);
        }, 50);
        return canvas.captureStream();
      };
    },
    [code, refused] as const,
  );
}

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });

async function typed(page: Page, code: string): Promise<void> {
  await page.getByRole("textbox", { name: "Barcode" }).fill(code);
  await page.getByRole("button", { name: "Look up" }).first().click();
}

test("says you own this from the phone's copy, offline", async ({
  page,
  context,
  request,
}, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Scanned", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await pretend(page, code);
  await page.goto("/");
  await upToDate(page);

  await context.setOffline(true);
  await page.getByRole("link", { name: "Scan a barcode" }).click();
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Result" }).getByRole("link", { name })).toBeVisible();
});

test("saves an unknown code offline and lists it with candidates", async ({
  page,
  context,
  request,
}, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Found Later", info);
  const number = Math.floor(Math.random() * 1e8) + 1000;
  const candidate = (ref: number, title: string) => ({
    ref: String(ref),
    name: title,
    detail: "1987 · Nowhere",
    link: `https://www.discogs.com/release/${ref}`,
    image: null,
  });
  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({
      json: {
        candidates: [candidate(number, name), candidate(number + 1, `${name} again`)],
        more: false,
      },
    }),
  );
  await page.route("**/api/v1/lookups/fetch", (route) =>
    route.fulfill({
      json: {
        ref: String(number),
        link: `https://www.discogs.com/release/${number}`,
        draft: {
          name,
          year: 1987,
          barcodes: [],
          details: { artists: ["Artist One"], discogs_id: number },
        },
        image: null,
      },
    }),
  );
  await pretend(page, code);
  await page.goto("/");
  await upToDate(page);

  await context.setOffline(true);
  await page.getByRole("link", { name: "Scan a barcode" }).click();
  await page.getByLabel("Owner").selectOption({ label: "Shared" });
  await page.getByLabel("Note").fill("Seen in a shop");
  await page.getByRole("button", { name: "Save for later" }).click();
  await expect(page.getByText("This barcode is already saved for later")).toBeVisible();

  await context.setOffline(false);
  await link(page, "Home").click();
  await upToDate(page);
  await page.getByRole("link", { name: "See what needs details" }).click();
  const item = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: code }) });
  await expect(item).toContainText("Seen in a shop");
  // Only the first few are looked up without being asked.
  const ask = item.getByRole("button", { name: "Look up" });
  if (await ask.isVisible()) await ask.click();
  await expect(item.getByRole("button", { name: /^Use this/ })).toHaveCount(2);
  expect((await server.get(`/titles?barcode=${code}`)).total).toBe(0);

  await item.getByRole("button", { name: `Use this: ${name}`, exact: true }).click();
  await expect(page.getByLabel("Title (required)")).toHaveValue(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();

  expect((await server.get(`/titles?barcode=${code}`)).total).toBe(1);
  const left = await server.get("/scans");
  expect(left.items.filter((scan: { code: string }) => scan.code === code)).toEqual([]);
});

test("offers typed entry without a detector", async ({ page, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Typed In", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      Object.assign(window, { cameraAsked: true });
      throw new Error("not expected");
    };
  });
  await page.goto("/scan");
  await expect(page.getByText("This browser cannot scan")).toBeVisible();
  await typed(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
  expect(await page.evaluate(() => "cameraAsked" in window)).toBe(false);
});

test("falls back to typing when the camera is refused", async ({ page, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Refused Camera", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await pretend(page, code, true);
  await page.goto("/scan");
  await expect(page.getByText("The camera was not allowed")).toBeVisible();
  await typed(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
});
