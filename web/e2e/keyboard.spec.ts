// Everything by keyboard alone, at both widths, light and dark.
import {
  expect,
  request as requests,
  test,
  type Browser,
  type BrowserContextOptions,
  type Locator,
  type Page,
  type TestInfo,
} from "@playwright/test";

import { api, named, record, state, tile, url } from "./helpers";
import { upToDate } from "./offline";
import { bggImport, DIALOGS, furnish, link, SCREENS } from "./pages";

test.skip(({ browserName }) => browserName !== "chromium", "Chromium is enough for this");

type Scheme = "light" | "dark";

async function open(
  browser: Browser,
  options: BrowserContextOptions,
  info: TestInfo,
  scheme: Scheme,
  signedOut = false,
) {
  const context = await browser.newContext({
    ...options,
    ...info.project.use,
    baseURL: url("main"),
    colorScheme: scheme,
    storageState: signedOut ? undefined : state("main", "first"),
  });
  context.setDefaultTimeout(30_000);
  return { context, page: await context.newPage() };
}

const server = () =>
  requests.newContext({ baseURL: url("main"), storageState: state("main", "first") });

/** Number every control that Tab should reach, and note how it looks without focus. */
async function mark(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    (document.activeElement as HTMLElement | null)?.blur();
    const wanted = "a[href], button, input, select, textarea, summary, [tabindex]";
    const radios = new Map<string, HTMLInputElement>();
    for (const radio of document.querySelectorAll<HTMLInputElement>("input[type=radio]")) {
      if (radio.checked || !radios.has(radio.name)) radios.set(radio.name, radio);
    }
    const names: string[] = [];
    for (const element of document.querySelectorAll<HTMLElement>(wanted)) {
      if (element.matches(":disabled, [tabindex='-1'], input[type=hidden]")) continue;
      if (element instanceof HTMLInputElement && element.type === "radio") {
        if (radios.get(element.name) !== element) continue;
      }
      if (element.closest("[inert]") || !element.checkVisibility({ visibilityProperty: true })) {
        continue;
      }
      const closed = element.closest("details:not([open])");
      if (closed && element.tagName !== "SUMMARY") continue;
      const look = getComputedStyle(element);
      element.dataset.tab = String(names.length);
      element.dataset.look = `${look.outlineStyle} ${look.outlineWidth} ${look.boxShadow}`;
      const said = element.getAttribute("aria-label") ?? element.textContent ?? "";
      names.push(`${element.tagName.toLowerCase()} ${said.trim().slice(0, 40)}`);
    }
    // Where Tab goes from is the place last used, so it is put at the top.
    const top = document.createElement("div");
    top.tabIndex = -1;
    document.body.prepend(top);
    top.focus({ preventScroll: true });
    top.addEventListener("blur", () => top.remove(), { once: true });
    return names;
  });
}

/** What has the focus: its number, whether that shows, and whether something lies over it. */
const focused = (page: Page) =>
  page.evaluate(() => {
    const element = document.activeElement as HTMLElement | null;
    if (!element || element === document.body) return { number: -1, shows: true, clear: true };
    const look = getComputedStyle(element);
    const shows =
      element.dataset.look !== `${look.outlineStyle} ${look.outlineWidth} ${look.boxShadow}`;
    const box = element.getClientRects()[0]!;
    const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    const clear = hit !== null && element.contains(hit);
    return { number: Number(element.dataset.tab ?? -2), shows, clear };
  });

/** Tab from the top: each control once, in page order, in sight, and no trap at the end. */
async function walk(page: Page, where: string): Promise<string[]> {
  await page.waitForLoadState("networkidle").catch(() => {});
  const names = await mark(page);
  const faults: string[] = [];
  const reached: number[] = [];
  // Some fields, such as a date, take Tab more than once.
  for (let press = 0; press < names.length * 4 + 10; press += 1) {
    await page.keyboard.press("Tab");
    const now = await focused(page);
    if (now.number === -2) continue; // a region that scrolls
    if (now.number === -1 || (reached.length > 1 && now.number === reached[0])) break;
    if (reached.at(-1) === now.number) continue;
    if (!now.shows) faults.push(`${where}: no sign of focus on ${names[now.number]}`);
    if (!now.clear) faults.push(`${where}: covered: ${names[now.number]}`);
    reached.push(now.number);
  }
  const expected = names.map((_, number) => number);
  if (reached.join() !== expected.join()) {
    const missed = expected.filter((number) => !reached.includes(number)).map((n) => names[n]);
    faults.push(`${where}: Tab order ${reached.join()} of ${names.length}, missed ${missed}`);
  }
  return faults;
}

