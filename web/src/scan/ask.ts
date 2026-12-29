// What is asked about one scanned code, each question once.
import { typePath } from "../addresses";
import { api, ApiError } from "../api/client";
import type { ByTitle, CategoryInfo, ScanReply, SearchReply, ShopAnswer } from "../api/types";
import { moduleFor } from "../categories";

const MOST = 20;
// Kept while the page lives, so that going back or drawing twice asks nothing again.
const kept = new Map<string, Promise<ScanReply>>();

const troubled = (reply: ScanReply) =>
  reply.found.some((one) => one.problem) || !!reply.shop?.problem;

/**
 * `type` is where the code was scanned from: that type's services are asked first. `keep`
 * leaves the name searches already made, for an answer that only adds to the one on screen.
 */
export function askScan(
  code: string,
  {
    again = false,
    shop = true,
    type,
    keep = false,
  }: { again?: boolean; shop?: boolean; type?: string; keep?: boolean } = {},
): Promise<ScanReply> {
  const key = JSON.stringify([code, again, shop, type ?? null]);
  const held = kept.get(key);
  if (held) return held;
  if (!keep) forgetSearches(code); // a new answer is coming, so its lists are searched afresh
  const asked = api.post<ScanReply>(
    "/scan",
    { code, again, shop, ...(type === undefined ? {} : { category: type }) },
    { quiet: true, wait: 60_000 },
  );
  kept.set(key, asked);
  if (kept.size > MOST) kept.delete(kept.keys().next().value!);
  // A failure, or one service's trouble, is worth asking about again.
  asked.then(
    (reply) => troubled(reply) && kept.delete(key),
    () => kept.delete(key),
  );
  return asked;
}

const MOST_SEARCHES = 40;
const searched = new Map<string, Promise<SearchReply>>();

function forgetSearches(code: string): void {
  for (const key of [...searched.keys()]) if (key.startsWith(`${code} `)) searched.delete(key);
}

/**
 * One name search for a scanned code, so that drawing again or going back asks nobody. An
 * answer is kept, and so is a service's refusal. No answer at all is asked again.
 */
export function searchOnce(code: string, choice: ByTitle, text: string): Promise<SearchReply> {
  const { category, lookup } = choice;
  const key = `${code} ${category} ${text}`;
  const held = searched.get(key);
  if (held) return held;
  const asked = api.post<SearchReply>(
    "/lookups/search",
    { category, lookup, by: "text", text },
    { quiet: true, wait: 60_000 },
  );
  searched.set(key, asked);
  if (searched.size > MOST_SEARCHES) searched.delete(searched.keys().next().value!);
  asked.catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 0) searched.delete(key);
  });
  return asked;
}

/**
 * Which lists to search without a press: the one the person asked for; else, inside a type
 * that has a list, that one, unless the shop names others; else those the shop's category
 * names, else all. None without a title.
 */
export function firstLists(
  shop: ShopAnswer,
  choices: readonly ByTitle[],
  said?: string,
  type?: string,
): ByTitle[] {
  if (said) return choices.filter((choice) => choice.category === said);
  if (!shop.title) return [];
  const own = choices.filter((choice) => choice.category === type);
  if (own.length && (!shop.categories?.length || shop.categories.includes(type!))) return own;
  const named = choices.filter((choice) => shop.categories?.includes(choice.category));
  return named.length ? named : [...choices];
}

export const forgetAsked = (): void => {
  kept.clear();
  searched.clear();
};

/** The type a code's prefix says it is, if any says. Never a guess. */
export function byHand(code: string, categories: readonly CategoryInfo[]): string | undefined {
  return categories.find(
    (category) =>
      moduleFor(category.key)?.barcodes &&
      category.lookups.some((lookup) => lookup.scans?.some((prefix) => code.startsWith(prefix))),
  )?.key;
}

/**
 * Where "Add by hand" goes, and what it says: the form of the type that claims the code, or
 * else the question which type it is.
 */
export function addByHand(
  code: string,
  categories: readonly CategoryInfo[],
  type: string | null | undefined,
  fields: Record<string, string>,
): { to: string; words: string } {
  const claiming = byHand(code, categories);
  if (claiming !== undefined) {
    const label = categories.find((one) => one.key === claiming)!.label;
    return { to: typePath(claiming, "add", fields), words: `Add by hand to ${label}` };
  }
  const to = type ? typePath(type, "choose", fields) : `/add?${new URLSearchParams(fields)}`;
  return { to, words: "Add by hand" };
}
