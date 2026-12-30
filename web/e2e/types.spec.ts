// A type first, then its collection, add and wishlist, at both widths and in both browsers.
import { createServer, request as forward } from "node:http";
import type { AddressInfo } from "node:net";

import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { ean13 } from "./bars";
import { api, dialog, menu, named, openAdd, openType, record, state, tile, titles, url } from "./helpers";
import { copied, phone, settled, upToDate } from "./offline";
import { ELSEWHERE, elsewhere } from "./pages";

test.use({ storageState: state("main", "first") });
test.setTimeout(180_000);

type Server = Awaited<ReturnType<typeof api>>;

const h1 = (page: Page, name: string) => page.getByRole("heading", { level: 1, name, exact: true });
const bar = (page: Page) => page.locator("header.top .type-name");
const search = (page: Page) => page.getByRole("searchbox", { name: "Search your collection" });
const listed = (page: Page, name: string) =>
  titles(page).getByRole("link", { name: new RegExp(name) });
/** The path and search of the address, without the server. */
const address = (page: Page) => () => {
  const { pathname, search } = new URL(page.url());
  return decodeURIComponent(pathname + search.replaceAll("+", " "));
};
const scroll = (page: Page) => page.locator("main").evaluate((main) => main.scrollTop);

/** Twenty records that share a word, so that their list is longer than the screen. */
async function shelf(server: Server, mark: string): Promise<string> {
  for (let number = 10; number < 30; number += 1) {
    await server.post("/titles", record(`${mark} ${number}`));
  }
  return `${mark} 29`;
}

/** From Home into Vinyl, down the list to a title and back, then Home. Twice. */
async function thereAndBack(page: Page, mark: string, last: string): Promise<void> {
  for (let turn = 0; turn < 2; turn += 1) {
    await menu(page, "Home").click();
    await tile(page, "Vinyl").click();
    await expect(h1(page, "Collection")).toBeVisible();
    await search(page).fill(mark);
    // The search applies a moment after the typing: until then this is the whole list.
    await expect.poll(address(page)).toBe(`/t/vinyl?q=${mark}`);
    await expect(page.getByRole("heading", { name: "Recently added" })).toHaveCount(0);
    await expect(page.getByText("20 titles", { exact: true })).toBeVisible();
    const row = listed(page, last);
    await page.locator("main").evaluate((main) => main.scrollTo(0, main.scrollHeight));
    await expect(row).toBeInViewport();
    const down = await scroll(page);
    expect(down).toBeGreaterThan(0);
    await row.click();
    await expect(h1(page, last)).toBeVisible();
    await expect(bar(page)).toHaveText("Vinyl");

    await page.goBack();
    await expect.poll(address(page)).toBe(`/t/vinyl?q=${mark}`);
    await expect(search(page)).toHaveValue(mark);
    await expect.poll(() => scroll(page)).toBe(down);
    // The search replaced the address, so the next Back is Home.
    await page.goBack();
    await expect(h1(page, "Home")).toBeVisible();
  }
}

/** A wish added inside Vinyl, its own wishlist, and MTG's import. Nothing asks which type. */
async function addWishImport(page: Page, name: string): Promise<void> {
  await openAdd(page, "Vinyl");
  await expect(bar(page)).toHaveText("Vinyl");
  await expect(page.getByLabel("Category")).toHaveCount(0);
  await page.getByLabel("Title (required)").fill(name);
  await page.getByRole("radio", { name: "On my wishlist" }).check();
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(h1(page, name)).toBeVisible();
  await expect(bar(page)).toHaveText("Vinyl");

  await menu(page, "Wishlist").click();
  await expect(h1(page, "Wishlist")).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name })).toBeVisible();
  await expect(page.getByRole("main").getByRole("heading", { level: 2 })).toHaveCount(0);

  await openAdd(page, "MTG");
  await page.getByRole("link", { name: "Import from Moxfield CSV instead" }).click();
  await expect(h1(page, "Import")).toBeVisible();
  await expect(bar(page)).toHaveText("MTG");
  await expect(menu(page, "Collection")).toHaveAttribute("href", "/t/magic");
}

