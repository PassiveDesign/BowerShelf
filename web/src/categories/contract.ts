// The web half of a category: one folder with a default export of this shape.
import type { ComponentType } from "react";

export type Details = Record<string, unknown>;
export type FieldKind = "text" | "int" | "choice" | "choices" | "list" | "rows";

export interface Option {
  value: string;
  label: string;
}

export interface FieldSpec {
  key: string;
  label: string;
  kind: FieldKind;
  required?: boolean;
  options?: readonly Option[];
  columns?: readonly { key: string; label: string }[]; // for "rows"
  hint?: string;
}

export interface TitleLike {
  name: string;
  year: number | null;
  details: Details;
}

export interface CopyLike {
  details: Details;
}

/** A vendor's logo, where its terms ask for one. */
export interface Badge {
  src: string;
  alt: string;
  link: string;
}

export interface LookupModule {
  badge?: Badge;
  key: string;
  label: string;
  credit: string; // the words to show beside the vendor's data
  coverCredit?: string; // the words to show when the stored cover is this vendor's
  inputs: readonly { by: string; label: string; hint?: string }[];
  ref(details: Details): string | null; // the vendor's id, when the title has one
  page(details: Details): string | null; // the vendor's public page
}

/** That a title can be played or read through, and in what words. */
export interface PlaySpec {
  button: string;
  last: string;
  times: readonly [string, string]; // one, and several
}

export interface StatusSpec {
  key: string;
  label: string;
  meaning: string;
  unplayed: boolean; // says that it was not played yet
}

export const PLAYED: PlaySpec = { button: "Played", last: "Last played", times: ["play", "plays"] };

export interface CategoryModule {
  key: string;
  label: string;
  one: string;
  nameLabel: string;
  stacks: boolean;
  barcodes: boolean;
  titleFields: readonly FieldSpec[]; // details only
  copyFields: readonly FieldSpec[];
  creators(details: Details): string; // for tiles
  summary(title: TitleLike): string; // second line of a list row
  condition(copy: CopyLike): string; // one line on a copy
  copyDefaults: Details;
  filters: readonly { key: string; label: string; options?: FieldSpec["options"] }[];
  sorts: readonly { key: string; label: string }[];
  Detail?: ComponentType<{ title: TitleLike }>; // only when the field list is not enough
  lookups?: readonly LookupModule[];
  /** Has a page that picks one at random. */
  picker?: {
    filters: readonly string[]; // keys of `filters` it has a control for
    leftOut?(count: number): string; // what is never picked, in words
    lacking?: string; // what a skipped one does not say
  };
  /** The copy field that a code typed to tell pressings apart is offered for. */
  etched?: string;
  plays?: PlaySpec;
  statuses?: readonly StatusSpec[];
  /** Lines about a copy, beyond its condition. */
  copyFacts?(copy: CopyLike): [string, string][];
  /** What a copy with these details does not have, so is neither asked for nor sent. */
  hides?(details: Details): string[];
  /** Where a copy is, for one that is in no location. */
  where?(copy: CopyLike): string;
  /** A title that is waiting to be told what it is, which its edit form can then look up. */
  unmatched?(details: Details): boolean;
}

/** A detail as text, or "" when it is not there. */
export const text = (value: unknown): string =>
  typeof value === "string" || typeof value === "number" ? String(value) : "";

export const texts = (value: unknown): string[] =>
  Array.isArray(value) ? value.map(text).filter(Boolean) : [];

export const rows = (value: unknown): Details[] =>
  Array.isArray(value) ? (value.filter((row) => typeof row === "object" && row) as Details[]) : [];

export const joined = (...parts: unknown[]): string => parts.map(text).filter(Boolean).join(" · ");

/** Options whose label is the value itself unless one is given. */
export const options = (values: readonly string[], labels: Record<string, string> = {}): Option[] =>
  values.map((value) => ({ value, label: labels[value] ?? value }));

export const optionLabel = (list: readonly Option[] | undefined, value: unknown): string =>
  list?.find((option) => option.value === value)?.label ?? text(value);
