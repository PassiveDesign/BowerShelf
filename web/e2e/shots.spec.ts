// Home, a detail page, the add forms and scanning, light and dark.
// Then what a phone shows with no connection, backups and the file inputs.
import { expect, request as requests, test, type Page } from "@playwright/test";

import { film } from "./bars";
import { collection, stored } from "./collection-of-covers";
import { api, openAdd, record, state, url } from "./helpers";
import { upToDate } from "./offline";
import { elsewhere, furnish, offline, SCREENS, withKeys } from "./pages";
import { png } from "./picture";
import { played } from "./played";
import { comparison, searched } from "./pressings";
import { account, app, imported } from "./steam";
import { standIns } from "./vendor-pictures";

test.use({ storageState: state("main", "first") });

// One invented title in each category, beside the record.
const OTHERS = [
  [
    "cd",
    "Invented Disc",
    { artists: ["Artist One"], label: "Label One", genres: ["Jazz"], discs: 1 },
    { media_condition: "NM", case_condition: "VG", matrix_runout: "INV-2001-A" },
  ],
  [
    "book",
    "Invented Volume",
    { authors: ["Writer One"], publisher: "Press One", format: "Paperback", pages: 320 },
    { condition: "very_good", signed: "yes" },
  ],
  [
    "video_game",
    "Invented Quest",
    { platform: "Console One", region: "PAL", developer: "Studio One", genres: ["Puzzle"] },
    { completeness: "complete", condition: "good" },
  ],
  [
    "board_game",
    "Invented Towers",
    { designers: ["Designer One"], min_players: 2, max_players: 4, play_time: 45, bgg_id: 13 },
    { condition: "new", complete: "yes", sleeved: "no" },
  ],
  ["magic", "Invented Card", { set_code: "inv", collector_number: "1" }, { finish: "nonfoil" }],
] as const;

test("takes screenshots", async ({ page, request }) => {
  test.setTimeout(600_000);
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

  const made: Record<string, string> = {};
  for (const [category, name, details, held] of OTHERS) {
    const body = { category, name, details, copies: [{ owner: "shared", details: held }] };
    made[category] = (await server.post("/titles", body)).id;
  }
  // No test asks BoardGameGeek for anything: its logo here is a stand-in.
  await page.route("https://cf.geekdo-images.com/**", (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
  await page.route("**/api/v1/lookups/search", (route) => route.fulfill({ json: searched(9) }));
  await page.route("**/api/v1/lookups/details", (route) => {
    const { ref } = route.request().postDataJSON() as { ref: string };
    return route.fulfill({ json: comparison(ref) });
  });

  const screens = [
    ["home", "/", "Wishlists:"],
    ["detail", `/title/${title.id}`, "Gatefold sleeve"],
    ["scan", "/scan", ""],
  ];
  // A camera that films a white wall, so that nothing is read.
  await film(page, "");
  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ]) {
    await page.setViewportSize({ width: width!, height: height! });
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      for (const [name, path, text] of screens) {
        await page.goto(path!);
        if (text) {
          await expect(page.getByText(text).first()).toBeVisible();
        } else {
          const camera = page.getByLabel("Camera");
          await expect(camera).toBeVisible({ timeout: 60_000 });
          await expect
            .poll(() => camera.evaluate((video: HTMLVideoElement) => video.videoWidth))
            .toBeGreaterThan(0);
        }
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
      }
      const shot = async (name: string) => {
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
      };
      // Tall enough for a whole form, list or page: the page scrolls inside itself.
      for (const [category, name] of OTHERS) {
        if (category === "magic") continue;
        await page.setViewportSize({ width: width!, height: 2000 });
        await page.goto(`/t/${category}/add`);
        await expect(page.getByText("What is this?")).toBeVisible();
        await shot(`add-${category}`);
        await page.setViewportSize({ width: width!, height: 1200 });
        await page.goto(`/title/${made[category]}`);
        await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
        await shot(`detail-${category}`);
      }
      await page.setViewportSize({ width: width!, height: 3600 });
      await page.goto("/t/vinyl/add");
      await page.getByLabel("Look for").fill("album");
      await page.getByLabel("Look for").press("Enter");
      await expect(page.getByText("Details for 9 of 9")).toBeVisible();
      await shot("pressings-before");
      await page.getByLabel("What is etched near the label?").fill("INV-1002");
      await expect(page.locator("mark").first()).toBeVisible();
      await shot("pressings-after");
      await page.setViewportSize({ width: width!, height: height! });
    }
  }
});

