// The Add page of one type.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { modules } from "../src/categories";
import { Add } from "../src/screens/Add";

const scanned = modules.find((module) => module.barcodes)!;
const unscanned = modules.find((module) => !module.barcodes)!;
const session = vi.hoisted(() => ({
  user: { id: "u1" },
  users: [],
  locations: [],
  settings: { currency: "AUD" },
  categories: [] as unknown[],
}));
vi.mock("../src/session", () => ({ useSession: () => session }));

const show = (type: string) =>
  renderToString(createElement(Add, { type })).replaceAll("<!-- -->", "");

session.categories = [
  { key: scanned.key, label: scanned.label, imports: [{ key: "file", label: "A File" }] },
  { key: unscanned.key, label: unscanned.label, imports: [], accounts: [] },
  { key: "stamps", label: "Stamps", imports: [] },
];

describe("adding to a type", () => {
  it("has no type picker", () => {
    const html = show(scanned.key);
    expect(html).not.toContain('id="category"');
    expect(html).not.toContain(">Category<");
    expect(html).toContain("What is this?");
  });

  it("offers scan and this type's imports", () => {
    const html = show(scanned.key);
    expect(html).toContain(`href="/t/${scanned.key}/scan"`);
    expect(html).toContain(`href="/t/${scanned.key}/import"`);
    expect(html).toContain("Import from A File instead");
  });

  it("a type without barcodes offers no scan", () => {
    const html = show(unscanned.key);
    expect(html).not.toContain("Scan a barcode");
    expect(html).not.toContain("Import from");
  });

  it("a type this app does not know has no form", () => {
    const html = show("stamps");
    expect(html).toContain("Update BowerShelf to add these.");
    expect(html).not.toContain("<form");
  });
});
