// Keeping the bundled reader, with pretend caches and a pretend server.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { keepReader, READER } from "../src/local/reader";
import { nativeDetector } from "../src/scan/detector";

vi.mock("../src/scan/bundled", () => ({ READER_FILES: ["/assets/reader.js", "/assets/reader.wasm"] }));
vi.mock("../src/scan/detector", () => ({ nativeDetector: vi.fn() }));

let held: Map<string, Response>;
let fetched: string[];
let answer: (path: string) => Response;
let full: boolean;

const file = () => new Response("bytes", { headers: { "content-type": "application/wasm" } });

beforeEach(() => {
  held = new Map();
  fetched = [];
  full = false;
  answer = file;
  vi.mocked(nativeDetector).mockReset().mockResolvedValue(null);
  vi.stubGlobal("caches", {
    open: async (name: string) => {
      expect(name).toBe(READER);
      return {
        match: async (key: string) => held.get(key),
        put: async (key: string, response: Response) => {
          if (full) throw new DOMException("full", "QuotaExceededError");
          held.set(key, response);
        },
      };
    },
  });
  vi.stubGlobal("fetch", async (path: string) => {
    fetched.push(path);
    return answer(path);
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("keeping the reader", () => {
  it("fetches nothing where the browser has its own reader", async () => {
    vi.mocked(nativeDetector).mockResolvedValue({ detect: async () => [] });
    expect(await keepReader()).toBe(true);
    expect(fetched).toEqual([]);
  });

  it("stores both files and does not fetch them again", async () => {
    expect(await keepReader()).toBe(true);
    expect([...held.keys()]).toEqual(["/assets/reader.js", "/assets/reader.wasm"]);
    expect(await keepReader()).toBe(true);
    expect(fetched).toHaveLength(2);
  });

  it("says so when a file fails, is a page, or does not fit, and tries again", async () => {
    for (const bad of [
      () => new Response("no", { status: 404 }),
      () => new Response("<html>", { headers: { "content-type": "text/html; charset=utf-8" } }),
      () => {
        throw new TypeError("offline");
      },
    ]) {
      answer = bad;
      expect(await keepReader()).toBe(false);
      expect(held.size).toBe(0);
    }
    answer = file;
    full = true;
    expect(await keepReader()).toBe(false);
    full = false;
    expect(await keepReader()).toBe(true);
    expect(held.size).toBe(2);
  });

  it("does nothing without a cache", async () => {
    vi.stubGlobal("caches", undefined);
    expect(await keepReader()).toBe(true);
    expect(fetched).toEqual([]);
  });
});
