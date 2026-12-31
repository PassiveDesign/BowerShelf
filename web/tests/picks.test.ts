// What the picker remembers on a device.
import "fake-indexeddb/auto";

import { afterEach, describe, expect, it, vi } from "vitest";

import { closeCopy, database, forget, saveAccount } from "../src/local/copy";
import type { Account } from "../src/local/db";
import { recall, remember } from "../src/pick/memory";
import { appeared, NOTHING, type Memory } from "../src/pick/round";

const account = (id: string) => ({ user: { id }, categories: [], settings: {} }) as unknown as Account;
const add = (id: string) => (now: Memory) => appeared([id], now, id);

async function signIn(id: string): Promise<void> {
  await saveAccount(account(id));
}

afterEach(async () => {
  vi.unstubAllGlobals();
  await forget();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
});

describe("what has been shown", () => {
  it("survives closing the database", async () => {
    await signIn("u1");
    await remember("u1", "vinyl", add("a"));
    await closeCopy();
    expect(await recall("u1", "vinyl")).toEqual({ shown: { a: 1 }, last: "a", since: ["a"] });
  });

  it("is kept apart for two accounts on one device, and for two types", async () => {
    await signIn("u1");
    await remember("u1", "vinyl", add("a"));
    await remember("u1", "cd", add("c"));
    await signIn("u2");
    expect(await recall("u2", "vinyl")).toEqual(NOTHING);
    await remember("u2", "vinyl", add("b"));
    expect((await recall("u1", "vinyl")).last).toBe("a");
    expect((await recall("u2", "vinyl")).last).toBe("b");
    expect((await recall("u1", "cd")).last).toBe("c");
  });

  it("goes on signing out", async () => {
    await signIn("u1");
    await remember("u1", "vinyl", add("a"));
    await forget();
    await signIn("u1");
    expect(await recall("u1", "vinyl")).toEqual(NOTHING);
  });

  it("takes nothing from a pick still on its way after signing out", async () => {
    await signIn("u1");
    await forget();
    await remember("u1", "vinyl", add("a"));
    expect(await recall("u1", "vinyl")).toEqual(NOTHING);
    const db = (await database())!;
    expect(await db.getAllKeys("meta")).toEqual([]);
  });

  it("loses neither of two picks made at once, as two tabs may", async () => {
    await signIn("u1");
    await Promise.all([remember("u1", "vinyl", add("a")), remember("u1", "vinyl", add("b"))]);
    expect(Object.keys((await recall("u1", "vinyl")).shown).sort()).toEqual(["a", "b"]);
  });

  it("leaves the database at version 1", async () => {
    await signIn("u1");
    await remember("u1", "vinyl", add("a"));
    expect((await database())!.version).toBe(1);
  });

  it("works without IndexedDB, until signing out", async () => {
    await closeCopy();
    vi.stubGlobal("indexedDB", undefined);
    await remember("u1", "vinyl", add("a"));
    expect((await recall("u1", "vinyl")).last).toBe("a");
    await forget();
    expect(await recall("u1", "vinyl")).toEqual(NOTHING);
    await closeCopy();
  });
});
