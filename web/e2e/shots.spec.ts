// Home, the collection on two tabs, a detail page, the add form and scanning, light and dark.
import { expect, test } from "@playwright/test";

import { film } from "./bars";
import { api, record, state } from "./helpers";
import { png } from "./picture";
import { comparison, searched } from "./pressings";

test.use({ storageState: state("main", "first") });

// One invented title in each category, beside the record.
const OTHERS = [
  [
    "cd",
    "Invented Disc",
    { artists: ["Artist One"], label: "Label One", genres: ["Jazz"], discs: 1 },
    { media_condition: "NM", case_condition: "VG", matrix_runout: "INV-2001-A" },
  ],
  [
    "book",
    "Invented Volume",
    { authors: ["Writer One"], publisher: "Press One", format: "Paperback", pages: 320 },
    { condition: "very_good", signed: "yes" },
  ],
  [
    "video_game",
    "Invented Quest",
    { platform: "Console One", region: "PAL", developer: "Studio One", genres: ["Puzzle"] },
    { completeness: "complete", condition: "good" },
  ],
  [
    "board_game",
    "Invented Towers",
    { designers: ["Designer One"], min_players: 2, max_players: 4, play_time: 45, bgg_id: 13 },
    { condition: "new", complete: "yes", sleeved: "no" },
  ],
  ["magic", "Invented Card", { set_code: "inv", collector_number: "1" }, { finish: "nonfoil" }],
] as const;

test("takes screenshots", async ({ page, request }) => {
  test.setTimeout(600_000);
  const server = await api(request);
  const second = await server.person("Second");
  const copies = [
    {
      owner: server.user.id,
      price_cents: 3500,
      notes: "Gatefold sleeve",
      details: { media_condition: "VG+", sleeve_condition: "VG" },
    },
    { owner: second.id },
  ];
  const title = await server.post("/titles", record("Invented Sessions", copies, { year: 1973 }));
  const saved = await server.get(`/titles/${title.id}`);
  await server.upload(saved.copies[0].id, png());

  const made: Record<string, string> = {};
  for (const [category, name, details, held] of OTHERS) {
    const body = { category, name, details, copies: [{ owner: "shared", details: held }] };
    made[category] = (await server.post("/titles", body)).id;
  }
  // No test asks BoardGameGeek for anything: its logo here is a stand-in.
  await page.route("https://cf.geekdo-images.com/**", (route) =>
    route.fulfill({ contentType: "image/png", body: png(64) }),
  );
  await page.route("**/api/v1/lookups/search", (route) => route.fulfill({ json: searched(9) }));
  await page.route("**/api/v1/lookups/details", (route) => {
    const { ref } = route.request().postDataJSON() as { ref: string };
    return route.fulfill({ json: comparison(ref) });
  });

  const screens = [
    ["home", "/", "Recently added"],
    ["list", "/collection?sort=created_at&order=desc", "Invented Sessions"],
    ["category", "/collection?category=vinyl&sort=created_at&order=desc", "Invented Sessions"],
    ["detail", `/title/${title.id}`, "Gatefold sleeve"],
    ["add", "/add", "What is this?"],
    ["scan", "/scan", ""],
  ];
  // A camera that films a white wall, so that nothing is read.
  await film(page, "");
  for (const [width, height] of [
    [390, 844],
    [1280, 800],
  ]) {
    await page.setViewportSize({ width: width!, height: height! });
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      for (const [name, path, text] of screens) {
        await page.goto(path!);
        if (text) {
          await expect(page.getByText(text).first()).toBeVisible();
        } else {
          const camera = page.getByLabel("Camera");
          await expect(camera).toBeVisible({ timeout: 60_000 });
          await expect
            .poll(() => camera.evaluate((video: HTMLVideoElement) => video.videoWidth))
            .toBeGreaterThan(0);
        }
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
      }
      const shot = async (name: string) => {
        await expect(page.locator("html")).toHaveAttribute("data-mode", scheme);
        await page.waitForLoadState("networkidle");
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: `shots/${name}-${width}-${scheme}.png` });
      };
      await page.goto("/collection?sort=created_at&order=desc");
      await expect(page.getByText("Invented Card").first()).toBeVisible();
      await shot("six");
      // Tall enough for a whole form, list or page: the page scrolls inside itself.
      for (const [category, name] of OTHERS) {
        if (category === "magic") continue;
        await page.setViewportSize({ width: width!, height: 2000 });
        await page.goto(`/add?category=${category}`);
        await expect(page.getByText("What is this?")).toBeVisible();
        await shot(`add-${category}`);
        await page.setViewportSize({ width: width!, height: 1200 });
        await page.goto(`/title/${made[category]}`);
        await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
        await shot(`detail-${category}`);
      }
      await page.setViewportSize({ width: width!, height: 3600 });
      await page.goto("/add?category=vinyl");
      await page.getByLabel("Look for").fill("album");
      await page.getByLabel("Look for").press("Enter");
      await expect(page.getByText("Details for 9 of 9")).toBeVisible();
      await shot("pressings-before");
      await page.getByLabel("What is etched near the label?").fill("INV-1002");
      await expect(page.locator("mark").first()).toBeVisible();
      await shot("pressings-after");
      await page.setViewportSize({ width: width!, height: height! });
    }
  }
});