/** Press Tab, or the key given, until this has the focus. */
async function tabTo(page: Page, target: Locator, key = "Tab"): Promise<void> {
  await expect(target).toBeVisible();
  await expect(target).toBeEnabled();
  for (let press = 0; press < 200; press += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press(key);
  }
  throw new Error(`${key} never reached ${target}`);
}

/** Press Undo, reached by Tab from where the focus is in three presses at most. */
async function undoWithin(page: Page, undo: Locator): Promise<void> {
  await expect(undo).toBeVisible();
  for (let press = 0; press < 3; press += 1) {
    await page.keyboard.press("Tab");
    if (await undo.evaluate((element) => element === document.activeElement)) {
      await page.keyboard.press("Enter");
      return;
    }
  }
  throw new Error("Tab did not reach Undo within three presses");
}

const press = async (page: Page, target: Locator, key = "Enter") => {
  await tabTo(page, target);
  await page.keyboard.press(key);
};

const type = async (page: Page, target: Locator, words: string) => {
  await tabTo(page, target);
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type(words);
};

for (const scheme of ["light", "dark"] as const) {
  test(`Tab reaches everything on each page, ${scheme}`, async (
    { browser, contextOptions },
    info,
  ) => {
    test.setTimeout(900_000);
    const data = await furnish(await server(), info, `tab ${scheme}`);
    const faults: string[] = [];
    for (const screen of SCREENS) {
      const { context, page } = await open(
        browser,
        contextOptions,
        info,
        scheme,
        screen.signedOut,
      );
      await screen.open(page, data);
      faults.push(...(await walk(page, `${screen.name} ${scheme} ${info.project.name}`)));
      await context.close();
    }
    expect(faults).toEqual([]);
  });

  test(`each dialog holds the focus and gives it back, ${scheme}`, async (
    { browser, contextOptions },
    info,
  ) => {
    test.setTimeout(900_000);
    const request = await server();
    const data = await furnish(request, info, `keys ${scheme}`);
    const faults: string[] = [];
    for (const dialog of DIALOGS) {
      if (dialog.phoneOnly && info.project.name !== "phone") continue;
      const { context, page } = await open(browser, contextOptions, info, scheme);
      const opener = await dialog.opener(page, data, request);
      await opener.focus();
      await page.keyboard.press("Enter");
      const box = page.getByRole("dialog", { name: dialog.title });
      await expect(box).toBeVisible();
      const where = `${dialog.name} ${scheme} ${info.project.name}`;
      const inside = () =>
        box.evaluate((element) => {
          const active = document.activeElement;
          return active === document.body ? "nowhere" : String(element.contains(active));
        });
      if ((await inside()) !== "true") faults.push(`${where}: the focus did not move in`);
      for (let turn = 0; turn < 40; turn += 1) {
        await page.keyboard.press("Tab");
        if ((await inside()) === "false") {
          faults.push(`${where}: Tab left the dialog`);
          break;
        }
      }
      // A date field that is open would take the first Escape for itself.
      await box.locator("button").first().focus();
      await page.keyboard.press("Escape");
      await expect(box).toHaveCount(0);
      const back = await opener.evaluate((element) => element === document.activeElement);
      if (!back) faults.push(`${where}: the focus did not return`);
      await context.close();
    }
    expect(faults).toEqual([]);
  });

  test(`whole jobs by keyboard, ${scheme}`, async ({ browser, contextOptions }, info) => {
    test.setTimeout(600_000);
    const data = await furnish(await server(), info, `jobs ${scheme}`);

    // Sign in.
    const stranger = await open(browser, contextOptions, info, scheme, true);
    await stranger.page.goto("/");
    await type(stranger.page, stranger.page.getByLabel("Username"), "first");
    await type(stranger.page, stranger.page.getByLabel("Password"), process.env.E2E_PASSPHRASE!);
    await stranger.page.keyboard.press("Enter");
    await upToDate(stranger.page);
    await stranger.context.close();

    const { context, page } = await open(browser, contextOptions, info, scheme);
    await page.goto("/");
    await upToDate(page);
    const button = (name: string | RegExp) =>
      page.getByRole("button", { name, exact: typeof name === "string" }).first();

    // Add a title, choosing "On my wishlist" with the arrows.
    const wish = named(`Keyed ${scheme}`, info);
    await press(page, tile(page, "Vinyl"));
    await press(page, link(page, "Add").filter({ visible: true }));
    await type(page, page.getByLabel("Title (required)"), wish);
    await tabTo(page, page.getByRole("radio", { name: "I own it" }));
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("radio", { name: "On my wishlist" })).toBeChecked();
    await press(page, button("Add"));
    await expect(page.getByRole("heading", { level: 1, name: wish })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Wanted by" })).toBeVisible();

    // Type a barcode and save it for later.
    await page.goto("/scan");
    await type(page, page.getByLabel("Barcode"), info.project.name === "phone" ? "96385074" : "036000291452");
    await page.keyboard.press("Enter");
    await press(page, button("Save for later"));
    await expect(page.getByText(/saved/i).first()).toBeVisible();

    // Filter.
    await page.goto("/t/vinyl");
    if (info.project.name === "phone") await press(page, button(/^Filters/));
    const genre = page.getByLabel("Genre").filter({ visible: true });
    await tabTo(page, genre);
    await genre.selectOption("Jazz");
    if (info.project.name === "phone") await press(page, button("Done"));
    await expect(page).toHaveURL(/f\.genre=Jazz/);

    // Edit and save.
    await page.goto(`/title/${data.title}`);
    await press(page, button("Edit title"));
    const sheet = page.getByRole("dialog", { name: "Edit title" });
    await type(page, sheet.getByLabel("Label", { exact: true }), "Keyed Label");
    await page.keyboard.press("Enter");
    await expect(sheet).toHaveCount(0);
    await expect(page.getByText("Keyed Label").first()).toBeVisible();

    // Delete and undo.
    await press(page, button("Delete title"));
    const confirm = page.getByRole("dialog", { name: /^Delete / });
    await press(page, confirm.getByRole("button", { name: "Delete", exact: true }));
    // After the move the heading has the focus, and the offer to undo comes right after it.
    await undoWithin(page, button("Undo"));
    await expect(page.getByRole("heading", { level: 1, name: data.name })).toBeVisible();

    // The same after deleting a wish, where the page stays and the row goes.
    const unwanted = named(`Unwanted ${scheme}`, info);
    const request = await server();
    await (await api(request)).post("/titles", record(unwanted, [], { wishlist: {} }));
    await page.goto("/wishlists");
    await press(page, button(`Delete ${unwanted}`));
    const off = page.getByRole("dialog", { name: /off your list/ });
    await press(page, off.getByRole("button", { name: "Delete", exact: true }));
    await expect(off).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    await undoWithin(page, button("Undo"));
    await expect(button(`Delete ${unwanted}`)).toBeVisible();

    // Choose an import file.
    await page.goto("/t/magic/import");
    await tabTo(page, page.getByLabel("Moxfield CSV file"));
    const chooser = page.waitForEvent("filechooser");
    await page.keyboard.press("Enter");
    await (await chooser).setFiles({
      name: "haves.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("Count,Name\n1,Card One\n"),
    });

    // Import an account's collection, with the server's replies given to the browser.
    let current: object | null = null;
    const job = {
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
    };
    await bggImport(page, null);
    await page.route("**/api/v1/imports/jobs/current", (route) =>
      route.fulfill({ json: current }),
    );
    await page.route("**/api/v1/imports/jobs", (route) => {
      current = job;
      return route.fulfill({ status: 201, json: job });
    });
    await page.route("**/api/v1/imports/jobs/*/confirm", (route) => {
      const result = { batch_id: "b", titles_added: 1, added: 1, changed: 0 };
      current = { ...job, state: "done", result };
      return route.fulfill({ status: 201, json: result });
    });
    await page.goto("/t/board_game/import");
    await type(page, page.getByLabel("BoardGameGeek username"), "invented");
    await press(page, button("Preview"));
    await press(page, page.getByRole("checkbox", { name: "Add row 1: Invented Game 1" }), "Space");
    await expect(button("Import 0 games")).toBeDisabled();
    await page.keyboard.press("Space");
    await press(page, button("Import 1 game"));
    await expect(page.getByText("1 added, 0 changed, 1 new title.")).toBeVisible();

    // Back up now.
    await page.goto("/settings");
    await press(page, button("Back up now"));
    await expect(button("Back up now")).toBeEnabled({ timeout: 30_000 });
    await expect(page.getByText(/· .* titles, .* pictures/)).toBeVisible();
    await context.close();
  });
}
