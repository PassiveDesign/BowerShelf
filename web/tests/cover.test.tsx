// Each kind of cover: a photo, a stored vendor picture, a live one, or the tile.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Cover } from "../src/parts/Cover";

const show = (props: Partial<Parameters<typeof Cover>[0]>) =>
  renderToString(createElement(Cover, { cover: null, name: "Album One", ...props }));

describe("a cover", () => {
  it("is a photo, which may be cropped to the square", () => {
    const html = show({ cover: { type: "photo", id: "p1" } });
    expect(html).toContain('src="/api/v1/photos/p1?size=small"');
    expect(html).toContain('class="cover"');
    expect(html).toContain('alt="Cover of Album One"');
  });

  it("is a stored vendor picture, shown whole", () => {
    const html = show({ cover: { type: "cover", id: "c1" }, large: true });
    expect(html).toContain('src="/api/v1/covers/c1?size=large"');
    expect(html).toContain('class="cover large whole"');
  });

  it("is a live picture only when nothing is stored", () => {
    const live = "https://i.example.test/a.jpg";
    const html = show({ live });
    expect(html).toContain(`src="${live}"`);
    expect(html).toContain('class="cover whole"');
    expect(show({ live, cover: { type: "cover", id: "c1" } })).not.toContain(live);
  });

  it("is a tile with the title and creators otherwise", () => {
    const html = show({ creators: "Artist One", live: null });
    expect(html).toContain("cover tile");
    expect(html).toContain("Album One");
    expect(html).toContain("Artist One");
    expect(html).not.toContain("<img");
  });
});
