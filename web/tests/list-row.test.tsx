// A list row says my rating and my status before whose the title is.
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { ListItem } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { ListRow } from "../src/parts/ListRow";

const item = (ratings: object[], statuses: object[]) =>
  ({
    id: "t",
    name: "Quest One",
    category: "video_game",
    year: null,
    details: {},
    summary: {
      owners: ["shared"],
      quantity: 1,
      wanted_by: [],
      cover: null,
      lowest_price: null,
      ratings,
      statuses,
    },
  }) as unknown as ListItem;

const draw = (ratings: object[], statuses: object[]) =>
  renderToString(
    createElement(ListRow, {
      item: item(ratings, statuses),
      module: moduleFor("video_game"),
      label: "Video games",
      users: [],
      me: "u1",
    }),
  ).replace(/<!-- -->/g, "");

describe("a list row", () => {
  it("says my rating and status first, in words too", () => {
    const row = draw([{ user_id: "u1", half_stars: 7 }], [{ user_id: "u1", status: "finished" }]);
    expect(row).toContain("star-shape");
    expect(row).toContain("3½");
    expect(row).toContain("My rating 3 and a half stars");
    expect(row).toContain("My status </span>Finished · Shared");
  });

  it("says nothing of the other person's", () => {
    const row = draw([{ user_id: "u2", half_stars: 10 }], [{ user_id: "u2", status: "active" }]);
    expect(row).not.toContain("star-shape");
    expect(row).not.toContain("Active");
  });
});
