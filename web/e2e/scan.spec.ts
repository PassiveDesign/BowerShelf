// Scanning with a pretend barcode reader or a pretend camera. No real camera is used.
import { expect, test, type Page } from "@playwright/test";

import { bars, ean13 as barcode, film, isbn, READER } from "./bars";
import { api, named, openType, record, state, titles } from "./helpers";
import { copied, upToDate } from "./offline";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

/** A reader that sees `code`, and a camera that shows a redrawn square, or refuses as `refused`. */
async function pretend(page: Page, code: string, refused = ""): Promise<void> {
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
        if (refuse) throw new DOMException("No", refuse as string);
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
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: {
        code,
        remembered: [],
        found: [
          {
            lookup: "discogs",
            label: "Discogs",
            categories: ["vinyl"],
            candidates: [candidate(number, name), candidate(number + 1, `${name} again`)].map(
              (item) => ({ ...item, categories: ["vinyl"] }),
            ),
            more: false,
            problem: null,
          },
        ],
        shop: null,
        by_title: [],
      },
    }),
  );
  // Nothing more to tell them apart by.
  await page.route("**/api/v1/lookups/details", (route) => {
    const { ref } = route.request().postDataJSON() as { ref: string };
    const nothing = { year: null, date: "", country: "", format: "", companies: [], codes: [] };
    return route.fulfill({ json: { ref, notes: "", ...nothing } });
  });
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
  // It may be asked by itself meanwhile, and the button goes: the matches are what counts.
  if (await ask.isVisible()) await ask.click({ timeout: 10_000 }).catch(() => {});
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

test("offers typing when the reader cannot load, and tries again", async ({
  page,
  context,
  request,
}, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Reader Missing", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await context.route(READER, (route) => route.abort());
  await film(page, bars(code));
  await page.goto("/");
  await expect(page.getByText("The barcode reader could not be stored")).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByText("Up to date", { exact: true })).toHaveCount(0);
  // The rest of the app works.
  await openType(page, "Vinyl");
  await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
  await expect(titles(page).getByRole("link", { name: new RegExp(name) })).toBeVisible();

  await page.goto("/scan");
  await expect(page.getByText("The barcode reader could not be loaded")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { cameraAsked: number }).cameraAsked))
    .toBe(0);
  await expect(page.getByText("This browser cannot scan")).toHaveCount(0);
  await typed(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();

  await context.unroute(READER);
  await page.getByRole("button", { name: "Try again" }).click();
  // Back to the camera, which reads the drawn code with the reader that now loads.
  await page.getByRole("button", { name: "Scan another" }).click();
  await expect(page).toHaveURL(new RegExp(`/scan\\?code=${code}$`), { timeout: 60_000 });
  await link(page, "Home").click();
  await page.getByRole("button", { name: /^(Sync now|Try again)$/ }).click();
  await upToDate(page);
});

