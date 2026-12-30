// With BoardGameGeek's covers off, as on the "vendors" server, nothing of theirs that is a
// picture is asked for or named by any page or reply. Their credit and link stay.
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { shopCode } from "./bars";
import { api, named, state, url } from "./helpers";
import { copied } from "./offline";

test.use({ baseURL: url("vendors"), storageState: state("vendors", "first") });
test.setTimeout(240_000);

const PROJECTS = ["phone", "desktop", "firefox"];
const own = (info: TestInfo) => PROJECTS.indexOf(info.project.name) + 1;

const credit = async (page: Page) => {
  const link = page.getByRole("link", { name: "Powered by BGG" }).first();
  await expect(link).toBeVisible({ timeout: 90_000 });
  await expect(link).toHaveAttribute("href", "https://boardgamegeek.com/");
  await expect(page.getByRole("img", { name: "Powered by BGG" })).toHaveCount(0);
};

test("no page asks for, or is told of, a BoardGameGeek picture", async ({ context, page }, info) => {
  const asked: string[] = [];
  const replies: Promise<string>[] = [];
  const refused: string[] = [];
  context.on("request", (one) => asked.push(one.url()));
  context.on("response", (reply) => {
    if (reply.url().includes("/api/")) replies.push(reply.text().catch(() => ""));
  });
  await context.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) =>
      console.log(`CSP ${event.blockedURI}`),
    );
  });
  page.on("console", (message) => {
    if (message.text().startsWith("CSP ")) refused.push(message.text());
  });
  const server = await api(page.request);
  const n = own(info);

  await page.goto("/t/board_game/add");
  await page.getByLabel("Look for").fill(`tableau ${n}`);
  await page.getByLabel("Look for").press("Enter");
  await expect(page.getByRole("button", { name: /^Use this: / }).first()).toBeVisible({
    timeout: 90_000,
  });
  await credit(page);

  await copied(page, "/scan");
  const box = page.getByRole("textbox", { name: "Barcode" });
  await box.fill(shopCode("402"));
  await box.press("Enter");
  const games = page.getByRole("region", { name: "Board games", exact: true });
  await expect(games.getByRole("button", { name: /^Use this: / }).first()).toBeVisible({
    timeout: 90_000,
  });
  await credit(page);

  const made = await server.post("/titles", {
    category: "board_game",
    name: named("Unpictured", info),
    details: { bgg_id: n * 1000 + 902 },
    copies: [{ owner: "shared" }],
  });
  const live = page.waitForResponse((reply) => reply.url().endsWith("/live-image"));
  await page.goto(`/title/${made.id}`);
  expect(await (await live).json()).toBeNull();
  await credit(page);

  const job = await server.get("/imports/jobs/current");
  if (job) await server.remove(`/imports/jobs/${job.id}`);
  await copied(page, "/t/board_game/import");
  await page.getByLabel("BoardGameGeek username").fill(`pretend-${10 + n}`);
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByRole("button", { name: /^Import \d+ games$/ })).toBeVisible({
    timeout: 120_000,
  });
  await credit(page);
  const waiting = await server.get("/imports/jobs/current");
  if (waiting) await server.remove(`/imports/jobs/${waiting.id}`);

  await page.goto("/about");
  await credit(page);
  await page.goto("/settings");
  await expect(page.getByRole("heading", { level: 2, name: "Lookups" })).toBeVisible();
  await page.waitForLoadState("networkidle").catch(() => {});

  expect(asked.filter((address) => address.includes("geekdo"))).toEqual([]);
  expect((await Promise.all(replies)).filter((text) => text.includes("geekdo"))).toEqual([]);
  expect(refused).toEqual([]);
});
