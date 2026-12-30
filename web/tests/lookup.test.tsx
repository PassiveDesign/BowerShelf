// Candidates are offered and nothing more: one or many, none is taken for the person.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { Candidate } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { titleDraft } from "../src/forms/drafts";
import { link } from "../src/local/link";
import { Candidates, Lookup } from "../src/parts/Lookup";

const module = moduleFor("vinyl")!;
const candidate = (ref: string): Candidate => ({
  ref,
  name: `Album ${ref}`,
  detail: "1987",
  link: `https://example.test/release/${ref}`,
  image: null,
});

describe("a lookup", () => {
  it.each([
    ["two candidates", ["1", "2"]],
    ["one candidate", ["1"]],
  ])("shows %s and takes none", (_, refs) => {
    const onUse = vi.fn();
    const reply = { candidates: refs.map(candidate), more: false };
    const html = renderToString(
      createElement(Candidates, { reply, credit: "Data provided by Example.", onUse }),
    );
    expect(html.match(/>Use this</g)).toHaveLength(refs.length);
    expect(html.indexOf("Data provided by Example.")).toBeLessThan(html.indexOf("Album 1"));
    expect(html).not.toContain("nofollow");
    expect(onUse).not.toHaveBeenCalled();
  });

  it("says when nothing was found, and when there are more", () => {
    const show = (candidates: Candidate[], more: boolean) =>
      renderToString(
        createElement(Candidates, { reply: { candidates, more }, credit: "", onUse: () => {} }),
      );
    expect(show([], false)).toContain("Not found. Try another search or add it by hand");
    expect(show([candidate("1")], true)).toContain("There are more");
  });

  it("shows a vendor's logo only where there is one", () => {
    const reply = { candidates: [candidate("1")], more: false };
    const badge = {
      src: "https://example.test/logo.png",
      alt: "Powered by Example",
      link: "https://example.test/",
    };
    const show = (props: object) =>
      renderToString(
        createElement(Candidates, { reply, credit: "", onUse: () => {}, ...props }),
      );
    const html = show({ badge, pictures: true });
    for (const words of [badge.src, `alt="${badge.alt}"`, `href="${badge.link}"`]) {
      expect(html).toContain(words);
    }
    const linked = show({ badge });
    expect(linked).toContain(`href="${badge.link}"`);
    expect(linked).toContain(badge.alt);
    expect(linked).not.toContain(badge.src);
    expect(linked).not.toContain("vendor-badge");
    expect(show({})).not.toContain("vendor-badge");
    expect(show({})).not.toContain("badge-link");
  });

  it("starts with a search box and fills nothing", () => {
    const onFill = vi.fn();
    const html = renderToString(
      createElement(Lookup, {
        module,
        lookup: module.lookups![0]!,
        draft: titleDraft(module),
        onFill,
      }),
    );
    expect(html).toContain("Search");
    expect(html).toContain("Release address");
    expect(html).not.toContain("Use this");
    expect(onFill).not.toHaveBeenCalled();
  });

  it("waits for a connection, offline, and keeps its form", () => {
    link.set("offline");
    const html = renderToString(
      createElement(Lookup, {
        module,
        lookup: module.lookups![0]!,
        draft: titleDraft(module),
        onFill: () => {},
      }),
    );
    link.reset();
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Search</);
    expect(html).toContain("Needs a connection");
    expect(html).toContain("Release address");
    expect(html).not.toContain('role="alert"');
  });
});
