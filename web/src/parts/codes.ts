// Comparing what is etched on a record with what the vendor lists.
import type { Candidate, Code, Comparison } from "../api/types";

/** What has arrived about one candidate. */
export type Loaded = Comparison | { problem: string };

/** Case, spaces and punctuation do not count. Ⓜ becomes M, and (M) loses its brackets. */
export const fold = (text: string): string =>
  text
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]/gu, "");

/** Whether enough is typed to tell anything apart. */
export const narrows = (typed: string): boolean => [...fold(typed)].length >= 2;

export function matching(codes: readonly Code[], typed: string): Code[] {
  const wanted = fold(typed);
  return narrows(typed) ? codes.filter((code) => fold(code.text).includes(wanted)) : [];
}

export const isComparison = (loaded: Loaded | undefined): loaded is Comparison =>
  loaded !== undefined && "codes" in loaded;

export interface Groups {
  matching: Candidate[];
  loading: Candidate[]; // nothing has arrived yet
  none: Candidate[]; // no code listed
  failed: Candidate[];
  others: Candidate[];
}

/** The candidates in groups, each in the vendor's order. */
export function sorted(
  candidates: readonly Candidate[],
  loaded: Readonly<Record<string, Loaded>>,
  typed: string,
): Groups {
  const groups: Groups = { matching: [], loading: [], none: [], failed: [], others: [] };
  for (const candidate of candidates) {
    const held = loaded[candidate.ref];
    const group = !held
      ? "loading"
      : !isComparison(held)
        ? "failed"
        : held.codes.length === 0
          ? "none"
          : matching(held.codes, typed).length
            ? "matching"
            : "others";
    groups[group].push(candidate);
  }
  return groups;
}
