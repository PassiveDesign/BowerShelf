// Adding: one path, the same IDs however often it is tried (hard problem 4).
import "fake-indexeddb/auto";

import { afterEach, describe, expect, it, vi } from "vitest";

import { moduleFor } from "../src/categories";
import { add, offlineErrors } from "../src/local/add";
import { closeCopy, database, saveAccount } from "../src/local/copy";
import { download } from "../src/local/feed";
import { link } from "../src/local/link";
import { queued, type NewEntry } from "../src/local/queue";
import { run, syncStatus } from "../src/local/sync";

const user = { id: "u1", username: "first", display_name: "First", is_admin: true, version: 1 };
const entry: NewEntry = {
  id: "t1",
  type: "title",
  data: { name: "Album", copies: [{ id: "c1" }] },
  user_id: user.id,
  label: "Album",
};

afterEach(async () => {
  vi.unstubAllGlobals();
  await closeCopy();
  indexedDB.deleteDatabase("bowershelf");
  link.reset();
  syncStatus.reset();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const change = { seq: 1, type: "user", id: user.id, op: "upsert", version: 1, data: user };
const page = { changes: [change], next: "a:1", has_more: false, remaining: 0 };

async function held() {
  const db = (await database())!;
  await download(db, async () => page, user.id);
  await saveAccount({
    user,
    categories: [],
    settings: { version: "0", currency: "AUD", photo_max_bytes: 1 },
  });
}

type Answer = "added" | "already" | "refused" | "failed" | "lost" | "no session";

/** A server whose additions route answers as told. Returns the bodies it was sent. */
function server(answer: Answer) {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    // A reply that is lost here is lost because the server has gone.
    if (url.endsWith("/api/health")) {
      if (answer === "lost") throw new TypeError("no network");
      return json({ status: "ok" });
    }
    if (url.endsWith("/session")) return json({ user, csrf_token: "c" });
    if (url.includes("/sync?")) return json(page);
    if (!url.endsWith("/sync/additions")) return json({ currency: "AUD" });
    const body = JSON.parse(String(init!.body)) as { entries: { id: string }[] };
    sent.push(body);
    if (answer === "lost") throw new TypeError("no network");
    if (answer === "no session") {
      return json({ detail: { code: "not_signed_in", message: "Sign in first" } }, 401);
    }
    const refusal = answer === "refused" ? { code: "bad_barcode", message: "Wrong digit" } : {};
    return json({
      results: body.entries.map(({ id }) => ({ id, status: answer, errors: [], ...refusal })),
    });
  });
  return sent;
}

const kept = async () => (await queued((await database())!)).map((e) => `${e.id}:${e.state}`);

describe("adding", () => {
  it("queues a matrix code as typed, with no connection", async () => {
    await held();
    server("lost");
    const data = {
      name: "Album",
      copies: [{ id: "c1", owner: "shared", details: { matrix_runout: "INV-1001-A" } }],
    };
    expect(await add({ ...entry, data })).not.toBe("added");
    expect((await queued((await database())!))[0]!.data).toEqual(data);
  });

  it.each(["added", "already"] as const)("is done when the server says %s", async (answer) => {
    const sent = server(answer);
    expect(await add(entry)).toBe("added");
    expect(sent).toEqual([
      { user_id: user.id, entries: [{ type: "title", id: "t1", data: entry.data }] },
    ]);
    expect(await kept()).toEqual([]);
  });

  it("reports a refusal like any other, and queues nothing", async () => {
    server("refused");
    await expect(add(entry)).rejects.toMatchObject({ code: "bad_barcode", status: 422 });
    server("failed");
    await expect(add(entry)).rejects.toMatchObject({ code: "failed" });
    expect(await kept()).toEqual([]);
  });

  it("queues the same entry when the reply is lost, and sends the same ids", async () => {
    await held();
    const first = server("lost");
    expect(await add(entry)).toBe("waiting");
    expect(link.get().state).toBe("offline");
    expect(await kept()).toEqual(["t1:waiting"]);
    const again = server("already");
    await run();
    expect(again).toEqual(first);
    expect(await kept()).toEqual([]);
  });

  it("says why when a queued title is refused again, and keeps it", async () => {
    await held();
    server("refused");
    link.set("offline");
    await add(entry);
    link.set("online");
    await expect(add(entry)).rejects.toMatchObject({ code: "bad_barcode", status: 422 });
    expect(await kept()).toEqual(["t1:refused"]);
  });

  it("queues when only that reply is missing, and sends it again at once", async () => {
    await held();
    let lose = true;
    const sent = server("added");
    const answers = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url.endsWith("/sync/additions") && lose) {
        lose = false;
        throw new TypeError("reset");
      }
      return answers(url, init);
    });
    expect(await add(entry)).toBe("added");
    expect(sent).toHaveLength(1);
    expect(link.get().state).toBe("online");
  });

  it("queues when the session has ended and there is a copy", async () => {
    await held();
    server("no session");
    expect(await add(entry)).toBe("waiting");
    expect(link.get().state).toBe("expired");
  });

  it("fails when the session has ended and there is no copy", async () => {
    server("no session");
    await expect(add(entry)).rejects.toMatchObject({ status: 401 });
    expect(await kept()).toEqual([]);
  });

  it("does not ask the server when it is out of reach", async () => {
    link.set("offline");
    const sent = server("added");
    expect(await add(entry)).toBe("waiting");
    expect(sent).toEqual([]);
  });

  it("queues behind a title that is itself queued, and sends both in order", async () => {
    link.set("offline");
    server("added");
    await add(entry);
    link.set("online");
    const sent = server("added");
    const copy = { id: "c2", type: "copy" as const, data: { title_id: "t1" } };
    expect(await add({ ...copy, user_id: user.id, label: "Album" })).toBe("added");
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ entries: [{ id: "t1" }, { id: "c2" }] });
  });

  it("checks what it can before queueing", () => {
    const module = moduleFor("vinyl")!;
    const title = { name: "", year: "soon", barcodes: ["123"], details: {} };
    const errors = offlineErrors(module, title, null, { link: "ftp://example.test" });
    expect(errors.map((error) => error.field)).toEqual(["name", "year", "barcodes", "link"]);
    const good = { name: "A", year: 1999, barcodes: ["96385074"], details: {} };
    expect(offlineErrors(module, good, { details: {} }, null)).toEqual([]);
    expect(offlineErrors(module, good, null, { link: "https://example.test/a" })).toEqual([]);
  });
});
