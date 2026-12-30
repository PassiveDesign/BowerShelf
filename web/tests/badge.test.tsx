// A vendor's logo is a picture from their host: drawn only where the server allows their pictures.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { CategoryInfo } from "../src/api/types";
import { Matches } from "../src/parts/Matches";
import { showsPictures, VendorBadge } from "../src/parts/VendorBadge";

const session = vi.hoisted(() => ({ categories: [] as unknown[] }));
vi.mock("../src/session", () => ({ useSession: () => session }));

const badge = {
  src: "https://example.test/logo.png",
  alt: "Powered by Example",
  link: "https://example.test/",
};
const category = (lookups?: object[]) => ({ key: "kind", lookups }) as unknown as CategoryInfo;

describe("a vendor's badge", () => {
  it("is the logo only where pictures are allowed", () => {
    const html = renderToString(createElement(VendorBadge, { badge, pictures: true }));
    expect(html).toContain(`src="${badge.src}"`);
    expect(html).toContain(`href="${badge.link}"`);
  });

  it("is else the words and the link", () => {
    const html = renderToString(createElement(VendorBadge, { badge }));
    expect(html).toContain(`href="${badge.link}"`);
    expect(html).toContain(`>${badge.alt}</a>`);
    expect(html).not.toContain(badge.src);
    expect(html).not.toContain("<img");
  });

  it("is nothing without a badge", () => {
    expect(renderToString(createElement(VendorBadge, { pictures: true }))).toBe("");
  });

  it("asks what the server says of that service", () => {
    const says = (item: object) => [category([{ key: "bgg", ...item }])];
    expect(showsPictures(says({ pictures: true }), "bgg")).toBe(true);
    expect(showsPictures(says({ pictures: false }), "bgg")).toBe(false);
    expect(showsPictures(says({}), "bgg")).toBe(false);
    expect(showsPictures([category()], "bgg")).toBe(false);
    expect(showsPictures([], "bgg")).toBe(false);
    expect(showsPictures(says({ pictures: true }), undefined)).toBe(false);
  });

  it.each([true, false])("in a search, with pictures %s", (pictures) => {
    session.categories = [category([{ key: "bgg", pictures }])];
    const reply = {
      candidates: [{ ref: "1", name: "One", detail: "", link: badge.link, image: null }],
      more: false,
    };
    const html = renderToString(
      createElement(Matches, {
        category: "kind",
        lookup: "bgg",
        reply,
        credit: "",
        badge,
        onUse: () => {},
      }),
    );
    expect(html.includes(badge.src)).toBe(pictures);
    expect(html).toContain(badge.alt);
  });
});
