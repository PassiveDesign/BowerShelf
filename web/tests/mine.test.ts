// Sorting and filtering by last played, rating and status, on the phone's copy. The cases are
// those `tests/test_mine.py` asks of the server: both give the same answers (requirement 17).
import { describe, expect, it } from "vitest";

import type { CategoryInfo, Settings, User } from "../src/api/types";
import { answer } from "../src/local/answers";
import type { Stored } from "../src/local/db";
import { snapshot } from "../src/local/snapshot";
import cases from "./mine-cases.json";
import described from "./categories.json";

interface Event {
  play?: string;
  on?: string;
  by?: string[];
  rate?: string;
  status?: string;
  who?: string;
  half_stars?: number | null;
  value?: string | null;
  playtime?: string;
  minutes?: number;
  grew?: boolean;
}

const minute = (number: number) => new Date(Date.UTC(2026, 0, 1, 12, number)).toISOString();

/** The records the feed would hold once the cases' events have happened. */
function records(): Stored[] {
  const found = new Map<string, Stored>();
  const keep = (type: string, id: string, data: Record<string, unknown>) => {
    const before = found.get(`${type}:${id}`);
    found.set(`${type}:${id}`, {
      generation: 1,
      type,
      id,
      first: before?.first ?? found.size + 1,
      version: 1,
      data: { id, deleted_at: null, version: 1, created_at: minute(0), updated_at: minute(0), ...data },
    });
  };
  const ids = new Map(cases.titles.map((title) => [title.key, title.id]));
  for (const person of cases.people) keep("user", person, { username: person });
  for (const title of cases.titles) {
    keep("title", title.id, {
      category: title.category,
      name: title.name,
      year: null,
      barcodes: [],
      details: title.details,
      cover_photo_id: null,
    });
    if (title.wanted) {
      keep("wishlist", `w-${title.key}`, { title_id: title.id, user_id: "first", priority: 2 });
    } else {
      keep("copy", `c-${title.key}`, {
        title_id: title.id,
        owner: "shared",
        location_id: null,
        quantity: 1,
        price_cents: null,
        details: {},
      });
    }
  }
  (cases.events as Event[]).forEach((event, number) => {
    const at = minute(number + 1);
    if (event.playtime) {
      keep("playtime", `t-${event.playtime}-${event.who}`, {
        title_id: ids.get(event.playtime),
        user_id: event.who,
        source: "steam",
        ref: "10",
        minutes: event.minutes,
        last_played_on: event.on,
        grew_at: event.grew ? at : null,
      });
    } else if (event.play) {
      const body = { title_id: ids.get(event.play), played_on: event.on, user_ids: event.by };
      keep("play", `p-${number}`, { ...body, created_at: at });
    } else if (event.rate) {
      keep("rating", `r-${event.rate}-${event.who}`, {
        title_id: ids.get(event.rate),
        user_id: event.who,
        half_stars: event.half_stars,
      });
    } else {
      keep("status", `s-${event.status}-${event.who}`, {
        title_id: ids.get(event.status!),
        user_id: event.who,
        status: event.value,
        set_at: at,
      });
    }
  });
  return [...found.values()];
}

const held = snapshot(records());
const categories = described as unknown as CategoryInfo[];
const settings = { currency: "AUD" } as unknown as Settings;
const keys = new Map(cases.titles.map((title) => [title.id, title.key]));
const as = (id: string) => ({ user: { id } as User, categories, settings });

interface Reply {
  ids?: string[];
  items?: { id: string }[];
  again?: string[];
  last_played?: (string | null)[];
}

interface Question {
  as: string;
  path: string;
  ids: string[];
  again?: string[];
  last?: (string | null)[];
}

describe("the shared cases", () => {
  it.each((cases.questions as Question[]).map((one) => [`${one.as} ${one.path}`, one] as const))(
    "%s",
    (_, question) => {
      const reply = answer(question.path, held, as(question.as)) as Reply;
      const found = reply.ids ?? reply.items!.map((item) => item.id);
      expect(found.map((id) => keys.get(id))).toEqual(question.ids);
      if (question.again) expect(reply.again!.map((id) => keys.get(id))).toEqual(question.again);
      if (question.last) expect(reply.last_played).toEqual(question.last);
    },
  );

  it("refuses what the server refuses", () => {
    const ask = (path: string) => () => answer(path, held, as("first"));
    expect(ask("/titles?play_status=none")).toThrow("needs a type");
    expect(ask("/titles?category=vinyl&play_status=none")).toThrow("no such status");
    expect(ask("/titles?category=video_game&play_status=paused")).toThrow("no such status");
    expect(ask("/titles?sort=last_played")).toThrow("no such sort");
    expect(ask("/titles?category=magic&sort=last_played")).toThrow("no such sort");
    expect(ask("/titles?rated=11")).toThrow("1 to 10");
    expect(ask("/unsorted?category=vinyl")).toThrow("no statuses");
  });

  it("asks to connect once when the kept account says nothing of plays", () => {
    const old = categories.map(({ plays: _, statuses: __, ...category }) => category);
    const account = { ...as("first"), categories: old as CategoryInfo[] };
    for (const path of [
      "/titles?category=video_game&sort=last_played",
      "/titles?category=video_game&play_status=none",
      "/unsorted?category=video_game",
    ]) {
      expect(() => answer(path, held, account), path).toThrow("Connect once");
    }
  });
});