/** Each page that covers every type keeps Vinyl's menu: one tap goes back. */
async function sharedAndBack(page: Page, place: string): Promise<void> {
  await openType(page, "Vinyl");
  const back = async (heading: string) => {
    await expect(h1(page, heading)).toBeVisible();
    await expect(bar(page)).toHaveText("Vinyl");
    await menu(page, "Collection").click();
    await expect.poll(address(page)).toBe("/t/vinyl");
  };
  const fromMore = async (name: string) => {
    await menu(page, "More").click();
    await page
      .getByRole("main")
      .getByRole("link", { name: new RegExp(`^${name}`) })
      .click();
  };
  await menu(page, "More").click();
  await back("More");
  for (const name of ["Needs details", "Locations", "Bin", "Settings", "About"]) {
    await fromMore(name);
    await back(name);
  }
  await fromMore("Locations");
  await page.getByRole("main").getByRole("link", { name: new RegExp(place) }).click();
  await back(place);
}

async function prepare(server: Server, info: TestInfo) {
  const mark = named("Shelved", info).replaceAll(" ", "-");
  const place = named("Attic", info);
  await server.post("/locations", { name: place });
  return { mark, place, last: await shelf(server, mark), wish: named("Longed For", info) };
}

const OLD: readonly [string, string, string][] = [
  ["/collection?category=vinyl&q=x&sort=year", "/t/vinyl?q=x&sort=year", "Collection"],
  ["/collection?q=x&owner=shared", "/?q=x", "Home"],
  ["/collection?status=wanted", "/wishlists", "Wishlists"],
  ["/collection", "/", "Home"],
  ["/collection?sort=year", "/", "Home"],
  ["/collection?category=", "/", "Home"],
  ["/add?category=cd&barcode=4006381333931", "/t/cd/add?barcode=4006381333931", "Add"],
  ["/add?barcode=4006381333931", "/add?barcode=4006381333931", "Which type is it?"],
  ["/add", "/", "Home"],
  ["/wishlists", "/wishlists", "Wishlists"],
  ["/wishlists?user=nobody", "/wishlists?user=nobody", "Wishlists"],
  ["/wishlists?category=cd&user=nobody", "/t/cd/wishlist?user=nobody", "Wishlist"],
  ["/import?category=magic", "/t/magic/import", "Import"],
  ["/import", "/", "Home"],
  ["/scan", "/scan", "Scan"],
  ["/needs", "/needs", "Needs details"],
  ["/waiting", "/waiting", "Waiting to upload"],
  ["/locations", "/locations", "Locations"],
  ["/bin", "/bin", "Bin"],
  ["/more", "/more", "More"],
  ["/settings", "/settings", "Settings"],
  ["/about", "/about", "About"],
];

