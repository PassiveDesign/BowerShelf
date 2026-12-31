// The four categories of 0.5.0, the six tiles and who is credited, at both widths.
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { api, named, openType, state, titles, url } from "./helpers";
import { copied, upToDate } from "./offline";
import { png } from "./picture";

test.use({ storageState: state("main", "first") });
test.setTimeout(120_000);

interface Kind {
  key: string;
  label: string;
  /** Fields of the add form and what is typed or chosen in them. */
  typed: readonly [string, string][];
  chosen: readonly [string, string][];
  details: Record<string, unknown>; // what the server should then hold
  copy: Record<string, unknown>;
  sort: string;
  filter: [string, string];
  /** Two titles: the first sorts first and is the only one the filter keeps. */
  pair: (tag: string) => [object, object];
}

const held = (details: object = {}) => [{ owner: "shared", details }];

const KINDS: readonly Kind[] = [
  {
    key: "cd",
    label: "CDs",
    typed: [["Artists", "Artist One"], ["Matrix / runout", "INV-1"]],
    chosen: [["Case condition", "VG"]],
    details: { artists: ["Artist One"] },
    copy: { case_condition: "VG", matrix_runout: "INV-1" },
    sort: "artist",
    filter: ["case_condition", "NM"],
    pair: () => [
      { details: { artists: ["Abe"] }, copies: held({ case_condition: "NM" }) },
      { details: { artists: ["Zed"] }, copies: held() },
    ],
  },
  {
    key: "book",
    label: "Books",
    typed: [["Authors", "Writer One"], ["Publisher", "Press One"]],
    chosen: [["Signed", "yes"]],
    details: { authors: ["Writer One"], publisher: "Press One" },
    copy: { signed: "yes" },
    sort: "author",
    filter: ["signed", "yes"],
    pair: () => [
      { details: { authors: ["Abe"] }, copies: held({ signed: "yes" }) },
      { details: { authors: ["Zed"] }, copies: held() },
    ],
  },
  {
    key: "video_game",
    label: "Video games",
    typed: [["Platform", "Console One"], ["Region", "PAL"]],
    chosen: [["Completeness", "boxed"]],
    details: { platform: "Console One", region: "PAL" },
    copy: { completeness: "boxed" },
    sort: "platform",
    filter: ["completeness", "sealed"],
    pair: () => [
      { details: { platform: "Atari" }, copies: held({ completeness: "sealed" }) },
      { details: { platform: "Zeebo" }, copies: held() },
    ],
  },
  {
    key: "board_game",
    label: "Board games",
    typed: [["Designers", "Designer One"], ["Most players", "4"]],
    chosen: [["Complete", "yes"]],
    details: { designers: ["Designer One"], max_players: 4 },
    copy: { complete: "yes" },
    sort: "players",
    filter: ["complete", "no"],
    pair: () => [
      { details: { max_players: 2 }, copies: held({ complete: "no" }) },
      { details: { max_players: 8 }, copies: held() },
    ],
  },
];

const link = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });

