// Every main page and dialog, for the accessibility and keyboard runs.
import { expect, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";

import { ean13 } from "./bars";
import { api, menu, named, openAdd, record, url } from "./helpers";
import { copied, upToDate } from "./offline";
import { played } from "./played";
import { png } from "./picture";
import { comparison, searched } from "./pressings";

export interface Data {
  title: string;
  name: string;
  shelf: string;
  wanted: string;
  code: string;
}

/** A title with a copy on a shelf and a photo of it, and one wanted title. */
export async function furnish(
  request: APIRequestContext,
  info: TestInfo,
  mark: string,
): Promise<Data> {
  const server = await api(request);
  const name = named(`Access ${mark}`, info);
  const wanted = named(`Desired ${mark}`, info);
  const code = `20${String(Date.now()).slice(-10)}`;
  const digits = [...code].reduce((sum, digit, at) => sum + Number(digit) * (at % 2 ? 3 : 1), 0);
  const barcode = `${code}${(10 - (digits % 10)) % 10}`;
  const shelf = await server.post("/locations", { name: named(`Shelf ${mark}`, info) });
  const body = record(name, [{ owner: "shared", location_id: shelf.id }], {
    barcodes: [barcode],
  });
  const title = await server.post("/titles", {
    ...body,
    details: { ...body.details, discogs_id: 4200 },
  });
  await server.upload(title.copies[0].id, png());
  await server.post("/titles", record(wanted, [], { wishlist: { priority: 1 } }));
  return { title: title.id, name, shelf: shelf.id, wanted, code: barcode };
}

const heading = (page: Page, name: string | RegExp) =>
  page.getByRole("heading", { name, exact: typeof name === "string" }).first();

/** To the list of what waits, by way of Home: with no connection a page cannot be fetched. */
async function toWaiting(page: Page): Promise<void> {
  await link(page, "Home").click();
  await page.getByRole("link", { name: /waiting to upload/ }).click();
  await expect(heading(page, "Waiting to upload")).toBeVisible();
}

export const link = menu;

async function at(page: Page, path: string, ready: ReturnType<Page["locator"]>): Promise<void> {
  await page.goto(path);
  await expect(ready).toBeVisible({ timeout: 30_000 });
}

/** The app open and its copy whole, then the connection gone. */
export async function offline(page: Page): Promise<void> {
  await page.goto("/");
  await upToDate(page);
  await page.context().setOffline(true);
  await expect(page.getByText(/^Offline\./)).toBeVisible();
}

/** Add a record with no connection, so that it waits. */
export async function addWaiting(page: Page, name: string): Promise<void> {
  await offline(page);
  await openAdd(page, "Vinyl");
  await page.getByLabel("Title (required)").fill(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(heading(page, name)).toBeVisible();
}

/** The server refuses whatever the phone sends, so that it stays there. */
async function refuseAdditions(page: Page): Promise<void> {
  await page.route("**/api/v1/sync/additions", (route) => {
    const { entries } = route.request().postDataJSON() as { entries: { id: string }[] };
    const results = entries.map(({ id }) => ({
      id,
      status: "refused",
      message: "The server would not take it",
      errors: [],
    }));
    return route.fulfill({ json: { results } });
  });
}

const card = (line: number, name: string) => ({ line, name, detail: "ABC 1" });
const PREVIEW = {
  digest: "invented-digest",
  currency: "AUD",
  counts: {
    ...{ rows: 2, cards: 2, titles: 1, new: 1, same: 0 },
    ...{ changed: 0, removed: 0, missing: 0, unmatched: 1 },
  },
  new: [{ ...card(1, "Card One"), quantity: 1, price_cents: null, have: 0, similar: false }],
  changed: [],
  removed: [],
  missing: [],
  unmatched: [{ ...card(2, "Card Three"), reason: "There is no such card" }],
  unmatched_csv: "Name,Reason\r\nCard Three,There is no such card\r\n",
  earlier: [],
};

const BROKEN = {
  running: false,
  last: null,
  kept: 0,
  damaged: [],
  problem: { at: "2026-01-02T03:30:00Z", message: "There is not enough room for a backup" },
  attention: "failed",
  next_at: "2026-01-03T03:30:00Z",
  time_zone: "UTC",
};

const aKey = (name: string, over: object) => ({
  id: crypto.randomUUID(),
  name,
  permissions: ["read", "record"],
  created_at: "2026-01-01T12:00:00Z",
  last_used_at: null,
  ...over,
});

export const LONG_NAME = "A score keeper with a name as long as a name may ever be, no less";

/** App keys as the server would list them: one used, one never used, and a very long name. */
export async function withKeys(page: Page): Promise<void> {
  const user_id = (await api(page.request)).user.id;
  const items = [
    aKey("Tiebreaker", { user_id, last_used_at: "2026-01-03T12:00:00Z" }),
    aKey("Shelf label printer", { user_id, permissions: ["read"] }),
    aKey(LONG_NAME, { user_id, permissions: ["record"] }),
  ];
  await page.route("**/api/v1/keys", (route) =>
    route.request().method() === "GET" ? route.fulfill({ json: { items } }) : route.continue(),
  );
}

const bggService = (configured: boolean) => [
  {
    key: "bgg",
    label: "BoardGameGeek",
    needs: ["BOWERSHELF_BGG_TOKEN"],
    configured,
    state: configured ? "ok" : "no_key",
    notice: "",
  },
];

const job = (over: object) => ({
  id: "00000000-0000-4000-8000-000000000001",
  category: "board_game",
  importer: "bgg",
  owner: "shared",
  location_id: null,
  state: "ready",
  done: 0,
  total: 0,
  pause: 0,
  code: "",
  message: "",
  result: null,
  ...over,
});

const game = (line: number, over: object = {}) => ({
  line,
  name: `Invented Game ${line}`,
  detail: "1995",
  quantity: 1,
  price_cents: null,
  have: 0,
  similar: false,
  namesake: false,
  ...over,
});
const COLLECTION = {
  ...PREVIEW,
  new: [game(1), game(2, { have: 1 })],
  unmatched: [{ line: 3, name: "Invented Game 3", detail: "", reason: "No details" }],
  notes: ["BoardGameGeek said 9 entries and sent 3. What is missing is not listed as gone"],
  again: 1,
};

/** The import page, with what the server would say given to the browser. */
export async function bggImport(page: Page, current: object | null, configured = true) {
  await page.route("https://cf.geekdo-images.com/**", (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
  await page.route("**/api/v1/lookups", (route) =>
    route.fulfill({ json: bggService(configured) }),
  );
  await page.route("**/api/v1/imports/jobs/current", (route) =>
    route.fulfill({ json: current && job(current) }),
  );
  await page.route("**/api/v1/imports/jobs/*/preview", (route) =>
    route.fulfill({ json: COLLECTION }),
  );
  await at(page, "/t/board_game/import", heading(page, "Import"));
}

const imports = (name: string, current: object | null, words: string, configured = true) => ({
  name,
  open: async (page: Page) => {
    await bggImport(page, current, configured);
    await expect(page.getByText(words).first()).toBeVisible();
  },
});

const row = (line: number, over: object = {}) => ({
  line,
  name: `Invented Game ${line}`,
  match: "",
  minutes: 90,
  last_played: "2025-12-03",
  reason: "",
  options: [],
  ...over,
});
const LIBRARY = {
  digest: "invented-digest",
  counts: {
    ...{ rows: 4, same: 1, missing: 1, new: 1, joined: 0, choose: 1 },
    ...{ unmatched: 1, apart: 0, left_out: 0, removed: 0 },
  },
  new: [row(1)],
  joined: [],
  choose: [row(2, { options: [{ id: "own", label: "Under Steam’s name: Invented Game 2" }] })],
  unmatched: [row(3, { reason: "IGDB has no details for this game" })],
  apart: [],
  left_out: [],
  removed: [],
  missing: [{ name: "Invented Old Game" }],
  untimed: true,
  notes: [],
  again: 1,
};

/** Steam's import page. The server has a key; what it would say is given to the browser. */
async function steamImport(page: Page, current: object | null, words: string | RegExp) {
  await page.route("**/api/v1/imports/jobs/current", (route) =>
    route.fulfill({
      json: current && job({ category: "video_game", importer: "steam", ...current }),
    }),
  );
  await page.route("**/api/v1/imports/jobs/*/preview", (route) =>
    route.fulfill({ json: LIBRARY }),
  );
  await at(page, "/t/video_game/import", page.getByText(words).first());
}

/** A scan's answer given to the browser, with both game categories to search by name. */
async function gameScan(page: Page, title: string, shown: string): Promise<void> {
  const code = ean13();
  await page.route("https://cf.geekdo-images.com/**", (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: {
        code,
        remembered: [],
        found: [],
        shop: { asked: true, label: "UPCitemdb", title, categories: [], problem: null },
        by_title: [
          { category: "video_game", lookup: "igdb", label: "IGDB" },
          { category: "board_game", lookup: "bgg", label: "BoardGameGeek" },
        ],
      },
    }),
  );
  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({
      json: {
        candidates: [
          {
            ref: "13",
            name: "Invented Towers",
            detail: "1995",
            link: "https://example.test/13",
            image: null,
          },
        ],
        more: false,
      },
    }),
  );
  await at(page, "/scan", page.getByLabel("Barcode"));
  await page.getByLabel("Barcode").fill(code);
  await page.getByLabel("Barcode").press("Enter");
  await expect(page.getByText(shown).first()).toBeVisible();
}

export const ELSEWHERE = "Invented Compact Disc";

/** A scan from Vinyl that finds only a CD, with the server's answers given to the browser. */
export async function elsewhere(page: Page, code = ean13()): Promise<void> {
  const candidate = {
    ref: "7",
    name: ELSEWHERE,
    detail: "1995",
    link: "https://example.test/7",
    image: null,
    categories: ["cd"],
  };
  await page.route("**/api/v1/scan", (route) =>
    route.fulfill({
      json: {
        code,
        remembered: [],
        found: [
          {
            lookup: "discogs",
            label: "Discogs",
            categories: ["vinyl", "cd"],
            candidates: [candidate],
            more: false,
            problem: null,
          },
        ],
        shop: null,
        by_title: [],
      },
    }),
  );
  await page.route("**/api/v1/lookups/details", (route) => {
    const nothing = { year: null, date: "", country: "", format: "", companies: [], codes: [] };
    return route.fulfill({ json: { ref: "7", notes: "", ...nothing } });
  });
  await page.route("**/api/v1/lookups/fetch", (route) =>
    route.fulfill({
      json: {
        ref: "7",
        link: candidate.link,
        draft: { name: ELSEWHERE, year: null, barcodes: [], details: {} },
        image: null,
      },
    }),
  );
  // The phone's copy is asked first, so it has to be there.
  await copied(page, "/t/vinyl/scan");
  await page.getByLabel("Barcode").fill(code);
  await page.getByLabel("Barcode").press("Enter");
  await expect(page.getByRole("button", { name: `Use this: ${ELSEWHERE}` })).toBeVisible();
}

const COVER = "00000000-0000-4000-8000-000000000002";

/** The title as the server gives it, with a stored cover that only the browser is told of. */
async function withCover(page: Page, id: string, source: string, album: boolean) {
  await page.route(`**/api/v1/titles/${id}`, async (route) => {
    const title = await (await route.fetch()).json();
    title.cover = { type: "cover", id: COVER, source, album };
    await route.fulfill({ json: title });
  });
  await page.route(`**/api/v1/covers/${COVER}?*`, (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
}

const SAVED_SERVICES = [
  ["openlibrary", "Open Library", true],
  ["bgg", "BoardGameGeek", false],
].map(([key, label, stores_covers]) => ({
  key,
  label,
  needs: [],
  configured: true,
  state: "unused",
  notice: "",
  stores_covers,
}));

export interface Screen {
  name: string;
  open: (page: Page, data: Data) => Promise<void>;
  signedOut?: boolean;
}

const simple = (name: string, path: string, title: string): Screen => ({
  name,
  open: (page) => at(page, path, heading(page, title)),
});

/** Games of one test's own: one that fits, and one that does not say how many play it. */
async function games(page: Page): Promise<string> {
  const server = await api(page.request);
  const tag = `Played ${Date.now()}`;
  for (const [name, details] of [
    ["Fits", { min_players: 2, max_players: 4, play_time: 30 }],
    ["Silent", { play_time: 30 }],
  ] as const) {
    const copies = [{ owner: "shared" }];
    const body = { category: "board_game", name: `${tag} ${name}`, details, copies };
    await server.post("/titles", body);
  }
  return encodeURIComponent(tag);
}

/** The screens of 1.5 that need titles of their own, said by one person or by both. */
const PLAYED: Screen[] = (["one", "two"] as const).flatMap((people): Screen[] => [
  {
    name: `a record with plays, ${people}`,
    open: async (page) => {
      const data = await played("main", people);
      await at(page, `/title/${data.record}`, page.locator("section.plays li.play").first());
    },
  },
  {
    name: `a game with a status, ${people}`,
    open: async (page) => {
      const data = await played("main", people);
      await at(page, `/title/${data.game}`, page.getByRole("button", { name: /^My status: / }));
    },
  },
  {
    name: `games with ratings and statuses, ${people}`,
    open: async (page) => {
      const { tag } = await played("main", people);
      await at(page, `/t/video_game?q=${tag}`, page.getByRole("link", { name: "Go through them" }));
    },
  },
]);

export const SCREENS: Screen[] = [
  ...PLAYED,
  { name: "steam form", open: (page) => steamImport(page, null, "I agree, ask Steam") },
  { name: "steam preview", open: (page) => steamImport(page, {}, /imported before/) },
  {
    name: "steam done",
    open: (page) => {
      const result = { titles_added: 2, joined: 1, backlog: 1, unmatched: 1, refreshed: 0 };
      return steamImport(page, { state: "done", result }, /beside a copy you had/);
    },
  },
  {
    name: "quick screen",
    open: async (page) => {
      const { tag } = await played("main", "one");
      await at(page, `/t/video_game/p/statuses?q=${tag}`, page.locator(".title-head h2"));
    },
  },
  {
    name: "quick screen with nothing left",
    open: (page) =>
      at(page, "/t/video_game/p/statuses?q=zzzzqqq", heading(page, "Nothing left to go through")),
  },
  {
    name: "picker of vinyl",
    open: (page) => at(page, "/t/vinyl/p/pick", page.locator(".title-head h2")),
  },
  {
    name: "picker of vinyl with a filter",
    open: (page) => at(page, "/t/vinyl/p/pick?f.genre=Jazz", page.locator(".title-head h2")),
  },
  {
    name: "picker of board games",
    open: async (page) => {
      const tag = await games(page);
      await at(page, `/t/board_game/p/pick?q=${tag}`, page.locator(".title-head h2"));
    },
  },
  {
    name: "picker with filters and skipped games",
    open: async (page) => {
      const tag = await games(page);
      const path = `/t/board_game/p/pick?q=${tag}&f.players=3&f.time=60`;
      await at(page, path, page.getByText(/^1 title skipped/));
      await expect(page.locator(".title-head h2")).toBeVisible();
    },
  },
  {
    name: "picker with nothing matching",
    open: (page) => at(page, "/t/vinyl/p/pick?q=zzzzqqq", heading(page, "Nothing matches")),
  },
  {
    name: "picker starting again",
    open: async (page) => {
      const tag = await games(page);
      await at(page, `/t/board_game/p/pick?q=${tag}%20Fits`, page.locator(".title-head h2"));
      await page.getByRole("button", { name: "Pick again" }).click();
      await expect(page.getByText(/Starting again\.$/).first()).toBeVisible();
    },
  },
  {
    name: "board game filters",
    open: async (page) => {
      await games(page);
      // A phone has the filters in a sheet, which the run of dialogs opens.
      await at(page, "/t/board_game?f.players=3", heading(page, "Collection"));
    },
  },
  {
    name: "sign-in",
    signedOut: true,
    open: async (page) => {
      await page.route("**/api/v1/setup", (route) => route.fulfill({ json: { needed: false } }));
      await at(page, url("main"), heading(page, "Sign in"));
    },
  },
  {
    name: "setup",
    signedOut: true,
    open: async (page) => {
      await page.route("**/api/v1/setup", (route) => route.fulfill({ json: { needed: true } }));
      await at(page, url("main"), page.getByLabel("Setup code"));
    },
  },
  {
    name: "no copy",
    signedOut: true,
    open: async (page) => {
      await page.route("**/api/**", (route) => route.abort());
      await at(page, url("main"), heading(page, "This phone has no copy yet"));
    },
  },
  simple("home", "/", "Home"),
  {
    name: "home with nothing",
    open: async (page) => {
      const none = { recent: [], counts: [], wanted: 0 };
      await page.route("**/api/v1/home", (route) => route.fulfill({ json: none }));
      await at(page, "/", page.getByText("Nothing on the shelves yet."));
    },
  },
  {
    name: "home with results",
    open: (page) => at(page, "/?q=Access", page.getByRole("link", { name: /^See all / }).first()),
  },
  {
    name: "home with a failed backup",
    open: async (page) => {
      await page.route("**/api/v1/backups", (route) => route.fulfill({ json: BROKEN }));
      await at(page, "/", page.getByRole("link", { name: "The last backup failed" }));
    },
  },
  simple("collection of vinyl", "/t/vinyl", "Collection"),
  simple("collection of MTG", "/t/magic", "Collection"),
  {
    name: "no result",
    open: (page) => at(page, "/t/vinyl?q=zzzzqqq", heading(page, "Nothing in Vinyl matches")),
  },
  {
    name: "title",
    open: (page, data) => at(page, `/title/${data.title}`, heading(page, data.name)),
  },
  ...["vinyl", "cd", "book", "video_game", "board_game", "magic"].map(
    (category): Screen => ({
      name: `add ${category}`,
      open: (page) =>
        at(page, `/t/${category}/add`, page.getByLabel(/\(required\)$/).first()),
    }),
  ),
  {
    name: "add after a search",
    open: async (page) => {
      await page.route("**/api/v1/lookups/search", (route) =>
        route.fulfill({ json: searched(3) }),
      );
      await page.route("**/api/v1/lookups/details", (route) => {
        const { ref } = route.request().postDataJSON() as { ref: string };
        return route.fulfill({ json: comparison(ref) });
      });
      await at(page, "/t/vinyl/add", page.getByLabel("Look for"));
      await page.getByLabel("Look for").fill("album");
      await page.getByLabel("Look for").press("Enter");
      await expect(page.getByText("Details for 3 of 3")).toBeVisible();
    },
  },
  {
    name: "scan with a result",
    open: async (page, data) => {
      await at(page, "/scan", page.getByLabel("Barcode"));
      await page.getByLabel("Barcode").fill(data.code);
      await page.getByRole("button", { name: "Look up", exact: true }).click();
      await expect(page.getByText(data.name).first()).toBeVisible();
    },
  },
  {
    name: "scan offline",
    open: async (page) => {
      await offline(page);
      await openAdd(page, "Vinyl");
      await page.getByRole("link", { name: "Scan a barcode instead" }).click();
      await page.getByLabel("Barcode").fill("4006381333931");
      await page.getByRole("button", { name: "Look up", exact: true }).click();
      await expect(page.getByRole("button", { name: "Save for later" })).toBeVisible();
    },
  },
  {
    name: "add offline",
    open: async (page) => {
      await offline(page);
      await openAdd(page, "Vinyl");
      await expect(page.getByRole("button", { name: "Search", exact: true })).toBeDisabled();
    },
  },
  simple("needs details", "/needs", "Needs details"),
  {
    name: "waiting",
    open: async (page, data) => {
      await addWaiting(page, `${data.name} waiting`);
      await toWaiting(page);
    },
  },
  simple("wishlists", "/wishlists", "Wishlists"),
  simple("wishlist of vinyl", "/t/vinyl/wishlist", "Wishlist"),
  simple("wishlist of MTG", "/t/magic/wishlist", "Wishlist"),
  simple("which type", "/add?barcode=4006381333931", "Which type is it?"),
  { name: "scan of another type", open: (page) => elsewhere(page) },
  simple("locations", "/locations", "Locations"),
  {
    name: "a location",
    open: (page, data) =>
      at(page, `/locations/${data.shelf}`, page.getByLabel(`Select ${data.name}`)),
  },
  simple("import", "/t/magic/import", "Import"),
  {
    name: "import with a preview",
    open: async (page) => {
      await page.route("**/api/v1/imports/preview", (route) => route.fulfill({ json: PREVIEW }));
      await at(page, "/t/magic/import", heading(page, "Import"));
      await page.getByLabel("Moxfield CSV file").setInputFiles({
        name: "haves.csv",
        mimeType: "text/csv",
        buffer: Buffer.from("Count,Name\n1,Card One\n"),
      });
      await page.getByRole("button", { name: "Preview" }).click();
      await expect(page.getByText("Card Three").first()).toBeVisible();
    },
  },
  {
    name: "scan that names a game",
    open: (page) => gameScan(page, "Invented Towers", "Searched for “Invented Towers”"),
  },
  {
    name: "scan nobody knows",
    open: (page) => gameScan(page, "", "Searching by name works."),
  },
  imports("import with no key", null, "This needs a BoardGameGeek token", false),
  imports("import form", null, "BoardGameGeek username"),
  imports("import waiting", { state: "asking" }, "Waiting for BoardGameGeek"),
  imports("import progress", { state: "details", done: 40, total: 200 }, "40 of 200"),
  imports("import preview", { state: "ready" }, "Invented Game 1"),
  imports(
    "import done",
    { state: "done", result: { batch_id: "b", titles_added: 2, added: 2, changed: 0 } },
    "Imported",
  ),
  imports(
    "import failed",
    { state: "failed", message: "BoardGameGeek is too busy. Try again later" },
    "too busy",
  ),
  simple("bin", "/bin", "Bin"),
  {
    name: "settings",
    open: async (page) => {
      await at(page, "/settings", page.getByRole("button", { name: "Back up now" }));
      await expect(page.getByRole("button", { name: /^Everything/ })).toBeVisible();
    },
  },
  {
    name: "settings with app keys",
    open: async (page) => {
      await withKeys(page);
      await at(page, "/settings", page.getByRole("button", { name: "Revoke Tiebreaker" }));
    },
  },
  {
    name: "title with an album cover",
    open: async (page, data) => {
      await withCover(page, data.title, "coverartarchive", true);
      await at(page, `/title/${data.title}`, page.getByText(/^Album cover:/));
    },
  },
  {
    name: "book with a saved cover",
    open: async (page, data) => {
      const server = await api(page.request);
      const made = await server.post("/titles", {
        category: "book",
        name: `${data.name} book`,
        details: { open_library_id: "OL1M" },
        copies: [{ owner: "shared" }],
      });
      await withCover(page, made.id, "openlibrary", false);
      await at(page, `/title/${made.id}`, page.getByText("Cover from Open Library."));
    },
  },
  {
    name: "settings with saved covers",
    open: async (page) => {
      await page.route("**/api/v1/lookups", (route) =>
        route.fulfill({ json: SAVED_SERVICES }),
      );
      await page.route("**/api/v1/covers", (route) =>
        route.fulfill({
          json: {
            waiting: 12,
            not_found: 3,
            failed: 2,
            unreachable: [{ key: "musicbrainz", label: "MusicBrainz" }],
          },
        }),
      );
      const counted = "Covers: 12 waiting, 3 not found, 2 could not be fetched.";
      await at(page, "/settings", page.getByText(counted));
    },
  },
  simple("more", "/more", "More"),
  simple("more of vinyl", "/t/vinyl/more", "More"),
  simple("more of MTG", "/t/magic/more", "More"),
  simple("about", "/about", "About"),
  simple("nothing here", "/no/such/page", "There is nothing here"),
  simple(
    "a title that is not here",
    "/title/00000000-0000-4000-8000-00000000dead",
    "This title is not here",
  ),
  simple("a type that is not here", "/t/nowhere", "There is no type like that here"),
];

export interface Dialogue {
  name: string;
  /** Show the page, and give back the control that opens the dialog. */
  opener: (page: Page, data: Data, request: APIRequestContext) => Promise<ReturnType<Page["locator"]>>;
  title: string | RegExp;
  phoneOnly?: boolean;
}

const onTitle = async (page: Page, data: Data) => {
  await at(page, `/title/${data.title}`, heading(page, data.name));
};
const button = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name, exact: typeof name === "string" }).first();

export const DIALOGS: Dialogue[] = [
  {
    name: "a play",
    title: "Another day or people",
    opener: async (page) => {
      const data = await played("main", "two");
      await at(page, `/title/${data.record}`, page.locator("section.plays li.play").first());
      return button(page, "Another day or people");
    },
  },
  {
    name: "my status",
    title: "My status",
    opener: async (page) => {
      const data = await played("main", "two");
      await at(page, `/title/${data.game}`, button(page, /^My status: /));
      return button(page, /^My status: /);
    },
  },
  {
    name: "edit title",
    title: "Edit title",
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, "Edit title");
    },
  },
  {
    name: "edit copy",
    title: "Edit copy",
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, /^Edit .* copy$/);
    },
  },
  {
    name: "add a copy",
    title: "Add a copy",
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, "Add a copy");
    },
  },
  {
    name: "wishlist entry",
    title: "Add to my wishlist",
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, "Add to my wishlist");
    },
  },
  {
    name: "got it",
    title: /^Got it: /,
    opener: async (page, data) => {
      await at(page, "/wishlists", heading(page, "Wishlists"));
      return button(page, `Got it: ${data.wanted}`);
    },
  },
  {
    name: "delete",
    title: /^Delete .*\?$/,
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, "Delete title");
    },
  },
  {
    name: "photo",
    title: "Photo",
    opener: async (page, data) => {
      await onTitle(page, data);
      return button(page, "View photo 1");
    },
  },
  {
    name: "filters",
    title: "Filters",
    phoneOnly: true,
    opener: async (page) => {
      await at(page, "/t/vinyl", heading(page, "Collection"));
      return button(page, /^Filters/);
    },
  },
  {
    name: "board game filters",
    title: "Filters",
    phoneOnly: true,
    opener: async (page) => {
      await games(page);
      await at(page, "/t/board_game?f.players=3", heading(page, "Collection"));
      return button(page, /^Filters/);
    },
  },
  {
    name: "move",
    title: /^Move /,
    opener: async (page, data) => {
      await at(page, `/locations/${data.shelf}`, page.getByLabel(`Select ${data.name}`));
      await page.getByLabel(`Select ${data.name}`).check();
      return button(page, "Move to…");
    },
  },
  {
    name: "differences",
    title: "What Discogs says",
    opener: async (page, data) => {
      const draft = { name: `${data.name} again`, barcodes: [], details: { country: "Nowhere" } };
      await page.route("**/api/v1/lookups/fetch", (route) => route.fulfill({ json: { draft } }));
      await onTitle(page, data);
      return button(page, "Refresh from Discogs");
    },
  },
  {
    name: "someone else changed this",
    title: "Someone else changed this first",
    opener: async (page, data, request) => {
      await onTitle(page, data);
      await button(page, "Edit title").click();
      const sheet = page.getByRole("dialog", { name: "Edit title" });
      await sheet.getByLabel("Label", { exact: true }).fill("Mine");
      const server = await api(request);
      const held = await server.get(`/titles/${data.title}`);
      await server.patch(`/titles/${data.title}`, held.version, {
        details: { ...held.details, label: `Theirs ${held.version}` },
      });
      return sheet.getByRole("button", { name: "Save", exact: true });
    },
  },
  {
    name: "discard",
    title: "Discard this addition?",
    opener: async (page, data) => {
      await refuseAdditions(page);
      await addWaiting(page, `${data.name} discard`);
      await page.context().setOffline(false);
      await page.getByRole("link", { name: /not accepted/ }).click({ timeout: 30_000 });
      return button(page, "Discard");
    },
  },
  {
    name: "remove this cover",
    title: "Remove this cover?",
    opener: async (page, data) => {
      await withCover(page, data.title, "coverartarchive", true);
      await onTitle(page, data);
      return button(page, "Remove this cover");
    },
  },
  {
    name: "new app key",
    title: "New app key",
    opener: async (page) => {
      await withKeys(page);
      await at(page, "/settings", page.getByRole("button", { name: "Revoke Tiebreaker" }));
      return button(page, "New key");
    },
  },
  {
    name: "revoke an app key",
    title: "Revoke Tiebreaker?",
    opener: async (page) => {
      await withKeys(page);
      await at(page, "/settings", page.getByRole("button", { name: "Revoke Tiebreaker" }));
      return button(page, "Revoke Tiebreaker");
    },
  },
  {
    name: "sign out",
    title: "Sign out?",
    opener: async (page, data) => {
      // A refused addition stays on the phone, so signing out asks first.
      await refuseAdditions(page);
      await addWaiting(page, `${data.name} stays`);
      await page.context().setOffline(false);
      await expect(page.getByRole("link", { name: /not accepted/ })).toBeVisible({
        timeout: 30_000,
      });
      await link(page, "More").click();
      await page.getByRole("link", { name: "Settings" }).click();
      const out = button(page, "Sign out");
      await expect(out).toBeEnabled({ timeout: 30_000 });
      return out;
    },
  },
];