test.describe("online", () => {
  test("Home to type to title and back, twice", async ({ page, request }, info) => {
    const made = await prepare(await api(request), info);
    await page.goto("/");
    await upToDate(page);
    await expect(tile(page, "Vinyl")).toHaveAccessibleName(/^Vinyl [\d,]+ titles?$/);
    await thereAndBack(page, made.mark, made.last);
  });

  test("add, wishlist and import inside a type", async ({ page }, info) => {
    await page.goto("/");
    await upToDate(page);
    await addWishImport(page, named("Wanted Inside", info));
  });

  test("adding, got it, deleting and undoing stay in the type", async ({ page }, info) => {
    const name = named("Staying", info);
    await copied(page, "/t/cd/add");
    await page.getByLabel("Title (required)").fill(name);
    await page.getByRole("radio", { name: "On my wishlist" }).check();
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await expect(h1(page, name)).toBeVisible();
    await expect(bar(page)).toHaveText("CDs");

    await menu(page, "Wishlist").click();
    await page.getByRole("button", { name: `Got it: ${name}` }).click();
    await dialog(page, `Got it: ${name}`).getByRole("button", { name: "Save" }).click();
    await expect(h1(page, name)).toBeVisible();
    await expect(bar(page)).toHaveText("CDs");

    await page.getByRole("button", { name: "Delete title" }).click();
    await dialog(page, `Delete ${name}?`).getByRole("button", { name: "Delete" }).click();
    await expect.poll(address(page)).toBe("/t/cd");
    await page.getByRole("button", { name: "Undo" }).click();
    await expect(h1(page, name)).toBeVisible();
    await expect(bar(page)).toHaveText("CDs");
  });

  test("each shared page and back to the type", async ({ page, request }, info) => {
    const made = await prepare(await api(request), info);
    await page.goto("/");
    await upToDate(page);
    await sharedAndBack(page, made.place);
    // From Home the menu is Home, Scan, More.
    await menu(page, "Home").click();
    await expect(page.getByRole("navigation", { name: "Pages" }).getByRole("link")).toHaveText([
      "Home",
      "Scan",
      "More",
    ]);
  });

  test("every old address still works", async ({ page }) => {
    for (const [from, to, heading] of OLD) {
      await page.goto(from);
      await expect(h1(page, heading), from).toBeVisible();
      await expect.poll(address(page), from).toBe(to);
    }
  });

  test("an old address does not trap Back", async ({ page }) => {
    await page.goto("/about");
    await expect(h1(page, "About")).toBeVisible();
    await page.goto("/collection?category=vinyl");
    await expect.poll(address(page)).toBe("/t/vinyl");
    await page.goBack();
    await expect(h1(page, "About")).toBeVisible();
    await expect.poll(address(page)).toBe("/about");
  });

  test("a scan of a CD from Vinyl", async ({ page }) => {
    const code = ean13();
    await elsewhere(page, code);
    // Reading a code keeps the type: its address and its menu.
    await expect.poll(address(page)).toBe(`/t/vinyl/scan?code=${code}`);
    await expect(menu(page, "Collection")).toHaveAttribute("href", "/t/vinyl");
    const cds = page.getByRole("region", { name: "CDs" });
    await expect(cds.getByText("Choosing one adds it to CDs, not Vinyl.")).toBeVisible();
    await cds.getByRole("button", { name: `Use this: ${ELSEWHERE}` }).click();
    await expect(page.getByLabel("Title (required)")).toHaveValue(ELSEWHERE);
    await expect(bar(page)).toHaveText("CDs");
    await expect.poll(address(page)).toContain("/t/cd/add?");
  });

  test("a code nobody knows, from Home and from a type", async ({ page }) => {
    await page.route("**/api/v1/scan", (route) => {
      const { code } = route.request().postDataJSON() as { code: string };
      return route.fulfill({
        json: { code, remembered: [], found: [], shop: null, by_title: [] },
      });
    });
    const offered = page.getByRole("main").getByRole("listitem");
    for (const [from, first] of [
      ["/scan", "Vinyl"],
      ["/t/book/scan", "Books"],
    ] as const) {
      const code = ean13();
      await copied(page, from);
      await page.getByLabel("Barcode").fill(code);
      await page.getByLabel("Barcode").press("Enter");
      await expect(page.getByText("Add it by hand: you can search by name there.")).toBeVisible();
      await page.getByRole("link", { name: "Add by hand", exact: true }).click();
      await expect(h1(page, "Which type is it?")).toBeVisible();
      // Nothing is taken for the person; inside a type that type is offered first.
      await expect(offered.first()).toHaveText(first);
      await offered.getByRole("link", { name: "CDs", exact: true }).click();
      await expect(bar(page)).toHaveText("CDs");
      await expect(page.getByLabel("Barcodes")).toHaveValue(code);
    }
  });

  test("a refused addition opens in its own type", async ({ page, context }, info) => {
    const name = named("Turned Away", info);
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
    await page.goto("/");
    await upToDate(page);
    await context.setOffline(true);
    await openAdd(page, "CDs");
    await page.getByLabel("Title (required)").fill(name);
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await expect(h1(page, name)).toBeVisible();
    await context.setOffline(false);
    await page.getByRole("link", { name: /not accepted/ }).click({ timeout: 30_000 });
    await page.getByRole("link", { name: "Correct" }).click();
    await expect(h1(page, "Add")).toBeVisible();
    await expect(bar(page)).toHaveText("CDs");
    await expect(page.getByLabel("Title (required)")).toHaveValue(name);
  });

  test("eight types fit without sideways scrolling", async ({ page, request }) => {
    // Read before any route, so the handler waits for nothing and cannot outlive the test.
    const [first] = await (await api(request)).get("/categories");
    const eight = Array.from({ length: 8 }, (_, place) => ({
      ...first,
      key: `invented_${place + 1}`,
      label: `Invented Category ${place + 1}`,
    }));
    await page.route("**/api/v1/categories", (route) => route.fulfill({ json: eight }));
    const none = { recent: [], counts: [], wanted: 0 };
    await page.route("**/api/v1/home", (route) => route.fulfill({ json: none }));
    await page.setViewportSize({ width: 320, height: 740 });
    await page.goto("/");
    const tiles = page.getByRole("navigation", { name: "Types" }).getByRole("link");
    await expect(tiles).toHaveCount(8);
    await expect(tiles.first()).toHaveAccessibleName("Invented Category 1 0 titles");
    for (const size of ["100%", "200%"]) {
      const sizes = await page.evaluate((size) => {
        document.documentElement.style.fontSize = size;
        const main = document.querySelector("main")!;
        return {
          main: main.scrollWidth - main.clientWidth,
          document: document.documentElement.scrollWidth - window.innerWidth,
          smallest: Math.min(
            ...[...document.querySelectorAll(".type-tile")].flatMap((one) => {
              const box = one.getBoundingClientRect();
              return [box.width, box.height];
            }),
          ),
        };
      }, size);
      expect(sizes.main, size).toBeLessThanOrEqual(0);
      expect(sizes.document, size).toBeLessThanOrEqual(0);
      expect(sizes.smallest, size).toBeGreaterThanOrEqual(44);
    }
    await page.unrouteAll({ behavior: "wait" });
  });
});