/** What is new in 1.3: a type first, then what is inside it. */
const TYPES = [
  ["search", "/?q=Invented", "Home"],
  ["collection-vinyl", "/t/vinyl", "Collection"],
  ["collection-magic", "/t/magic", "Collection"],
  ["add-vinyl", "/t/vinyl/add", "Add"],
  ["add-magic", "/t/magic/add", "Add"],
  ["wishlist-vinyl", "/t/vinyl/wishlist", "Wishlist"],
  ["wishlist-magic", "/t/magic/wishlist", "Wishlist"],
  ["wishlists", "/wishlists", "Wishlists"],
  ["more-type", "/t/vinyl/more", "More"],
] as const;

test("takes screenshots of the types", async ({ browser, contextOptions, request }, info) => {
  test.setTimeout(900_000);
  const server = await api(request);
  await server.post("/titles", record("Invented Wanted Record", [], { wishlist: { priority: 1 } }));
  await server.post("/titles", {
    category: "magic",
    name: "Invented Wanted Card",
    details: { set_code: "inv", collector_number: "2" },
    wishlist: { priority: 2 },
  });
  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ] as const) {
    for (const scheme of ["light", "dark"] as const) {
      const shot = async (name: string, open: (page: Page) => Promise<void>) => {
        const context = await browser.newContext({
          ...contextOptions,
          ...info.project.use,
          baseURL: url("main"),
          viewport: { width, height },
          colorScheme: scheme,
          storageState: state("main", "first"),
        });
        context.setDefaultTimeout(30_000);
        const page = await context.newPage();
        await open(page);
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
        await context.close();
      };
      await shot("home-empty", async (page) => {
        const none = { recent: [], counts: [], wanted: 0 };
        await page.route("**/api/v1/home", (route) => route.fulfill({ json: none }));
        await page.goto("/");
        await expect(page.getByText("Nothing on the shelves yet.")).toBeVisible();
      });
      for (const [name, path, heading] of TYPES) {
        await shot(name, async (page) => {
          await page.setViewportSize({ width, height: 1200 });
          await page.goto(path);
          await expect(
            page.getByRole("heading", { level: 1, name: heading, exact: true }),
          ).toBeVisible();
          if (name === "search") {
            await expect(page.getByRole("link", { name: /^See all / }).first()).toBeVisible();
          }
        });
      }
      await shot("scan-other", async (page) => {
        await film(page, "");
        await elsewhere(page);
      });
    }
  }
});

/** Screens of the accessibility run, photographed: the name of the file and of the screen. */
const AGAIN = [
  ["no-copy", "no copy"],
  ["home-backup", "home with a failed backup"],
  ["import", "import with a preview"],
  ["photos", "title"],
] as const;

/** What is new in 1.1: a game scan's two answers, and each step of an account's import. */
const GAMES = [
  ["scan-game", "scan that names a game"],
  ["scan-nobody", "scan nobody knows"],
  ["bgg-no-key", "import with no key"],
  ["bgg-form", "import form"],
  ["bgg-waiting", "import waiting"],
  ["bgg-progress", "import progress"],
  ["bgg-preview", "import preview"],
  ["bgg-done", "import done"],
] as const;

/** What is new in 1.4. A title here has no cover; one with a cover is among the covers. */
const PICKS = [
  ["pick-no-cover", "picker of vinyl"],
  ["pick-vinyl-filters", "picker of vinyl with a filter"],
  ["pick-games", "picker of board games"],
  ["pick-games-skipped", "picker with filters and skipped games"],
  ["pick-nothing", "picker with nothing matching"],
  ["pick-new-round", "picker starting again"],
  ["games-filters", "board game filters"],
  ["settings-unreachable", "settings with saved covers"],
] as const;

