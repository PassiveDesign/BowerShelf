// Every address of 1.2.0 still leads somewhere, and a type's address reads back.
import { describe, expect, it } from "vitest";

import { moved, placed, typePath } from "../src/addresses";

const ask = (address: string) => {
  const [path = "", query = ""] = address.split("?");
  return moved(path, new URLSearchParams(query));
};

describe("old addresses", () => {
  it.each([
    ["/collection?category=vinyl", "/t/vinyl"],
    [
      "/collection?category=vinyl&q=a&owner=shared&location=l1&status=both&sort=year&order=desc&f.genre=Jazz",
      "/t/vinyl?q=a&owner=shared&location=l1&status=both&sort=year&order=desc&f.genre=Jazz",
    ],
    ["/collection?q=blue+hour", "/?q=blue+hour"],
    ["/collection?q=x&owner=shared&sort=year", "/?q=x"],
    ["/collection?category=&q=x", "/?q=x"],
    ["/collection?status=wanted", "/wishlists"],
    ["/collection?status=wanted&q=x", "/?q=x"],
    ["/collection", "/"],
    ["/collection?owner=shared&sort=price", "/"],
    ["/add?category=cd", "/t/cd/add"],
    ["/add?category=cd&barcode=123&owner=shared", "/t/cd/add?barcode=123&owner=shared"],
    ["/add?category=book&waiting=w1", "/t/book/add?waiting=w1"],
    ["/add?barcode=123", null],
    ["/add?owner=shared", null],
    ["/add?note=x", null],
    ["/add?scan=s1", null],
    ["/add?lookup=discogs", null],
    ["/add?ref=1", null],
    ["/add?etched=A1", null],
    ["/add?waiting=w1", null],
    ["/add", "/"],
    ["/add?category=", "/"],
    ["/wishlists", null],
    ["/wishlists?user=u1", null],
    ["/wishlists?category=vinyl&user=u1", "/t/vinyl/wishlist?user=u1"],
    ["/import?category=magic", "/t/magic/import"],
    ["/import", "/"],
    ["/title/abc", null],
    ["/scan?code=123", null],
    ["/needs", null],
    ["/waiting", null],
    ["/locations", null],
    ["/locations/l1", null],
    ["/bin", null],
    ["/more", null],
    ["/settings", null],
    ["/about", null],
  ])("old address %s leads to %s", (from, to) => {
    expect(ask(from)).toBe(to);
  });
});

describe("a type's address", () => {
  it("an encoded type comes back as it was", () => {
    const path = typePath("odd type/é", "add");
    expect(placed(path)).toEqual({ type: "odd type/é", page: "/add" });
    expect(placed(typePath("vinyl"))).toEqual({ type: "vinyl", page: "/" });
    expect(typePath("vinyl", "", { q: "a b" })).toBe("/t/vinyl?q=a+b");
  });

  it("a type's picker reads back", () => {
    const path = typePath("k", "p/pick", { q: "a" });
    expect(path).toBe("/t/k/p/pick?q=a");
    expect(placed(path.split("?")[0]!)).toEqual({ type: "k", page: "/p/pick" });
  });

  it("a broken encoding is no type", () => {
    expect(placed("/t/%E0%A4%A")).toEqual({ type: null, page: "/t/%E0%A4%A" });
    expect(placed("/t")).toEqual({ type: null, page: "/t" });
    expect(placed("/more")).toEqual({ type: null, page: "/more" });
  });

  it("no page of a type begins with p", () => {
    // Kept free for a type's own pages, later: /t/K/p/...
    for (const address of ["/collection", "/add", "/wishlists", "/import"]) {
      expect(ask(`${address}?category=k`)).not.toMatch(/^\/t\/k\/p(\/|\?|$)/);
    }
  });
});