test("falls back to typing when there is no camera", async ({ page, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("No Camera", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await pretend(page, code, "NotFoundError");
  await copied(page, "/scan");
  await expect(page.getByText("No camera was found")).toBeVisible();
  await typed(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
});

test("does not download the reader where the browser has its own", async ({
  page,
  context,
  request,
}, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Own Reader", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  const asked: string[] = [];
  context.on("request", (sent) => asked.push(sent.url()));
  await pretend(page, code);
  await page.goto("/");
  await upToDate(page);
  await page.goto("/scan");
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
  expect(asked.filter((address) => READER.test(address))).toEqual([]);
  expect(await page.evaluate(() => caches.has("bowershelf-reader"))).toBe(false);
});

test("asks no other site for anything", async ({ page, context, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Own Server Only", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  const asked: string[] = [];
  context.on("request", (sent) => {
    if (sent.url().startsWith("http")) asked.push(sent.url());
  });
  await film(page, bars(code));
  await page.goto("/");
  await upToDate(page);
  await page.goto("/scan");
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible({
    timeout: 60_000,
  });
  await page.goto("/t/vinyl");
  await expect(page.getByText(/^[\d,]+ titles?$/)).toBeVisible();
  const here = new URL(info.project.use.baseURL!).origin;
  expect(asked.filter((address) => new URL(address).origin !== here)).toEqual([]);
  // The listener does see the reader's files.
  expect(asked.some((address) => /\/assets\/reader\.worker-/.test(address))).toBe(true);
  expect(asked.some((address) => /\/assets\/zxing_reader-/.test(address))).toBe(true);
});

test("falls back to typing when the camera is refused", async ({ page, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Refused Camera", info);
  await server.post("/titles", record(name, [{ owner: "shared" }], { barcodes: [code] }));
  await pretend(page, code, "NotAllowedError");
  await copied(page, "/scan");
  await expect(page.getByText("The camera was not allowed")).toBeVisible();
  await typed(page, code);
  await expect(page.getByRole("heading", { name: "You own this" })).toBeVisible();
});

test("a remembered barcode asks nobody", async ({ page, request }, info) => {
  const server = await api(request);
  const code = barcode();
  const name = named("Remembered", info);
  const made = await server.post(
    "/titles",
    record(name, [{ owner: "shared" }], { barcodes: [code] }),
  );
  await server.remove(`/titles/${made.id}?version=${made.version}`);
  const asked: string[] = [];
  page.on("request", (sent) => {
    if (sent.url().includes("/api/v1/lookups/")) asked.push(sent.url());
  });
  await pretend(page, code);
  await copied(page, "/scan");
  const remembered = page.getByRole("region", { name: "Remembered" });
  await expect(remembered).toContainText("You have had this before");
  await expect(remembered).toContainText(name);
  expect(asked).toEqual([]);
  await remembered.getByRole("button", { name: `Add it again: ${name}` }).click();
  await expect(page).toHaveURL(new RegExp(`/add\\?.*barcode=${code}`));
});

test("says when the allowance is used up", async ({ page }) => {
  const code = barcode();
  const message = "UPCitemdb is used up for today. You can still search by name";
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: {
        code,
        remembered: [],
        found: [],
        shop: {
          asked: true,
          label: "UPCitemdb",
          title: "",
          problem: { code: "lookup_used_up", message, seconds: 3600 },
        },
        by_title: [{ category: "vinyl", lookup: "discogs", label: "Discogs" }],
      },
    }),
  );
  await pretend(page, code);
  await copied(page, "/scan");
  await expect(page.getByText(message)).toBeVisible();
  await expect(page.getByLabel("Search for")).toBeVisible();
});

const scanned = (code: string, over: object) => ({
  code,
  remembered: [],
  found: [],
  shop: null,
  by_title: [],
  ...over,
});

const one = (ref: string, name: string, categories: string[]) => ({
  ref,
  name,
  detail: "",
  link: `https://example.test/${ref}`,
  image: null,
  categories,
});

/** The server's answers about one found thing, given to the browser. */
async function answered(page: Page, code: string, lookup: string, categories: string[]) {
  const name = `Scanned ${code}`;
  const group = {
    lookup,
    label: lookup,
    categories,
    candidates: [one("1", name, [categories.at(-1)!])],
    more: false,
    problem: null,
  };
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({ json: scanned(code, { found: [group] }) }),
  );
  await page.route("**/api/v1/lookups/details", (route) =>
    route.fulfill({
      json: {
        ref: "1",
        year: null,
        date: "",
        country: "",
        format: "",
        companies: [],
        codes: [],
        notes: "",
      },
    }),
  );
  await page.route("**/api/v1/lookups/fetch", (route) =>
    route.fulfill({
      json: {
        ref: "1",
        link: "https://example.test/1",
        draft: { name, year: null, barcodes: [], details: {} },
        image: null,
      },
    }),
  );
  await pretend(page, code);
  await copied(page, "/scan");
  await page.getByRole("button", { name: `Use this: ${name}`, exact: true }).click();
  await expect(page.getByLabel("Title (required)")).toHaveValue(name);
}

test("an ISBN opens the book form", async ({ page }) => {
  const code = isbn();
  await answered(page, code, "openlibrary", ["book"]);
  await expect(page.locator(".type-name")).toHaveText("Books");
  await expect(page).toHaveURL(/\/t\/book\/add\?/);
  await expect(page).toHaveURL(new RegExp(`barcode=${code}`));
});

test("a scanned CD opens the CD form", async ({ page }) => {
  await answered(page, barcode(), "discogs", ["vinyl", "cd"]);
  await expect(page.locator(".type-name")).toHaveText("CDs");
  await expect(page).toHaveURL(/\/t\/cd\/add\?/);
});

test("a shop title can be edited before searching", async ({ page }) => {
  const code = barcode();
  const searched: unknown[] = [];
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: scanned(code, {
        shop: { asked: true, label: "UPCitemdb", title: "Invented Quest", problem: null },
        by_title: [
          { category: "video_game", lookup: "igdb", label: "IGDB" },
          { category: "board_game", lookup: "bgg", label: "BoardGameGeek" },
        ],
      }),
    }),
  );
  await page.route("**/api/v1/lookups/search", (route) => {
    searched.push(route.request().postDataJSON());
    return route.fulfill({ json: { candidates: [one("13", "Invented Towers", [])], more: false } });
  });
  await pretend(page, code);
  await copied(page, "/scan");
  const box = page.getByLabel("Search for");
  await expect(box).toHaveValue("Invented Quest");
  // The shop named no category, so both lists are searched at once.
  const found = page.getByRole("button", { name: "Use this: Invented Towers" });
  await expect(found).toHaveCount(2);
  const first = [
    { category: "video_game", lookup: "igdb", by: "text", text: "Invented Quest" },
    { category: "board_game", lookup: "bgg", by: "text", text: "Invented Quest" },
  ];
  expect(searched).toEqual(first);
  await box.fill("Invented Towers");
  await page.getByRole("button", { name: "Board games", exact: true }).click();
  await expect(page.getByText("Searched for “Invented Towers”")).toBeVisible();
  expect(searched).toEqual([
    ...first,
    { category: "board_game", lookup: "bgg", by: "text", text: "Invented Towers" },
  ]);
});
