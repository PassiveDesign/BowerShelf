// Starting up: what opens for each reply to /session, with and without a copy.
import "fake-indexeddb/auto";

import { afterEach, describe, expect, it, vi } from "vitest";

import { setLocal } from "../src/api/client";
import type { CategoryInfo, Change } from "../src/api/types";
import { closeCopy, database, heldAccount, local, saveAccount } from "../src/local/copy";
import { setMeta } from "../src/local/db";
import { download } from "../src/local/feed";
import { link } from "../src/local/link";
import { run } from "../src/local/sync";
import { start } from "../src/session";

vi.mock("../src/local/reader", () => ({ keepReader: vi.fn(async () => true) }));

const user = { id: "u1", username: "first", display_name: "First", is_admin: true, version: 1 };
const account = {
  user,
  categories: [],
  settings: { version: "0", currency: "AUD", photo_max_bytes: 1 },
};

afterEach(async () => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setLocal(null);
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
  link.reset();
});

async function held() {
  const db = (await database())!;
  const change: Change = {
    seq: 1,
    type: "user",
    id: user.id,
    op: "upsert",
    version: 1,
    data: user,
  };
  await download(
    db,
    async () => ({ changes: [change], next: "a:1", has_more: false, remaining: 0 }),
    user.id,
  );
  await saveAccount(account);
}

type Session = 200 | 401 | "nothing";

function server(session: Session, needed = false) {
  setLocal(local);
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  const asked: string[] = [];
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    asked.push(url);
    if (session === "nothing") {
      // Never answers; gives up when told to.
      return new Promise((_, reject) => {
        if (!init.signal) reject(new TypeError("no network"));
        init.signal?.addEventListener("abort", () => reject(new TypeError("aborted")));
      });
    }
    if (url.endsWith("/setup")) return Promise.resolve(json({ needed }));
    if (session === 401) {
      return Promise.resolve(
        json({ detail: { code: "not_signed_in", message: "Sign in first" } }, 401),
      );
    }
    if (url.endsWith("/session")) return Promise.resolve(json({ user, csrf_token: "c" }));
    if (url.endsWith("/settings")) return Promise.resolve(json(account.settings));
    return Promise.resolve(json([]));
  });
  return asked;
}

describe("starting", () => {
  it.each([false, true])("200 signs in, online (copy held: %s)", async (copy) => {
    if (copy) await held();
    server(200);
    expect(await start()).toMatchObject({ at: "signed-in", user, users: [] });
    expect(link.get().state).toBe("online");
  });

  it("401 with a copy opens it, expired", async () => {
    await held();
    server(401);
    expect(await start()).toMatchObject({ at: "signed-in", user, users: [user] });
    expect(link.get().state).toBe("expired");
  });

  it.each([
    [false, "signed-out"],
    [true, "setup"],
  ])("401 without a copy asks who (setup needed: %s)", async (needed, at) => {
    server(401, needed);
    expect(await start()).toEqual({ at });
  });

  it("no answer with a copy opens it, offline, after 2.5 s at most", async () => {
    await held();
    server("nothing");
    const began = Date.now();
    expect(await start()).toMatchObject({ at: "signed-in", user, users: [user] });
    expect(Date.now() - began).toBeGreaterThanOrEqual(2400);
    expect(Date.now() - began).toBeLessThan(4500);
    expect(link.get().state).toBe("offline");
  });

  it("does not wait at all when the phone says it has no network", async () => {
    await held();
    const asked = server("nothing");
    vi.stubGlobal("navigator", { onLine: false });
    expect(await start()).toMatchObject({ at: "signed-in" });
    expect(asked).toEqual([]);
  });

  /** Starting with a server that never answers, and no copy to open instead. */
  async function unanswered() {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const asked = server("nothing");
    const pending = start();
    await vi.waitFor(() => expect(asked).toHaveLength(1));
    await vi.advanceTimersByTimeAsync(10_000);
    return pending;
  }

  it("no answer without a copy says so, after 10 s", async () => {
    expect(await unanswered()).toMatchObject({ at: "failed", offline: true });
    expect(link.get().state).toBe("offline");
  });

  it("an account without a complete copy does not count", async () => {
    await setMeta((await database())!, "account", account);
    expect(await unanswered()).toMatchObject({ at: "failed" });
  });

  it("asks nothing without a copy either when the phone has no network", async () => {
    const asked = server("nothing");
    vi.stubGlobal("navigator", { onLine: false });
    expect(await start()).toMatchObject({ at: "failed", offline: true });
    expect(asked).toEqual([]);
  });
});

it("a copy that holds the old label shows the new one after a sync", async () => {
  await held();
  const labelled = (label: string) => [{ key: "magic", label } as CategoryInfo];
  await saveAccount({ ...account, categories: labelled("Magic cards") });
  const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
  vi.stubGlobal("fetch", async (url: string) => {
    const path = url.replace("/api/v1", "").split("?")[0]!;
    if (path === "/session") return json({ user, csrf_token: "c" });
    if (path === "/sync") return json({ changes: [], next: "a:1", has_more: false, remaining: 0 });
    if (path === "/categories") return json(labelled("MTG"));
    return json(path === "/settings" ? account.settings : {});
  });
  await run();
  expect((await heldAccount())!.categories.map((category) => category.label)).toEqual(["MTG"]);
});
