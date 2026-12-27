// Category tabs: what the address means, and what choosing a tab changes.
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Tabs } from "../src/parts/Tabs";
import { activeCount, clearing, tabChange, usable } from "../src/screens/Collection";

const categories = [{ key: "first" }, { key: "second" }];
const address = (text: string) => new URLSearchParams(text);

/** The address after choosing a tab, as `Collection` writes it. */
function chosen(from: string, category: string) {
  const next = address(from);
  for (const [name, value] of Object.entries(tabChange(address(from), category))) {
    if (value) next.set(name, value);
    else next.delete(name);
  }
  return Object.fromEntries(next);
}

describe("choosing a tab", () => {
  it("a tab change keeps the search, status, owner, location and a general sort", () => {
    const general = "q=x&status=both&owner=shared&location=l1&sort=year&order=desc";
    expect(chosen(`${general}&category=first`, "second")).toEqual({
      ...Object.fromEntries(address(general)),
      category: "second",
    });
    expect(chosen(`${general}&category=first`, "")).toEqual(Object.fromEntries(address(general)));
  });

  it("a tab change clears the category's own filters and sort", () => {
    expect(chosen("category=first&f.genre=Jazz&sort=artist&order=desc", "second")).toEqual({
      category: "second",
      order: "desc",
    });
  });
});

describe("the filters", () => {
  it("the category is not counted as a filter", () => {
    expect(activeCount(address("category=first"))).toBe(0);
    expect(activeCount(address("category=first&owner=shared&f.genre=Jazz"))).toBe(2);
  });

  it("Clear keeps the search and the tab", () => {
    expect(clearing(address("q=x&category=first&owner=shared&sort=year"))).toEqual({
      owner: "",
      sort: "",
    });
  });
});

describe("an address from elsewhere", () => {
  it("an unknown category counts as all, without its filters or sort", () => {
    const query = address("category=nowhere&f.genre=Jazz&sort=artist&q=x&owner=shared");
    expect(Object.fromEntries(usable(query, categories))).toEqual({ q: "x", owner: "shared" });
    expect(query.get("category")).toBe("nowhere");
  });

  it("usable returns the same object for a known one", () => {
    for (const text of ["", "category=second&f.genre=Jazz"]) {
      const query = address(text);
      expect(usable(query, categories)).toBe(query);
    }
  });
});

describe("the tab strip", () => {
  it("marks one tab selected and lets only it take focus", () => {
    const tabs = [
      { key: "", label: "All" },
      { key: "first", label: "First" },
      { key: "second", label: "Second" },
    ];
    const html = renderToString(
      <Tabs id="t" label="Categories" tabs={tabs} chosen="first" onChoose={() => {}} />,
    );
    expect(html.match(/aria-selected="true"/g)).toHaveLength(1);
    expect(html.match(/tabindex="0"/g)).toHaveLength(1);
    expect(html.match(/tabindex="-1"/g)).toHaveLength(2);
    expect(html).toContain('aria-label="Categories"');
  });
});
