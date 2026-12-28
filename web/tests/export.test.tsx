// The downloads in Settings.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { ExportView } from "../src/parts/Export";

const link = vi.hoisted(() => ({ state: "online" }));
vi.mock("../src/local/link", () => ({ useLink: () => ({ state: link.state, version: 0 }) }));

const info = {
  titles: 1234,
  photos: 3,
  bytes: 2_500_000,
  busy: false,
  categories: [
    { key: "vinyl", label: "Vinyl", titles: 1234 },
    { key: "cd", label: "CDs", titles: 0 },
  ],
};
const show = () =>
  renderToString(createElement(ExportView, { info, onPick: () => {} })).replaceAll("<!-- -->", "");

describe("export", () => {
  it("offers everything, and each category that has titles", () => {
    const page = show();
    expect(page).toContain("Everything (JSON and photos): 1,234 titles, 3 photos, 2.5 MB");
    expect(page).toContain("Vinyl (CSV): 1,234");
    expect(page).not.toContain("CDs");
  });

  it("waits for a connection", () => {
    link.state = "offline";
    expect(show()).toContain('disabled=""');
  });
});
