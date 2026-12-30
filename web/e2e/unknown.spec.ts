// Hard problem 2: what this app does not know is shown, and kept as it was.
import { expect, test, type Page } from "@playwright/test";

import { api, dialog, menu, named, record, state, tile, titles, url } from "./helpers";

function sent(page: Page): string[] {
  const bodies: string[] = [];
  page.on("request", (request) => {
    if (request.method() !== "GET") bodies.push(request.postData() ?? "");
  });
  return bodies;
}

test.describe("on a server with a category this app has no module for", () => {
  test.use({ baseURL: url("unknown"), storageState: state("unknown", "first") });

  test("an unknown type has a tile and a readable list", async ({ page, request }, info) => {
    const server = await api(request);
    const name = named("Listed Stamp", info);
    await server.post("/titles", {
      category: "stamps",
      name,
      details: { country: "Freedonia" },
      copies: [{ owner: "shared" }],
    });
    const categories = (await server.get("/categories")) as { key: string; label: string }[];
    const { label } = categories.find((one) => one.key === "stamps")!;

    await page.goto("/");
    await expect(tile(page, label)).toHaveAccessibleName(/[\d,]+ titles?$/);
    await tile(page, label).click();
    await expect(page.getByRole("heading", { level: 1, name: "Collection" })).toBeVisible();
    await expect(page.locator("header.top .type-name")).toHaveText(label);
    await page.getByRole("searchbox", { name: "Search your collection" }).fill(name);
    await expect(titles(page).getByRole("link", { name: new RegExp(name) })).toBeVisible();
    await menu(page, "Add").click();
    await expect(page.getByText("Update BowerShelf to add these.")).toBeVisible();
  });

  test("shows an unknown category and keeps it intact", async ({ page, request }, info) => {
    const server = await api(request);
    const second = await server.person("Second");
    const details = { country: "Freedonia", face_value: "1d" };
    const title = await server.post("/titles", {
      category: "stamps",
      name: named("Penny", info),
      year: 1900,
      details,
      copies: [{ owner: second.id, details: { mint: "yes" } }],
    });
    const bodies = sent(page);

    await page.goto(`/title/${title.id}`);
    await expect(page.getByRole("heading", { level: 1, name: title.name })).toBeVisible();
    await expect(page.locator(".cover.large")).toBeVisible();
    await expect(page.getByRole("heading", { level: 3, name: "Second" })).toBeVisible();
    await expect(page.getByText("Freedonia")).toBeVisible();
    await expect(page.getByText("face_value")).toBeVisible();
    await expect(page.getByText("mint", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Add a copy" })).toHaveCount(0);
    await expect(page.getByText("Update BowerShelf to add more of these")).toBeVisible();

    const renamed = named("Penny Renamed", info);
    await page.getByRole("button", { name: "Edit title" }).click();
    const sheet = dialog(page, "Edit title");
    await sheet.getByLabel("Name (required)").fill(renamed);
    await sheet.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { level: 1, name: renamed })).toBeVisible();

    await page.getByRole("button", { name: "Edit Second’s copy" }).click();
    const copy = dialog(page, "Edit copy");
    await copy.getByLabel("Notes").fill("Seen in the page");
    await copy.getByRole("button", { name: "Save" }).click();
    // The sheet closes only once the server has the change.
    await expect(copy).toHaveCount(0);
    await expect(page.getByText("Seen in the page")).toBeVisible();

    expect(bodies).toHaveLength(2);
    expect(bodies.filter((body) => body.includes("details"))).toEqual([]);
    const saved = await server.get(`/titles/${title.id}`);
    expect(saved.details).toEqual(details);
    expect(saved.copies[0].details).toEqual({ mint: "yes" });
    expect([saved.name, saved.copies[0].notes]).toEqual([renamed, "Seen in the page"]);
  });
});

test.describe("in a category this app knows", () => {
  test.use({ storageState: state("main", "first") });

  test("keeps an unknown field in a known category", async ({ page, request }, info) => {
    const server = await api(request);
    const title = await server.post("/titles", record(named("Newer Field", info)));
    await page.route(`**/api/v1/titles/${title.id}`, async (route) => {
      if (route.request().method() !== "GET") return route.continue();
      const response = await route.fetch();
      const body = await response.json();
      body.details.future_field = "from a newer server";
      await route.fulfill({ response, json: body });
    });
    const bodies = sent(page);

    await page.goto(`/title/${title.id}`);
    await expect(page.getByRole("heading", { name: "Other details" })).toBeVisible();
    await expect(page.getByText("future_field")).toBeVisible();
    await expect(page.getByText("from a newer server")).toBeVisible();

    await page.getByRole("button", { name: "Edit title" }).click();
    const sheet = dialog(page, "Edit title");
    await sheet.getByLabel("Label", { exact: true }).fill("Changed");
    await sheet.getByRole("button", { name: "Save" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(page.getByText("Changed")).toBeVisible();

    expect(bodies).toHaveLength(1);
    expect(bodies[0]).not.toContain("future_field");
  });
});
