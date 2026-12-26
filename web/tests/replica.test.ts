// The offline copy gives the server's own answers. `replica.json` is made by
// tests/replica.py from the real server, and tests/test_replica.py keeps it current.
import "fake-indexeddb/auto";

import { beforeAll, describe, expect, it } from "vitest";

import type { CategoryInfo, Change, Settings, User } from "../src/api/types";
import { answer } from "../src/local/answers";
import { currentRecords, open } from "../src/local/db";
import { download } from "../src/local/feed";
import { snapshot, type Snapshot } from "../src/local/snapshot";
import recorded from "./replica.json";

const people = recorded.people as User[];
const categories = recorded.categories as unknown as CategoryInfo[];
const settings = recorded.settings as Settings;
const changes = recorded.changes as unknown as Change[];

const PAGE = 7;
let held: Snapshot;

beforeAll(async () => {
  const db = (await open("replica"))!;
  await download(
    db,
    async (since) => {
      const from = Number(since.split(":")[1] ?? 0);
      const after = changes.filter((change) => change.seq > from);
      const page = after.slice(0, PAGE);
      return {
        changes: page,
        next: `a:${page.at(-1)?.seq ?? from}`,
        has_more: after.length > PAGE,
        remaining: after.length - page.length,
      };
    },
    people[0]!.id,
  );
  held = snapshot((await currentRecords(db))!);
});

describe("answers from the local copy", () => {
  it.each(recorded.replies.map((reply) => [reply.path, reply] as const))("%s", (path, reply) => {
    const user = people.find((person) => person.id === reply.as)!;
    const account = { user, categories, settings };
    expect(answer(path, held, account)).toEqual(reply.reply);
  });

  it("leaves to the server what only it can answer", () => {
    const account = { user: people[0]!, categories, settings };
    for (const path of ["/bin?limit=50&offset=0", "/lookups", "/session", "/history/title/x"]) {
      expect(answer(path, held, account)).toBeUndefined();
    }
    expect(answer("/settings", held, account)).toEqual(settings);
    expect(answer("/categories", held, account)).toEqual(categories);
    expect(answer("/titles/x/live-image", held, account)).toBeNull();
    expect(() => answer("/titles/x", held, account)).toThrow("no such title");
  });
});
