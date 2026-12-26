// The phone's barcode rules are the server's (tests/test_barcodes.py), plus UPC-E.
import { describe, expect, it } from "vitest";

import { expandUpcE, fromScan, fromTyped, normalise } from "../src/scan/barcode";

/** An independent GS1 helper: pad to 17 digits, then weight from the left. */
function withCheck(body: string): string {
  const total = [...body.padStart(17, "0")].reduce(
    (sum, digit, place) => sum + Number(digit) * (place % 2 ? 1 : 3),
    0,
  );
  return body + String((10 - (total % 10)) % 10);
}

const EAN13 = withCheck("500123456789");
const UPCA = withCheck("03600029145");
const EAN8 = withCheck("9638507");

describe("barcodes", () => {
  it("keeps valid codes, with UPC-A as its EAN-13", () => {
    expect(normalise(EAN13)).toBe(EAN13);
    expect(normalise(EAN8)).toBe(EAN8);
    expect(normalise(UPCA)).toBe(`0${UPCA}`);
    expect(normalise(`0${UPCA}`)).toBe(normalise(UPCA));
    expect(normalise(` ${EAN13[0]}-${EAN13.slice(1, 7)} ${EAN13.slice(7)} `)).toBe(EAN13);
  });

  it("refuses every single digit error", () => {
    for (const code of [EAN13, UPCA, EAN8]) {
      for (let place = 0; place < code.length; place++) {
        for (const other of "0123456789".replace(code[place]!, "")) {
          const wrong = code.slice(0, place) + other + code.slice(place + 1);
          expect(() => normalise(wrong)).toThrow("check digit");
        }
      }
    }
  });

  it("refuses a wrong length and anything but ASCII digits", () => {
    for (const length of [0, 1, 7, 9, 11, 14]) {
      expect(() => normalise("0".repeat(length))).toThrow();
    }
    const stem = EAN8.slice(0, -1);
    for (const raw of [`${stem}\u0661`, "\uff10".repeat(8), `${stem}\u00b2`, `${EAN8}\n`, "abcdefgh"]) {
      expect(() => normalise(raw)).toThrow("digits 0 to 9");
    }
  });

  it("expands UPC-E", () => {
    expect(expandUpcE("06543217")).toBe("065100004327");
    expect(expandUpcE("04252614")).toBe("042100005264");
    expect(fromScan("upc_e", "06543217")).toBe("0065100004327");
    expect(fromScan("upc_e", "04252614")).toBe("0042100005264");
    // Some readers report the long form under the short format's name.
    expect(fromScan("upc_e", "042100005264")).toBe("0042100005264");
    expect(fromTyped("04252614")).toBe("0042100005264");
    expect(fromTyped(EAN8)).toBe(EAN8);
    expect(fromScan("ean_13", "1234567890123")).toBeNull();
    expect(() => fromTyped("12345678")).toThrow("check digit");
  });
});
