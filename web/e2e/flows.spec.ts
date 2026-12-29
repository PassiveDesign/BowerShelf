// Acceptance 1, at both widths.
import { expect, test } from "@playwright/test";

import { api, dialog, named, record, state } from "./helpers";

test.use({ storageState: state("main", "first") });

test("adds a record by hand", async ({ page, request }, info) => {
  const name = named("Hand Entered", info);
  await page.goto("/add");
  await page.getByLabel("Category").selectOption({ label: "Vinyl" });
  await page.getByLabel("Title (required)").fill(name);
  await page.getByLabel("Artists").fill("Artist One\nArtist Two");
  await page.getByLabel("Year").fill("1973");
  await page.getByLabel("Media condition").selectOption("VG+");
  await page.getByRole("button", { name: "Add", exact: true }).click();

  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.getByText("Artist One, Artist Two").first()).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "First" })).toBeVisible();
  await expect(page.getByText("Media VG+")).toBeVisible();

  const server = await api(request);
  const found = await server.get(`/titles?q=${encodeURIComponent(name)}`);
  expect(found.total).toBe(1);
  expect(found.items[0].year).toBe(1973);
});

test("adds a second copy with a different owner", async ({ page, request }, info) => {
  const server = await api(request);
  const name = named("Two Owners", info);
  const title = await server.post("/titles", record(name, [{ owner: server.user.id }]));

  await page.goto(`/title/${title.id}`);
  await page.getByRole("button", { name: "Add a copy" }).click();
  const sheet = dialog(page, "Add a copy");
  await sheet.getByLabel("Owner").selectOption({ label: "Second" });
  await sheet.getByRole("button", { name: "Save" }).click();

  await expect(page.getByRole("heading", { level: 3, name: "Second" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "First" })).toBeVisible();
  const second = await server.person("Second");
  const saved = await server.get(`/titles/${title.id}`);
  expect(saved.copies.map((copy: { owner: string }) => copy.owner).sort()).toEqual(
    [server.user.id, second.id].sort(),
  );
});

test("edits a title", async ({ page, request }, info) => {
  const server = await api(request);
  const title = await server.post("/titles", record(named("Before Edit", info)));
  const name = named("After Edit", info);

  await page.goto(`/title/${title.id}`);
  await page.getByRole("button", { name: "Edit title" }).click();
  const sheet = dialog(page, "Edit title");
  await sheet.getByLabel("Title (required)").fill(name);
  await sheet.getByLabel("Label", { exact: true }).fill("Label Two");
  await sheet.getByRole("button", { name: "Save" }).click();

  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.getByText("Label Two")).toBeVisible();
  const saved = await server.get(`/titles/${title.id}`);
  expect([saved.version, saved.name, saved.details.label]).toEqual([2, name, "Label Two"]);
  expect(saved.details.artists).toEqual(["Artist One"]);
});

test("refuses a stale edit and shows both values", async ({ page, request, playwright }, info) => {
  const server = await api(request);
  const title = await server.post("/titles", record(named("Contested", info)));
  const mine = named("Mine", info);
  const theirs = named("Theirs", info);

  await page.goto(`/title/${title.id}`);
  await page.getByRole("button", { name: "Edit title" }).click();
  const sheet = dialog(page, "Edit title");
  await sheet.getByLabel("Title (required)").fill(mine);

  // The second person saves in between.
  const context = await playwright.request.newContext({
    baseURL: info.project.use.baseURL,
    storageState: state("main", "second"),
  });
  await (await api(context)).patch(`/titles/${title.id}`, 1, { name: theirs });
  await context.dispose();

  await sheet.getByRole("button", { name: "Save" }).click();
  const stale = dialog(page, "Someone else changed this first");
  await expect(stale.getByText(theirs)).toBeVisible();
  await expect(stale.getByText(mine)).toBeVisible();
  expect((await server.get(`/titles/${title.id}`)).name).toBe(theirs);

  await stale.getByRole("button", { name: "Use mine" }).click();
  await expect(page.getByRole("heading", { level: 1, name: mine })).toBeVisible();
  expect((await server.get(`/titles/${title.id}`)).name).toBe(mine);
});

test("deletes and undoes", async ({ page, request }, info) => {
  const server = await api(request);
  const name = named("Undone", info);
  const title = await server.post("/titles", record(name));

  await page.goto(`/title/${title.id}`);
  await page.getByRole("button", { name: "Delete title" }).click();
  const confirm = dialog(page, `Delete ${name}?`);
  await expect(confirm).toContainText("1 copy");
  await confirm.getByRole("button", { name: "Delete" }).click();

  await expect(page).toHaveURL(/\/collection$/);
  await expect(page.getByText(`Deleted ${name}`)).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();

  await expect(page).toHaveURL(new RegExp(`/title/${title.id}$`));
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  expect((await server.get(`/titles/${title.id}`)).copies).toHaveLength(1);
});

test("turns a wishlist entry into a copy", async ({ page, request }, info) => {
  const server = await api(request);
  const name = named("Wanted Then Got", info);
  const title = await server.post("/titles", record(name, [], { wishlist: {} }));

  await page.goto("/wishlists");
  await page.getByRole("button", { name: `Got it: ${name}` }).click();
  await dialog(page, `Got it: ${name}`).getByRole("button", { name: "Save" }).click();

  await expect(page).toHaveURL(new RegExp(`/title/${title.id}$`));
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "First" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Wanted by" })).toHaveCount(0);
  const saved = await server.get(`/titles/${title.id}`);
  expect([saved.copies.length, saved.wishlist.length]).toEqual([1, 0]);
});

test("the fields for adding a person are all one size", async ({ page }) => {
  await page.goto("/settings");
  const boxes = [];
  for (const label of ["Their username", "Their display name", "Their password"]) {
    boxes.push((await page.getByLabel(label).boundingBox())!);
  }
  expect(new Set(boxes.map((box) => Math.round(box.height))).size).toBe(1);
  // Side by side on a wide screen, where they line up.
  if (page.viewportSize()!.width >= 1280) {
    expect(new Set(boxes.map((box) => Math.round(box.y))).size).toBe(1);
  }
});
