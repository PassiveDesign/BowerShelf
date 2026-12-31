// Each web module covers exactly what the server says its category holds.
import { describe, expect, it } from "vitest";

import { modules } from "../src/categories";
import type { FieldSpec } from "../src/categories/contract";
import described from "./categories.json";
import type { CategoryInfo } from "../src/api/types";

interface Schema {
  type?: string;
  enum?: string[];
  items?: Schema;
  anyOf?: Schema[];
  $ref?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  $defs?: Record<string, Schema>;
}

function shape(property: Schema, root: Schema) {
  const real = property.anyOf?.find((option) => option.type !== "null") ?? property;
  if (real.enum) return { kind: "choice", options: real.enum };
  if (real.type === "integer") return { kind: "int" };
  if (real.type !== "array") return { kind: "text" };
  const items = real.items!;
  if (items.enum) return { kind: "choices", options: items.enum };
  if (!items.$ref) return { kind: "list" };
  const inner = root.$defs![items.$ref.split("/").pop()!]!;
  return { kind: "rows", columns: Object.keys(inner.properties!) };
}

const expected = (schema: Schema) =>
  Object.entries(schema.properties ?? {}).map(([key, property]) => ({
    key,
    required: schema.required?.includes(key) ?? false,
    ...shape(property, schema),
  }));

const actual = (fields: readonly FieldSpec[]) =>
  fields.map((spec) => ({
    key: spec.key,
    required: spec.required ?? false,
    kind: spec.kind,
    ...(spec.options ? { options: spec.options.map((option) => option.value) } : {}),
    ...(spec.columns ? { columns: spec.columns.map((column) => column.key) } : {}),
  }));

describe("category modules", () => {
  it("are the server's categories", () => {
    expect(modules.map((module) => module.key).sort()).toEqual(
      described.map((category) => category.key).sort(),
    );
  });

  it.each(described)("$key matches", (category) => {
    const module = modules.find((item) => item.key === category.key)!;
    expect(module.label).toBe(category.label);
    expect(module.stacks).toBe(category.allows_stacks);
    expect(module.barcodes).toBe(category.barcodes === "product");
    // The form has its own order, so only what there is counts.
    const byKey = <T extends { key: string }>(fields: T[]) =>
      [...fields].sort((a, b) => a.key.localeCompare(b.key));
    expect(byKey(actual(module.titleFields))).toEqual(
      byKey(expected(category.title_schema as unknown as Schema)),
    );
    expect(byKey(actual(module.copyFields))).toEqual(
      byKey(expected(category.copy_schema as unknown as Schema)),
    );
    expect(module.sorts).toEqual(category.sorts.map(({ key, label }) => ({ key, label })));
    expect(module.filters.map(({ key, label }) => ({ key, label }))).toEqual(
      category.filters.map(({ key, label }) => ({ key, label })),
    );
    expect(
      (module.lookups ?? []).map(({ key, label, inputs }) => ({
        key,
        label,
        inputs: inputs.map((input) => input.by),
      })),
    ).toEqual(category.lookups.map(({ key, label, inputs }) => ({ key, label, inputs })));
    for (const filter of category.filters) {
      // A filter that compares numbers offers its own choices: see "a range offers".
      if (filter.match !== "equals") continue;
      const fields = filter.scope === "title" ? module.titleFields : module.copyFields;
      const field = fields.find((spec) => spec.key === filter.path)!;
      const offered = module.filters.find((item) => item.key === filter.key)!.options;
      expect(offered, filter.key).toEqual(field.options);
    }
  });

  it("has the server's picker", () => {
    for (const category of described as unknown as CategoryInfo[]) {
      const module = modules.find((item) => item.key === category.key)!;
      expect(module.picker?.filters ?? null, category.key).toEqual(category.pick?.filters ?? null);
    }
  });

  it("says the server's words for playing and for statuses", () => {
    for (const category of described as unknown as CategoryInfo[]) {
      const module = modules.find((item) => item.key === category.key)!;
      expect(module.plays ?? null, category.key).toEqual(category.plays);
      expect(module.statuses ?? [], category.key).toEqual(category.statuses);
    }
  });

  it("offers ten numbers of players and five lengths of game", () => {
    const module = modules.find((item) => item.key === "board_game")!;
    const offered = (key: string) =>
      module.filters.find((item) => item.key === key)!.options!.map((option) => option.value);
    expect(offered("players")).toEqual(["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]);
    expect(offered("time")).toEqual(["30", "60", "90", "120", "180"]);
  });

  it("shows BoardGameGeek's logo as its terms ask", () => {
    const bgg = modules.flatMap((module) => module.lookups ?? []).find((l) => l.key === "bgg")!;
    expect(bgg.badge).toEqual({
      src: "https://cf.geekdo-images.com/HZy35cmzmmyV9BarSuk6ug__small/img/gbE7sulIurZE_Tx8EQJXnZSKI6w=/fit-in/200x150/filters:strip_icc()/pic7779581.png",
      alt: "Powered by BGG",
      link: "https://boardgamegeek.com/",
    });
  });

  it("credits a source on every lookup", () => {
    for (const lookup of modules.flatMap((module) => module.lookups ?? [])) {
      expect(lookup.credit, lookup.key).toContain(lookup.label);
    }
  });
});
