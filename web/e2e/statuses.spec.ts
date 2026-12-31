// The quick screen, from the link in the collection to "0 left" (requirement 12).
import { expect, test } from "@playwright/test";

import { api, named, state } from "./helpers";
import { copied } from "./offline";

test.use({ storageState: state("main", "first") });

test("goes through games without a status, left half-way and taken up again", async (
  { page, request },
  info,
) => {
  test.setTimeout(120_000);
  const server = await api(request);
  const tag = named("Sorting", info).replaceAll(" ", "-");
  const ids: string[] = [];
  for (const letter of ["A", "B", "C"]) {
    const made = await server.post("/titles", {
      category: "video_game",
      name: `${tag} ${letter}`,
      details: { platform: "Console One" },
      copies: [{ owner: "shared" }],
    });
    ids.push(made.id);
  }
  const status = async (at: number) => {
    const held = await server.get(`/titles/${ids[at]}`);
    return held.statuses.find((row: any) => row.user_id === server.user.id)?.status ?? null;
  };
  const shown = page.locator(".title-head h2");
  const choose = (word: string) => page.getByRole("button", { name: new RegExp(`^${word}`) });

  await copied(page, `/t/video_game?q=${tag}`);
  await expect(page.getByText("3 games have no status.")).toBeVisible();
  await page.getByRole("link", { name: "Go through them" }).click();
  await expect(shown).toHaveText(`${tag} A`);
  await expect(page.getByText("3 left")).toBeVisible();
  await choose("Finished").click();
  await expect(shown).toHaveText(`${tag} B`);
  await choose("Active").click();
  await expect(shown).toHaveText(`${tag} C`);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(shown).toHaveText(`${tag} B`);
  expect([await status(0), await status(1)]).toEqual(["finished", null]);
  await page.getByRole("button", { name: "Skip" }).click();
  await expect(shown).toHaveText(`${tag} C`);

  // Left, and taken up again: what has no status is still there.
  await page.goto(`/t/video_game?q=${tag}`);
  await expect(page.getByText("2 games have no status.")).toBeVisible();
  await page.getByRole("link", { name: "Go through them" }).click();
  await expect(shown).toHaveText(`${tag} B`);
  await choose("Backlog").click();
  await expect(shown).toHaveText(`${tag} C`);
  await choose("Abandoned").click();
  await expect(page.getByText("0 left")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nothing left to go through" })).toBeVisible();
  expect([await status(1), await status(2)]).toEqual(["backlog", "abandoned"]);

  // Played since it went to the Backlog: offered again, and marked so. Times are kept to the
  // second, so the play has to fall in a later one.
  await page.waitForTimeout(1100);
  await server.post("/plays", { title_id: ids[1] });
  await page.goto(`/t/video_game?q=${tag}`);
  await expect(page.getByText("1 in your Backlog was played since.")).toBeVisible();
  await page.getByRole("link", { name: "Go through them" }).click();
  await expect(page.getByRole("heading", { name: "In your Backlog, but played since" })).toBeVisible();
  await choose("Active").click();
  await expect(page.getByText("0 left")).toBeVisible();
});
