// Acceptance 9: an import from a pretend Steam, from the form to the end of the quick screen.
import { expect, test, type Page } from "@playwright/test";

import { api, named, state } from "./helpers";
import { copied } from "./offline";
import { account, app } from "./steam";

const KEY = "pretendsteamkey"; // what the server was started with (scripts/ci/e2e.sh)
const field = (page: Page) => page.getByLabel("Steam id, profile address or custom name");
const agree = (page: Page) => page.getByRole("button", { name: "I agree, ask Steam" });
const heading = (page: Page, name: string | RegExp) => page.getByRole("heading", { name });

async function ask(page: Page, name: string): Promise<void> {
  await field(page).fill(name);
  await agree(page).click();
}

test.describe("your own games", () => {
  test.use({ storageState: state("vendors", "first"), baseURL: process.env.E2E_VENDORS_URL });

  test("form, preview, a choice, import, the quick screen, and again", async (
    { page, request },
    info,
  ) => {
    test.setTimeout(300_000);
    const seen: string[] = [];
    page.on("request", (sent) => seen.push(sent.url(), sent.postData() ?? ""));
    page.on("response", (reply) => {
      if (reply.url().includes("/api/")) void reply.text().then((text) => seen.push(text), () => {});
    });
    const n = account();
    const game = (one: number) => new RegExp(`Pretend Steam ${app(n, one)}(?![0-9])`);
    const server = await api(request);
    // Game 2 is here already, boxed.
    await server.post("/titles", {
      category: "video_game",
      name: named("Boxed", info),
      details: { platform: "PC", igdb_id: app(n, 2) * 10 + 1 },
      copies: [{ owner: "shared" }],
    });

    await copied(page, "/t/video_game/add");
    await page.getByRole("link", { name: "Import from Steam instead" }).click();
    await expect(page.getByText(/not affiliated with/).first()).toBeVisible();
    await ask(page, `pretend-${n}`);
    await expect(heading(page, "New (26)")).toBeVisible({ timeout: 90_000 });
    for (const name of [
      "Already here: gets a digital copy (1)",
      "Needs a choice (1)",
      "Not matched: comes in under Steam’s name (1)",
      "Demos, tools and add-ons (1)",
    ]) {
      await expect(heading(page, name)).toBeVisible();
    }
    await page.getByRole("combobox", { name: game(23) }).selectOption({ index: 1 });
    await page.getByRole("checkbox", { name: game(4) }).uncheck();
    await page.getByRole("button", { name: "Import 28 games" }).click();
    await expect(
      page.getByText(/27 added, 1 beside a copy you had, 25 in Backlog, 1 to be looked up later\./),
    ).toBeVisible({ timeout: 120_000 });

    await page.getByRole("link", { name: "Go through the games without a status" }).click();
    const shown = page.locator(".title-head h2");
    const done = heading(page, "Nothing left to go through");
    await expect(shown.or(done).first()).toBeVisible();
    await expect(page.getByText(/hours.*from Steam/).first()).toBeVisible();
    for (let turn = 0; turn < 100 && !(await done.isVisible()); turn += 1) {
      const name = (await shown.textContent())!;
      await page.getByRole("button", { name: /^Finished/ }).click();
      await expect(shown.getByText(name, { exact: true })).toHaveCount(0);
    }
    await expect(done).toBeVisible();

    // Again: nothing new.
    await copied(page, "/t/video_game/import");
    await ask(page, `pretend-${n}`);
    await expect(page.getByText(/28 imported before/)).toBeVisible({ timeout: 90_000 });
    await expect(heading(page, "Left out last time (1)")).toBeVisible();
    await page.getByRole("button", { name: "Refresh hours" }).click();
    await expect(page.getByText(/0 added, 0 beside a copy you had, 0 in Backlog/)).toBeVisible({
      timeout: 120_000,
    });
    expect(seen.filter((text) => text.includes(KEY))).toEqual([]);
  });
});

// As the second person, whose games without a status are in nobody else's way.
test.describe("what Steam does not show", () => {
  test.use({ storageState: state("vendors", "second"), baseURL: process.env.E2E_VENDORS_URL });

  test("a hidden account says where to change that", async ({ page }) => {
    await copied(page, "/t/video_game/import");
    await ask(page, "hidden");
    await expect(page.getByRole("alert").getByText(/Privacy Settings/)).toBeVisible({
      timeout: 90_000,
    });
  });

  test("no playing time: the Backlog box is ticked, and can be unticked", async ({ page }) => {
    test.setTimeout(240_000);
    await copied(page, "/t/video_game/import");
    await ask(page, `untimed-${account()}`);
    const box = page.getByRole("checkbox", { name: "Put these games in my Backlog" });
    await expect(box).toBeChecked({ timeout: 90_000 });
    await box.uncheck();
    await page.getByRole("button", { name: "Import 28 games" }).click();
    await expect(page.getByText(/ 0 in Backlog/)).toBeVisible({ timeout: 120_000 });
  });
});
