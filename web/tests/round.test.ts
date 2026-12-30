// The order titles come in, with a given source of chance.
import { describe, expect, it } from "vitest";

import { appeared, choose, NOTHING, type Memory } from "../src/pick/round";

/** A repeatable source of chance (mulberry32). */
function seeded(seed: number): () => number {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const titles = (count: number, prefix = "t") =>
  Array.from({ length: count }, (_, index) => `${prefix}${index}`);

/** Pick so many times from `ids`, remembering each. */
function picking(random: () => number, memory: Memory = NOTHING) {
  const state = { memory };
  return {
    state,
    take(ids: readonly string[], times: number) {
      return Array.from({ length: times }, () => {
        const found = choose(ids, state.memory, random)!;
        state.memory = appeared(ids, state.memory, found.id);
        return found;
      });
    },
  };
}
const idsOf = (found: { id: string }[]) => found.map((one) => one.id);
const seeds = Array.from({ length: 200 }, (_, index) => index);

describe("picking in rounds", () => {
  it.each([1, 2, 7, 50])("shows everything once before anything twice, with %i", (count) => {
    const ids = titles(count);
    for (const seed of seeds) {
      const found = picking(seeded(seed)).take(ids, count * 3);
      for (let round = 0; round < 3; round++) {
        const these = idsOf(found.slice(round * count, (round + 1) * count));
        expect(new Set(these).size).toBe(count);
      }
      const starts = found.flatMap((one, index) => (one.again ? [index] : []));
      expect(starts).toEqual(count === 1 ? [1, 2] : [count, 2 * count]);
    }
  });

  it("does not open a round with the last of the one before", () => {
    const ids = titles(3);
    for (const seed of seeds) {
      const found = idsOf(picking(seeded(seed)).take(ids, 12));
      found.slice(1).forEach((id, index) => expect(id).not.toBe(found[index]));
    }
  });

  it("gives one match again and again", () => {
    expect(idsOf(picking(seeded(1)).take(["only"], 3))).toEqual(["only", "only", "only"]);
  });

  it("gives nothing when nothing matches", () => {
    expect(choose([], NOTHING, seeded(1))).toBeNull();
  });

  it("forgets nothing when the filters change", () => {
    const jazz = titles(3, "jazz");
    const all = [...jazz, ...titles(4, "rock")];
    for (const seed of seeds) {
      const run = picking(seeded(seed));
      run.take(jazz, 6); // two rounds of jazz alone
      expect(new Set(idsOf(run.take(all, 4)))).toEqual(new Set(titles(4, "rock")));
    }
  });

  it("takes first, in a second round, what has not been shown in it", () => {
    const ids = titles(6);
    for (const seed of seeds) {
      const run = picking(seeded(seed));
      run.take(ids, 6);
      const half = idsOf(run.take(ids, 3));
      const rest = idsOf(run.take(ids, 3));
      expect(new Set([...half, ...rest]).size).toBe(6);
    }
  });

  it("lets a title added in mid-round come in this round, once", () => {
    const ids = titles(5);
    for (const seed of seeds) {
      const run = picking(seeded(seed));
      run.take(ids, 5);
      run.take(ids, 2); // the second round
      const more = [...ids, "new"];
      const found = idsOf(run.take(more, 4));
      expect(found.filter((id) => id === "new")).toHaveLength(1);
      expect(new Set(found).size).toBe(4);
    }
  });

  it("is not harmed by a title deleted meanwhile", () => {
    const run = picking(seeded(3));
    const ids = titles(4);
    const first = idsOf(run.take(ids, 2));
    const left = ids.filter((id) => id !== first[1]);
    const then = idsOf(run.take(left, 2));
    expect(new Set([first[0], ...then]).size).toBe(3);
  });

  it("makes each title as likely as another", () => {
    const ids = titles(5);
    const share = new Map<string, number>();
    for (let step = 0; step < 1000; step++) {
      const { id } = choose(ids, NOTHING, () => step / 1000)!;
      share.set(id, (share.get(id) ?? 0) + 1);
    }
    expect([...share.values()]).toEqual([200, 200, 200, 200, 200]);
    expect(choose(ids, NOTHING, () => 0.9999999)!.id).toBe("t4");
  });
});
