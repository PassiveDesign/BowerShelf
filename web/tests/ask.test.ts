// One question to the server for one code, and where to add it by hand.
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CategoryInfo, ScanReply } from "../src/api/types";
import { askScan, byHand, forgetAsked } from "../src/scan/ask";

const CODE = "9780261103573";
const reply = (over: Partial<ScanReply> = {}): ScanReply => ({
  code: CODE,
  remembered: [],
  found: [],
  shop: null,
  by_title: [],
  ...over,
});

function server(...replies: (ScanReply | "lost")[]) {
  const asked = vi.fn(async () => {
    const next = replies.length > 1 ? replies.shift()! : replies[0]!;
    if (next === "lost") throw new TypeError("no network");
    return new Response(JSON.stringify(next), { status: 200 });
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

afterEach(() => {
  vi.unstubAllGlobals();
  forgetAsked();
});

describe("asking about a code", () => {
  it("asks once for two draws, and again when told to", async () => {
    const asked = server(reply());
    await Promise.all([askScan(CODE), askScan(CODE)]);
    await askScan(CODE);
    expect(asked).toHaveBeenCalledTimes(1);
    await askScan(CODE, { again: true });
    expect(asked).toHaveBeenCalledTimes(2);
  });

  it("does not keep a failure or a service's trouble", async () => {
    const problem = { code: "lookup_busy", message: "Busy", seconds: 30 };
    const found = {
      lookup: "a",
      label: "A",
      categories: ["vinyl"],
      candidates: [],
      more: false,
      problem,
    };
    const asked = server("lost", reply({ found: [found] }), reply());
    await expect(askScan(CODE)).rejects.toThrow();
    await askScan(CODE);
    await askScan(CODE);
    await askScan(CODE);
    expect(asked).toHaveBeenCalledTimes(3);
  });

  it("adds by hand to the category that claims the prefix", () => {
    const category = (key: string, scans: string[] | null) =>
      ({ key, lookups: [{ key: "a", scans }] }) as unknown as CategoryInfo;
    const categories = [category("magic", null), category("vinyl", ["978"])];
    expect(byHand(CODE, categories)).toBe("vinyl");
    expect(byHand("4006381333931", categories)).toBe("vinyl"); // the first with barcodes
    expect(byHand(CODE, [category("magic", null)])).toBeUndefined();
  });
});
