// @vitest-environment jsdom
// A digital copy has no completeness, condition or location, and none is sent.
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Copy } from "../src/api/types";
import { moduleFor } from "../src/categories";
import { CopyFields } from "../src/forms/CopyFields";
import { copyDraft, copyValues } from "../src/forms/drafts";
import { drawing } from "./drawn";

vi.mock("../src/session", () => ({
  useSession: () => ({ users: [], locations: [{ id: "l1", name: "Shelf" }] }),
}));

const module = moduleFor("video_game")!;
const boxed = {
  owner: "shared",
  quantity: 1,
  location_id: "l1",
  details: { completeness: "boxed", condition: "good" },
} as unknown as Copy;

let page: ReturnType<typeof drawing>;
beforeEach(() => {
  page = drawing();
});
afterEach(() => page.done());

const labels = async (digital: string) => {
  const draft = copyDraft(module, "shared", "AUD", boxed);
  draft.details = { ...draft.details, digital };
  const props = { module, draft, onChange: () => {}, errors: [] };
  await page.draw(createElement(CopyFields, props));
  return [...page.box.querySelectorAll("label")].map((one) => one.textContent);
};

describe("a digital copy", () => {
  it("asks for no completeness, condition or location", async () => {
    const asked = (await labels("steam")).join("|");
    expect(asked).toContain("Digital from");
    for (const word of ["Completeness", "Condition", "Location"]) {
      expect(asked).not.toContain(word);
    }
  });

  it("is asked for all of them when it is not one", async () => {
    const asked = (await labels("")).join("|");
    for (const word of ["Completeness", "Condition", "Location"]) {
      expect(asked).toContain(word);
    }
  });

  it("sends none of them, whatever the form held before", () => {
    const draft = copyDraft(module, "shared", "AUD", boxed);
    draft.details = { ...draft.details, digital: "gog" };
    expect(copyValues(module, draft)).toMatchObject({
      location_id: null,
      details: { digital: "gog", completeness: null, condition: null },
    });
  });

  it("says where it is", () => {
    expect(module.where!({ details: { digital: "steam" } })).toBe("Digital, from Steam");
    expect(module.where!({ details: {} })).toBe("");
  });
});