/** The server as it is, but for one change: from `update()` on, its worker is a newer one. */
async function updating(target: string) {
  const to = new URL(target);
  let newer = false;
  const server = createServer((asked, answer) => {
    const changing = newer && asked.url === "/sw.js";
    const headers = { ...asked.headers };
    if (changing) {
      // The whole script, in plain text: a "not modified" would leave nothing to change.
      delete headers["accept-encoding"];
      delete headers["if-none-match"];
      delete headers["if-modified-since"];
    }
    const sent = forward(
      { host: to.hostname, port: to.port, method: asked.method, path: asked.url, headers },
      (reply) => {
        if (!changing) {
          answer.writeHead(reply.statusCode!, reply.headers);
          reply.pipe(answer);
          return;
        }
        const parts: Buffer[] = [];
        reply.on("data", (part: Buffer) => parts.push(part));
        reply.on("end", () => {
          const worker = Buffer.concat(parts)
            .toString()
            .replace('const VERSION = "', 'const VERSION = "newer-');
          delete reply.headers["content-length"];
          delete reply.headers.etag;
          answer.writeHead(reply.statusCode!, reply.headers);
          answer.end(worker);
        });
      },
    );
    sent.on("error", () => answer.destroy());
    asked.pipe(sent);
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    update: () => void (newer = true),
    close: () => {
      server.closeAllConnections();
      server.close();
    },
  };
}

// The worker hides requests from `page.route`, so nothing of /api/ is routed here.
test.describe("with the worker", () => {
  /** The first four, on a page that has no connection. */
  async function all(page: Page, made: Awaited<ReturnType<typeof prepare>>, info: TestInfo) {
    await thereAndBack(page, made.mark, made.last);
    await addWishImport(page, `${made.wish} ${info.retry}`);
    await sharedAndBack(page, made.place);
  }

  for (const [when, reload] of [
    ["after the connection is lost", false],
    ["after a reload offline", true],
  ] as const) {
    test(`all of it again ${when}`, async ({ request }, info) => {
      test.setTimeout(300_000);
      const made = await prepare(await api(request), info);
      const device = await phone(info);
      const page = await device.start();
      await settled(page);
      await device.line.cut();
      if (reload) await page.reload();
      await all(page, made, info);
      await expect(page.getByText(/^Offline\. /)).toBeVisible();
      await device.done();
    });
  }

  test("opens a type's address directly while offline", async ({ request }, info) => {
    const server = await api(request);
    const name = named("Direct", info);
    const wish = named("Direct Wish", info);
    await server.post("/titles", record(name));
    await server.post("/titles", {
      category: "cd",
      name: wish,
      details: {},
      wishlist: { priority: 2 },
    });
    const device = await phone(info);
    const page = await device.start();
    await settled(page);
    await device.line.cut();
    await page.goto(`/t/vinyl?q=${encodeURIComponent(name)}`);
    await expect(listed(page, name)).toBeVisible();
    await expect(bar(page)).toHaveText("Vinyl");
    await page.goto("/t/cd/wishlist");
    await expect(h1(page, "Wishlist")).toBeVisible();
    await expect(page.getByRole("main").getByRole("link", { name: wish })).toBeVisible();
    await device.done();
  });

  test("an app updated while open goes on", async ({}, info) => {
    const between = await updating(url("main"));
    const device = await phone(info, "main", between.url);
    const page = await device.start();
    await settled(page);
    between.update();
    await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())!.update());
    await expect(page.getByText("A new version is ready")).toBeVisible({ timeout: 60_000 });
    // As a page of 1.2.0 would stand: at an address this version has moved on.
    await page.evaluate(() => history.replaceState(null, "", "/collection?category=vinyl"));
    await page.getByRole("button", { name: "Reload" }).click();
    await expect.poll(address(page)).toBe("/t/vinyl");
    await expect(h1(page, "Collection")).toBeVisible();
    await expect(bar(page)).toHaveText("Vinyl");
    await device.done();
    between.close();
  });
});