test("takes screenshots of what is new in 1.0", async ({ browser, contextOptions, request }, info) => {
  test.setTimeout(900_000);
  const data = await furnish(request, info, "shots");
  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ] as const) {
    for (const scheme of ["light", "dark"] as const) {
      const shot = async (name: string, signedOut: boolean, open: (page: Page) => Promise<void>) => {
        const context = await browser.newContext({
          ...contextOptions,
          ...info.project.use,
          baseURL: url("main"),
          viewport: { width, height },
          colorScheme: scheme,
          storageState: signedOut ? undefined : state("main", "first"),
        });
        context.setDefaultTimeout(30_000);
        const page = await context.newPage();
        await open(page);
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
        await context.close();
      };
      for (const [file, screen] of [...GAMES, ...PICKS]) {
        const found = SCREENS.find((item) => item.name === screen)!;
        await shot(file, false, async (page) => {
          await page.setViewportSize({ width, height: 1400 });
          await found.open(page, data);
          if (file === "games-filters") {
            const sheet = page.getByRole("button", { name: /^Filters/ });
            if (await sheet.isVisible()) await sheet.click();
            // Twice in the page: the sheet's, and the one beside the list that a phone hides.
            await expect(page.getByLabel("Time available").filter({ visible: true })).toBeVisible();
          }
        });
      }
      for (const [file, screen] of AGAIN) {
        const found = SCREENS.find((item) => item.name === screen)!;
        await shot(file, found.signedOut === true, async (page) => {
          await found.open(page, data);
          if (file === "photos") await page.getByLabel("Add photos").first().scrollIntoViewIfNeeded();
        });
      }
      await shot("offline-scan", false, async (page) => {
        await offline(page);
        await openAdd(page, "Vinyl");
        await page.getByRole("link", { name: "Scan a barcode instead" }).click();
        await page.getByLabel("Barcode").fill("4006381333931");
        await page.getByRole("button", { name: "Look up", exact: true }).click();
        await expect(page.getByRole("button", { name: "Save for later" })).toBeVisible();
      });
      await shot("offline-add", false, async (page) => {
        await offline(page);
        await openAdd(page, "Vinyl");
        await page.getByLabel("Title (required)").fill("Invented Sessions Two");
        await page.getByLabel("Artists").fill("Artist One");
        await expect(page.getByRole("button", { name: "Search", exact: true })).toBeDisabled();
        await page.getByRole("button", { name: "Search", exact: true }).scrollIntoViewIfNeeded();
      });
      await shot("settings", false, async (page) => {
        await page.setViewportSize({ width, height: 2600 });
        await page.goto("/settings");
        const backups = page.getByRole("region", { name: "Backups" });
        await backups.getByRole("button", { name: "Back up now" }).click();
        await expect(backups.getByText(/· .* titles, .* pictures/)).toBeVisible({
          timeout: 60_000,
        });
        await expect(page.getByRole("button", { name: /^Everything/ })).toBeVisible();
      });
    }
  }
});

test("takes screenshots of the covers", async ({ browser, contextOptions }, info) => {
  test.setTimeout(900_000);
  const context = await requests.newContext({
    baseURL: url("covers"),
    storageState: state("covers", "first"),
  });
  const server = await api(context);
  const made = await collection(server, "Invented", 900);
  for (const one of [made.vinyl, made.cd, made.book, made.game, made.card, made.album]) {
    await stored(server, one);
  }
  const screens = [
    ["covers-list", "/?q=Invented", 1000],
    ["pick-vinyl", "/t/vinyl/p/pick?q=Invented", 1200],
    ["covers-book", `/title/${made.book.id}`, 1200],
    ["covers-game", `/title/${made.game.id}`, 1200],
    ["covers-album", `/title/${made.album.id}`, 1200],
    ["covers-settings", "/settings", 2600],
  ] as const;
  for (const width of [390, 1280]) {
    for (const scheme of ["light", "dark"] as const) {
      for (const [name, path, height] of screens) {
        const browsing = await browser.newContext({
          ...contextOptions,
          ...info.project.use,
          baseURL: url("covers"),
          viewport: { width, height },
          colorScheme: scheme,
          storageState: state("covers", "first"),
        });
        browsing.setDefaultTimeout(30_000);
        await standIns(browsing);
        const page = await browsing.newPage();
        await page.goto(path);
        if (name === "covers-settings") {
          await expect(page.getByText("Saved covers: on")).toHaveCount(2);
        } else {
          // Every picture there is to see has arrived.
          await expect(page.locator("img.cover").first()).toBeVisible();
          await expect
            .poll(() =>
              page
                .locator("img.cover")
                .evaluateAll((all) => all.every((one) => (one as HTMLImageElement).naturalWidth)),
            )
            .toBe(true);
        }
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
        await browsing.close();
      }
    }
  }
  await context.dispose();
});