async function fill(page: Page, kind: Kind, name: string): Promise<void> {
  await page.getByLabel("Title (required)").fill(name);
  for (const [field, value] of kind.typed) {
    await page.getByLabel(field, { exact: true }).fill(value);
  }
  for (const [field, value] of kind.chosen) {
    await page.getByLabel(field, { exact: true }).selectOption(value);
  }
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

for (const kind of KINDS) {
  test(`adds ${kind.label} by hand`, async ({ page, request }, info) => {
    const server = await api(request);
    const name = named(`By Hand ${kind.key}`, info);
    await copied(page, `/t/${kind.key}/add`);
    await fill(page, kind, name);
    const found = await server.get(`/titles?q=${encodeURIComponent(name)}`);
    const title = await server.get(`/titles/${found.items[0].id}`);
    expect(title.category).toBe(kind.key);
    expect(title.details).toMatchObject(kind.details);
    expect(title.copies[0].details).toMatchObject(kind.copy);
  });

  test(`browses and adds ${kind.label} offline`, async ({ page, context, request }, info) => {
    const server = await api(request);
    const name = named(`Kept ${kind.key}`, info);
    const added = named(`Offline ${kind.key}`, info);
    await server.post("/titles", { category: kind.key, name, details: {}, copies: held() });
    await page.goto("/");
    await upToDate(page);
    await context.setOffline(true);
    await openType(page, kind.label);
    await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
    await expect(titles(page).getByRole("link", { name: new RegExp(name) })).toBeVisible();
    await link(page, "Add").click();
    await fill(page, kind, added);

    await context.setOffline(false);
    await link(page, "Home").click();
    await upToDate(page);
    expect((await server.get(`/titles?q=${encodeURIComponent(added)}`)).total).toBe(1);
  });

  test(`filters and sorts ${kind.label}`, async ({ page, request }, info) => {
    const server = await api(request);
    const tag = named(`Sorted ${kind.key}`, info);
    const [first, last] = kind.pair(tag);
    // Added in the other order, so that the sort has something to do.
    await server.post("/titles", { category: kind.key, name: `Last ${tag}`, ...last });
    await server.post("/titles", { category: kind.key, name: `First ${tag}`, ...first });
    const listed = titles(page).getByRole("link", { name: new RegExp(tag) });
    const asked = { q: tag, sort: kind.sort };
    await page.goto(`/t/${kind.key}?${new URLSearchParams(asked)}`);
    await expect(listed).toHaveText([new RegExp(`First ${tag}`), new RegExp(`Last ${tag}`)]);
    const [filter, value] = kind.filter;
    await page.goto(`/t/${kind.key}?${new URLSearchParams({ ...asked, [`f.${filter}`]: value })}`);
    await expect(listed).toHaveText([new RegExp(`First ${tag}`)]);
  });
}

test("six tiles in order", async ({ page }) => {
  await page.goto("/");
  const names = page.getByRole("navigation", { name: "Types" }).locator("b");
  await expect(names).toHaveText(["Vinyl", "CDs", "Books", "Video games", "Board games", "MTG"]);
});

const LOGO_HOST = "https://cf.geekdo-images.com/**";

/** A stand-in for BoardGameGeek's logo: no test asks them for anything. */
const standIn = (page: Page) =>
  page.route(LOGO_HOST, (route) => route.fulfill({ contentType: "image/png", body: png(64) }));

async function logo(page: Page): Promise<void> {
  const picture = page.getByRole("img", { name: "Powered by BGG" }).first();
  await expect
    .poll(() => picture.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  await expect(page.getByRole("link", { name: "Powered by BGG" }).first()).toHaveAttribute(
    "href",
    "https://boardgamegeek.com/",
  );
}

test("credits each service on About", async ({ page }) => {
  await standIn(page);
  await page.goto("/about");
  const services = [
    "Discogs",
    "Scryfall",
    "Open Library",
    "IGDB",
    "BoardGameGeek",
    "UPCitemdb",
    "Steam",
  ];
  for (const name of services) {
    await expect(page.getByRole("heading", { level: 3, name, exact: true })).toBeVisible();
  }
  for (const words of [
    "not affiliated with, sponsored or endorsed",
    "Not affiliated with, or endorsed by, Valve.",
    "Card data and images from Scryfall.",
    "Book data from Open Library.",
    "Game data from IGDB.com.",
    "Game data from BoardGameGeek.",
  ]) {
    await expect(page.getByText(words)).toBeVisible();
  }
});

/** The pages that show BoardGameGeek's data, each checked for its credit. */
async function credits(
  page: Page,
  request: APIRequestContext,
  info: TestInfo,
  check: (page: Page) => Promise<void>,
): Promise<void> {
  const server = await api(request);
  await standIn(page);
  await page.goto("/about");
  await check(page);

  await page.route("**/api/v1/lookups/search", (route) =>
    route.fulfill({
      json: {
        candidates: [
          {
            ref: "13",
            name: "Tableau One",
            detail: "1995",
            link: "https://boardgamegeek.com/boardgame/13",
            image: null,
          },
        ],
        more: false,
      },
    }),
  );
  await page.goto("/t/board_game/add");
  await page.getByLabel("Look for").fill("tableau");
  await page.getByLabel("Look for").press("Enter");
  await expect(page.getByText("Game data from BoardGameGeek.")).toBeVisible();
  await check(page);

  const title = await server.post("/titles", {
    category: "board_game",
    name: named("Credited", info),
    details: { bgg_id: 13 },
    copies: held(),
  });
  await page.goto(`/title/${title.id}`);
  await check(page);
}

async function words(page: Page): Promise<void> {
  const link = page.getByRole("link", { name: "Powered by BGG" }).first();
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("href", "https://boardgamegeek.com/");
  await expect(page.getByRole("img", { name: "Powered by BGG" })).toHaveCount(0);
}

// On a server that stores BoardGameGeek's covers, so that its pictures may be shown.
test.describe("with bgg switched on", () => {
  test.use({ baseURL: url("covers"), storageState: state("covers", "first") });

  test("shows the BGG logo where its data is used", async ({ page, request }, info) => {
    await credits(page, request, info, logo);
  });
});

test("names BoardGameGeek in linked words where its pictures are off", async ({
  page,
  request,
}, info) => {
  const asked: string[] = [];
  page.on("request", (one) => asked.push(one.url()));
  await credits(page, request, info, words);
  expect(asked.filter((address) => address.includes("geekdo"))).toEqual([]);
});
