// Vendor pictures a browser would load itself: stand-ins, so that no test reaches anybody.
import type { BrowserContext } from "@playwright/test";

import { png } from "./picture";

const HOSTS = [
  "https://i.discogs.com/**",
  "https://cf.geekdo-images.com/**",
  "https://covers.openlibrary.org/**",
  "https://*.archive.org/**",
  "https://cards.scryfall.io/**",
];

export async function standIns(context: BrowserContext): Promise<void> {
  for (const host of HOSTS) {
    await context.route(host, (route) =>
      route.fulfill({ contentType: "image/png", body: png(64) }),
    );
  }
}