/** What is new in 1.5, on a server with one person and on one with two. */
async function newThings(
  server: "alone" | "vendors",
  people: "one" | "two",
  page: Page,
): Promise<void> {
  /** The page as it stands, at both widths, light and dark. */
  const four = async (name: string, ready: () => Promise<void> = async () => {}) => {
    for (const width of [390, 1280]) {
      for (const scheme of ["light", "dark"] as const) {
        await page.setViewportSize({ width, height: 1400 });
        await page.emulateMedia({ colorScheme: scheme });
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await ready();
        await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
        await page.evaluate(() => document.fonts.ready);
        // A sheet fades in: the picture is of it once it has arrived.
        await page.screenshot({
          path: `shots/${name}-${people}-${width}-${scheme}.png`,
          animations: "disabled",
        });
      }
    }
  };
  const seen = async (locator: ReturnType<Page["locator"]>) => {
    await expect(locator.first()).toBeVisible();
  };
  const data = await played(server, people);
  const plays = page.locator("section.plays li.play");

  await page.goto(`/title/${data.record}`);
  await seen(plays);
  await four("title-plays");
  await page.getByRole("button", { name: "Another day or people" }).click();
  await four("play-sheet");
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.locator(".stars").scrollIntoViewIfNeeded();
  await four("title-stars");
  await page.goto(`/title/${data.game}`);
  await page.getByRole("button", { name: /^My status: / }).click();
  await four("status-dialog");

  await page.goto(`/t/video_game?q=${data.tag}&sort=rating&order=desc`);
  await seen(page.getByRole("link", { name: "Go through them" }));
  await four("list-statuses");
  await page.goto(`/t/vinyl?q=${data.tag}`);
  await seen(page.getByRole("list", { name: "Titles" }).getByRole("listitem"));
  await four("list-ratings");
  await page.goto("/t/video_game?mine=finished&rated=2&sort=last_played&order=desc");
  // A phone keeps the filters in a sheet: it is opened where it is, and closed elsewhere.
  await four("filters-mine", async () => {
    const sheet = page.getByRole("dialog", { name: "Filters" });
    const opener = page.getByRole("button", { name: /^Filters/ });
    // The opener may not be drawn yet, so look again until the filter shows.
    await expect(async () => {
      if (!(await sheet.isVisible()) && (await opener.isVisible())) await opener.click();
      await expect(page.getByLabel("My status").filter({ visible: true }).first()).toBeVisible({
        timeout: 1000,
      });
    }).toPass({ timeout: 30_000 });
  });
  await page.goto(`/t/vinyl/p/pick?q=${data.tag}`);
  await seen(page.locator(".title-head h2"));
  await four("picker-favour");

  await page.goto(`/t/video_game/p/statuses?q=${data.tag}`);
  await seen(page.locator(".title-head h2"));
  await four("quick-screen");
  await page.getByRole("button", { name: "Skip" }).click();
  await seen(page.getByRole("heading", { name: "In your Backlog, but played since" }));
  await seen(page.locator(".title-head h2"));
  await four("quick-screen-again");
  await page.getByRole("button", { name: /^Active/ }).click();
  await seen(page.getByRole("heading", { name: "Nothing left to go through" }));
  await four("quick-screen-done");

  await page.goto("/");
  await upToDate(page);
  await page.goto(`/title/${data.record}`);
  await seen(plays);
  await page.context().setOffline(true);
  await page.getByRole("button", { name: "Played", exact: true }).click();
  await seen(page.getByText("Waiting to upload"));
  await four("play-waiting");
  await page.context().setOffline(false);

  await steamShots(server, people, page, four, seen);
}

