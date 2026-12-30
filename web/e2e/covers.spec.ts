// Acceptance 3: covers in the list and on each category's page, offline too, the album note and
// removing a cover. Against the server that stores covers, whose vendors are pretend ones.
import { expect, test, type Locator, type Page, type TestInfo } from "@playwright/test";

import { collection, stored, title, type Made } from "./collection-of-covers";
import { api, dialog, named, state, url } from "./helpers";
import { phone, settled } from "./offline";
import { standIns } from "./vendor-pictures";

test.use({ baseURL: url("covers"), storageState: state("covers", "first") });
test.setTimeout(300_000);

const PROJECTS = ["phone", "desktop", "firefox", "firefox-wide"];
const own = (info: TestInfo) => (PROJECTS.indexOf(info.project.name) + 1) * 100;
const ALBUM = "Album cover: your pressing may look different";

test.beforeEach(async ({ context }) => standIns(context));

const row = (page: Page, made: Made) =>
  page.locator("a.row-link").filter({ has: page.locator(".row-text b", { hasText: made.name }) });
const large = (page: Page) => page.locator("img.cover.large");

/** A picture that arrived. It loads only once it is in view. */
async function drawn(picture: Locator): Promise<void> {
  await picture.scrollIntoViewIfNeeded();
  await expect
    .poll(() => picture.evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
}

async function open(page: Page, made: Made): Promise<void> {
  await page.goto(`/title/${made.id}`);
  await expect(page.getByRole("heading", { level: 1, name: made.name })).toBeVisible();
}

test("each category has its cover in the list and on its page", async ({ page, request }, info) => {
  const server = await api(request);
  const mark = named("Each", info);
  const made = await collection(server, mark, own(info));
  const pictured = [made.vinyl, made.cd, made.book, made.game, made.card];
  for (const one of pictured) await stored(server, one);

  await page.goto(`/?q=${encodeURIComponent(mark)}`);
  for (const one of pictured) await drawn(row(page, one).locator("img.cover"));
  await expect(row(page, made.video).locator(".cover.tile")).toBeVisible();

  for (const one of pictured) {
    await open(page, one);
    await drawn(large(page));
  }
  await open(page, made.book);
  await drawn(large(page));
  await expect(large(page)).toHaveClass(/\bwhole\b/);
  const shape = await large(page).evaluate(
    (image: HTMLImageElement) => image.naturalWidth / image.naturalHeight,
  );
  expect(shape).toBeCloseTo(2 / 3, 2);
  await expect(page.getByRole("link", { name: "Cover from Open Library." })).toHaveAttribute(
    "href",
    /openlibrary\.org\/books\//,
  );
  await open(page, made.game);
  await expect(page.getByRole("link", { name: "Cover from BoardGameGeek." })).toHaveAttribute(
    "href",
    /boardgamegeek\.com\/boardgame\//,
  );
  await open(page, made.video);
  await expect(page.locator(".cover.large.tile")).toContainText(made.video.name);
  await expect(large(page)).toHaveCount(0);
});

test("an album cover says so", async ({ page, request }, info) => {
  const server = await api(request);
  const base = own(info);
  for (const digit of [1, 2, 3, 4]) {
    const name = named(`Route ${digit}`, info);
    const made = await title(server, "vinyl", name, { discogs_id: base + 20 + digit });
    if (digit < 4) await stored(server, made);
    await open(page, made);
    if (digit < 4) await drawn(large(page));
    else await expect(page.locator(".title-head .cover")).toBeVisible();
    await expect(page.getByText(ALBUM)).toHaveCount(digit === 2 || digit === 3 ? 1 : 0);
  }
});

test("covers are there with no connection, on the list and on every page", async ({
  request,
}, info) => {
  const server = await api(request);
  const mark = named("Offline", info);
  const made = await collection(server, mark, own(info));
  const pictured = [made.vinyl, made.cd, made.book, made.game, made.card, made.album];
  const ids: string[] = [];
  for (const one of pictured) ids.push(await stored(server, one));

  const device = await phone(info, "covers");
  const page = await device.start();
  await standIns(device.context());
  await settled(page);
  // No page of these titles has been opened, so only the offline copy can hold their pictures.
  await expect
    .poll(
      () =>
        page.evaluate(async (wanted) => {
          const held = new Set<string>();
          for (const name of await caches.keys()) {
            for (const request of await (await caches.open(name)).keys()) {
              const address = new URL(request.url);
              if (address.searchParams.get("size") === "small") held.add(address.pathname);
            }
          }
          return wanted.filter((id) => !held.has(`/api/v1/covers/${id}`)).length;
        }, ids),
      { timeout: 60_000 },
    )
    .toBe(0);

  await device.line.cut();
  await page.reload();
  await expect(page.getByText(/^Offline\. Showing the copy/)).toBeVisible();
  await page.goto(`/?q=${encodeURIComponent(mark)}`);
  for (const one of pictured) await drawn(row(page, one).locator("img.cover"));
  await expect(row(page, made.video).locator(".cover.tile")).toBeVisible();

  for (const one of pictured) {
    await open(page, one);
    await drawn(large(page));
    if (one === made.book) await expect(page.getByText("Cover from Open Library.")).toBeVisible();
    if (one === made.game) {
      await expect(page.getByText("Cover from BoardGameGeek.")).toBeVisible();
    }
    await expect(page.getByText(ALBUM)).toHaveCount(one === made.album ? 1 : 0);
  }
  await open(page, made.video);
  await expect(page.locator(".cover.large.tile")).toContainText(made.video.name);
  await expect(large(page)).toHaveCount(0);
  await device.done();
});

test("a cover can be removed, and asked for again", async ({ page, request }, info) => {
  const server = await api(request);
  const made = await title(server, "book", named("Removed", info), {
    open_library_id: `OL${own(info) + 31}M`,
  });
  await stored(server, made);
  await open(page, made);
  await drawn(large(page));
  await page.getByRole("button", { name: "Remove this cover", exact: true }).click();
  const asked = dialog(page, "Remove this cover?");
  await asked.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(asked).toHaveCount(0);
  await expect(page.locator(".cover.large.tile")).toBeVisible();
  await page.reload();
  await expect(page.locator(".cover.large.tile")).toBeVisible();
  await expect(large(page)).toHaveCount(0);

  await page.getByRole("button", { name: "Look for a cover", exact: true }).click();
  await stored(server, made);
  await page.reload();
  await drawn(large(page));
});

test("Settings says what is stored and what is waiting", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByText("Saved covers: on")).toHaveCount(2);
  await expect(
    page.getByText(
      /^(Covers: \d+ waiting, \d+ not found, \d+ could not be fetched\.|No covers are waiting\.)$/,
    ),
  ).toBeVisible();
});
