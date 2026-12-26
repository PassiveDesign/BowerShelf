import { describe, expect, it } from "vitest";

import { formatMoney, moneyInput, parseMoney } from "../src/forms/money";

describe("money", () => {
  it.each([
    ["", null],
    ["  ", null],
    ["12", 1200],
    ["12.5", 1250],
    ["12.05", 1205],
    [".5", 50],
    ["0.29", 29],
    ["1.", 100],
    ["99999999999.99", 9999999999999],
  ])("reads %j", (typed, cents) => {
    expect(parseMoney(typed)).toBe(cents);
  });

  it.each(["x", "1,5", "-1", "1.005", ".", "1e3"])("refuses %j", (typed) => {
    expect(parseMoney(typed)).toBeUndefined();
  });

  it("writes cents back exactly", () => {
    expect(moneyInput(null)).toBe("");
    expect(moneyInput(5)).toBe("0.05");
    expect(moneyInput(1250)).toBe("12.50");
    expect(formatMoney(1250, "AUD")).toContain("12.50");
    expect(formatMoney(1250, null)).toBe("12.50");
  });
});