/** Steam, in the order an import uses up its preview. */
async function steamShots(
  server: "alone" | "vendors",
  people: "one" | "two",
  page: Page,
  four: (name: string, ready?: () => Promise<void>) => Promise<void>,
  seen: (locator: ReturnType<Page["locator"]>) => Promise<void>,
): Promise<void> {
  const n = account();
  const field = page.getByLabel("Steam id, profile address or custom name");
  const ask = async (name: string) => {
    await field.fill(name);
    await page.getByRole("button", { name: "I agree, ask Steam" }).click();
  };
  const inSight = (locator: ReturnType<Page["locator"]>) => () =>
    locator.first().scrollIntoViewIfNeeded();

  await page.goto("/settings");
  const check = page.getByRole("button", { name: "Check Steam" });
  await seen(check);
  await four("settings-steam", inSight(check));
  await page.goto("/t/video_game/import");
  await seen(field);
  await four("steam-form");
  await ask("hidden");
  await expect(page.getByText(/Privacy Settings/).first()).toBeVisible({ timeout: 90_000 });
  await four("steam-hidden");
  await ask(`untimed-${n}`);
  await expect(page.getByText(/may be hiding it/)).toBeVisible({ timeout: 90_000 });
  await four("steam-untimed");
  await page.getByRole("button", { name: "Start again" }).click();
  await ask(`pretend-${n}`);
  await expect(page.getByRole("heading", { name: /^New \(/ })).toBeVisible({ timeout: 90_000 });
  await four("steam-preview");
  const choice = page.getByRole("combobox", { name: new RegExp(`${app(n, 23)}(?![0-9])`) });
  await choice.selectOption({ index: 1 });
  await four("steam-choose", inSight(choice));
  await page.getByRole("button", { name: /^Import [0-9]+ games/ }).click();
  await expect(page.getByText(/beside a copy you had/)).toBeVisible({ timeout: 120_000 });
  await four("steam-done");

  if (people === "two") {
    const other = await requests.newContext({
      baseURL: url(server),
      storageState: state(server, "second"),
    });
    await imported(await api(other), `pretend-${n}`);
    await other.dispose();
  }
  const mine = await requests.newContext({
    baseURL: url(server),
    storageState: state(server, "first"),
  });
  const found = await (await api(mine)).get(`/titles?category=video_game&q=${app(n, 1)}`);
  await mine.dispose();
  await page.goto(`/title/${found.items[0].id}`);
  const hours = page.getByText(/from Steam/);
  await seen(hours);
  await four("title-hours", inSight(hours));
  await page.getByRole("button", { name: "Edit First’s copy" }).click();
  const from = page.getByRole("combobox", { name: "Digital from" });
  await seen(from);
  await four("copy-digital");
  await page.getByRole("button", { name: "Cancel" }).click();
}

for (const [server, people] of [
  ["alone", "one"],
  ["vendors", "two"],
] as const) {
  test(`takes screenshots of what is new in 1.5, ${people}`, async (
    { browser, contextOptions },
    info,
  ) => {
    test.setTimeout(900_000);
    const context = await browser.newContext({
      ...contextOptions,
      ...info.project.use,
      baseURL: url(server),
      storageState: state(server, "first"),
    });
    context.setDefaultTimeout(30_000);
    await newThings(server, people, await context.newPage());
    await context.close();
  });
}

test("takes screenshots of what is new in 1.6", async ({ browser, contextOptions }, info) => {
  test.setTimeout(600_000);
  const mine = await requests.newContext({ baseURL: url("main"), storageState: state("main", "first") });
  const home = await api(mine);
  const game = await home.post("/titles", {
    category: "board_game",
    name: "Invented Harbour",
    details: { min_players: 2, max_players: 4 },
    copies: [{ owner: "shared" }],
  });
  const app = await home.post("/keys", { name: "Tiebreaker", permissions: ["record"] });
  const other = await requests.newContext({
    baseURL: url("main"),
    extraHTTPHeaders: { Authorization: `Bearer ${app.key}` },
  });
  const sent = await other.post("/api/v1/app/plays", {
    data: { id: crypto.randomUUID(), title_id: game.id, user_ids: [home.user.id] },
  });
  expect(sent.status()).toBe(201);
  await other.dispose();
  await home.remove(`/keys/${app.id}`);
  // No working key is in a picture.
  const invented = `bowershelf_${"invented".repeat(5)}xyz`;

  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ] as const) {
    for (const scheme of ["light", "dark"] as const) {
      const context = await browser.newContext({
        ...contextOptions,
        ...info.project.use,
        baseURL: url("main"),
        viewport: { width, height },
        colorScheme: scheme,
        storageState: state("main", "first"),
      });
      context.setDefaultTimeout(30_000);
      const page = await context.newPage();
      await withKeys(page);
      await page.route("**/api/v1/keys", (route) =>
        route.request().method() === "POST"
          ? route.fulfill({ status: 201, json: { name: "Tiebreaker", key: invented } })
          : route.fallback(),
      );
      const shot = async (name: string) => {
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        // A sheet slides in: a picture taken on the way shows the page through it.
        await page.screenshot({
          path: `shots/${name}-${width}-${scheme}.png`,
          animations: "disabled",
        });
      };
      const section = page.getByRole("region", { name: "App keys" });
      const press = (name: string) => page.getByRole("button", { name, exact: true }).click();
      await page.goto("/settings");
      await expect(section.getByRole("listitem")).toHaveCount(3);
      await section.evaluate((element) => element.scrollIntoView());
      await shot("keys-list");
      await press("New key");
      await page.getByLabel("Name", { exact: true }).fill("Tiebreaker");
      await shot("key-new");
      await press("Make key");
      await expect(page.getByLabel("Key", { exact: true })).toHaveValue(invented);
      await shot("key-shown");
      await press("Done");
      await press("Revoke Tiebreaker");
      await shot("key-revoke");
      await press("Cancel");
      await page.goto(`/title/${game.id}`);
      const from = page.getByText("From the app Tiebreaker").first();
      await from.scrollIntoViewIfNeeded();
      await shot("play-from-app");
      await context.close();
    }
  }
  await mine.dispose();
});
