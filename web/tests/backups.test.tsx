// What Settings and Home say about the backups.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { BackupStatus } from "../src/api/types";
import { attentionWords, BackupsView, size } from "../src/parts/Backups";

vi.mock("../src/local/link", () => ({ useLink: () => ({ state: "online", version: 0 }) }));

const status: BackupStatus = {
  running: false,
  last: {
    name: "20260101-033000Z-nightly",
    kind: "nightly",
    made_at: "2026-01-01T03:30:00Z",
    bytes: 1_250_000,
    titles: 12,
    copies: 14,
    pictures: 3,
  },
  kept: 4,
  damaged: [],
  problem: null,
  attention: "",
  next_at: "2026-01-02T03:30:00Z",
  time_zone: "UTC",
};

const show = (changes: Partial<BackupStatus> = {}) =>
  renderToString(
    createElement(BackupsView, { status: { ...status, ...changes }, onNow: () => {} }),
  ).replaceAll("<!-- -->", "");

describe("backups", () => {
  it("shows the last good one, how many are kept and the next", () => {
    const page = show();
    for (const words of ["1.3 MB", "12 titles, 3 pictures", "2 Jan", "03:30", "UTC", ">4<"]) {
      expect(page).toContain(words);
    }
    expect(page).toContain(">Back up now<");
    expect(page).not.toContain('role="alert"');
  });

  it("says a failure and damaged ones in words", () => {
    const page = show({
      problem: { at: "2026-01-02T03:30:00Z", message: "There is not enough room for a backup" },
      damaged: ["20251231-033000Z-nightly"],
    });
    expect(page).toMatch(/The backup on .* failed: There is not enough room for a backup/);
    expect(page).toContain("20251231-033000Z-nightly");
  });

  it("waits while one is made", () => {
    expect(show({ running: true })).toMatch(/disabled="">Backing up…</);
  });

  it("has words for Home only when something is wrong", () => {
    const now = Date.parse("2026-01-04T04:00:00Z");
    expect(attentionWords(status, now)).toBe("");
    expect(attentionWords({ ...status, attention: "failed" }, now)).toBe("The last backup failed");
    expect(attentionWords({ ...status, attention: "old" }, now)).toBe(
      "The last good backup is 3 days old",
    );
    expect(attentionWords({ ...status, attention: "none", last: null }, now)).toBe(
      "There is no backup yet",
    );
  });

  it("writes sizes a person can read", () => {
    expect([size(900), size(2_500_000), size(3_100_000_000)]).toEqual([
      "1 kB",
      "2.5 MB",
      "3.1 GB",
    ]);
  });
});
