// Players and time, on the phone's copy: the same cases as the server's (tests/test_board_game.py).
import { describe, expect, it } from "vitest";

import type { CategoryInfo, Settings, User } from "../src/api/types";
import { answer } from "../src/local/answers";
import { snapshot } from "../src/local/snapshot";
import cases from "./board-game-cases.json";
import described from "./categories.json";

const categories = described as unknown as CategoryInfo[];
const user = { id: "u1", display_name: "First" } as User;
const account = { user, categories, settings: { currency: "AUD" } as Settings };

/** A copy with one game of these details. */
function holding(details: object) {
  const at = "2026-01-01T12:00:00Z";
  const made = { version: 1, created_at: at, updated_at: at, deleted_at: null };
  const title = { id: "t", category: "board_game", name: "Tableau One", year: null, barcodes: [] };
  const copy = { id: "c", title_id: "t", owner: "shared", location_id: null, details: {} };
  return snapshot(
    [
      {
        generation: 1,
        type: "title",
        id: "t",
        first: 1,
        version: 1,
        data: { ...made, ...title, details },
      },
      { generation: 1, type: "copy", id: "c", first: 2, version: 1, data: { ...made, ...copy } },
    ],
    [],
    "AUD",
  );
}

const ask = (details: object, filter: string) =>
  answer(`/titles?category=board_game&filter=${filter}`, holding(details), account) as {
    total: number;
  };

describe("players and time on the phone's copy", () => {
  it.each(cases.map((one) => [`${one.filter} ${one.value} ${JSON.stringify(one.details)}`, one]))(
    "%s",
    (_, one) => {
      const found = ask(one.details, `${one.filter}:${one.value}`).total;
      expect(found).toBe(one.fits === true ? 1 : 0);
    },
  );

  it.each(cases.map((one) => [`${one.filter} ${one.value} ${JSON.stringify(one.details)}`, one]))(
    "picks the same: %s",
    (_, one) => {
      const path = `/pick/titles?category=board_game&filter=${one.filter}:${one.value}`;
      const found = answer(path, holding(one.details), account);
      expect(found).toEqual({
        ids: one.fits === true ? ["t"] : [],
        last_played: one.fits === true ? [null] : [],
        skipped: one.fits === null ? 1 : 0,
        left_out: 0,
      });
    },
  );

  it.each(["0", "2.5", "two", "", "1234567"])("refuses “%s” as a number", (value) => {
    expect(() => ask({}, `players:${value}`)).toThrow("needs a whole number");
  });
});
