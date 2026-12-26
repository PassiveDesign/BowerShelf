// A vendor's draft beside what a form or a title holds. Nothing typed is replaced unseen.
import type { Draft } from "../api/types";
import type { CategoryModule, FieldSpec } from "../categories/contract";
import type { TitleDraft } from "./drafts";
import { same, toInput, type Values } from "./model";

export interface Difference {
  field: string; // "name", "year", "barcodes" or "details.<key>"
  yours: unknown;
  theirs: unknown;
  empty: boolean; // yours holds nothing, so nothing would be lost
}

export interface Held {
  name: string;
  year: unknown;
  barcodes: string[];
  details: Values;
}

const nothing = (value: unknown) =>
  value === undefined ||
  value === null ||
  value === "" ||
  (Array.isArray(value) && value.length === 0);

/** A UPC-A is the EAN-13 with a leading zero. */
const code = (typed: string) => {
  const digits = typed.replace(/-/g, "");
  return digits.length === 12 ? `0${digits}` : digits;
};

/** Every field the vendor has something for and that differs from yours. */
export function differences(module: CategoryModule, yours: Held, theirs: Draft): Difference[] {
  const found: Difference[] = [];
  const compare = (field: string, mine: unknown, other: unknown) => {
    if (nothing(other) || same(mine, other)) return;
    found.push({ field, yours: mine, theirs: other, empty: nothing(mine) });
  };
  compare("name", yours.name, theirs.name);
  compare("year", yours.year, theirs.year);
  if (module.barcodes) {
    const held = new Set(yours.barcodes.map(code));
    const added = theirs.barcodes.filter((item) => !held.has(code(item)));
    // Offered as both sets together: a title may have many barcodes.
    if (added.length) compare("barcodes", yours.barcodes, [...yours.barcodes, ...added]);
  }
  for (const spec of module.titleFields) {
    compare(`details.${spec.key}`, yours.details[spec.key], theirs.details[spec.key]);
  }
  return found;
}

/** The form with the chosen values put in. */
export function applied(
  module: CategoryModule,
  form: TitleDraft,
  chosen: readonly Difference[],
): TitleDraft {
  const next = { ...form, details: { ...form.details } };
  for (const { field, theirs } of chosen) {
    if (field === "name") next.name = String(theirs);
    else if (field === "year") next.year = String(theirs);
    else if (field === "barcodes") next.barcodes = (theirs as string[]).join(" ");
    else {
      const key = field.slice("details.".length);
      const spec = module.titleFields.find((item) => item.key === key) as FieldSpec;
      next.details[key] = toInput(spec, theirs);
    }
  }
  return next;
}

/** The chosen values as a save sends them. */
export function changesFrom(chosen: readonly Difference[]): Values {
  const found: Values = {};
  const details: Values = {};
  for (const { field, theirs } of chosen) {
    if (field.startsWith("details.")) details[field.slice("details.".length)] = theirs;
    else found[field] = theirs;
  }
  return Object.keys(details).length ? { ...found, details } : found;
}
