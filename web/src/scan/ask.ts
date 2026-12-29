// What is asked about one scanned code, each question once.
import { api, ApiError } from "../api/client";
import type { ByTitle, CategoryInfo, ScanReply, SearchReply, ShopAnswer } from "../api/types";
import { moduleFor } from "../categories";

const MOST = 20;
// Kept while the page lives, so that going back or drawing twice asks nothing again.
const kept = new Map<string, Promise<ScanReply>>();

const troubled = (reply: ScanReply) =>
  reply.found.some((one) => one.problem) || !!reply.shop?.problem;

export function askScan(
  code: string,
  { again = false, shop = true }: { again?: boolean; shop?: boolean } = {},
): Promise<ScanReply> {
  const key = `${code} ${again} ${shop}`;
  const held = kept.get(key);
  if (held) return held;
  forgetSearches(code); // a new answer is coming, so its lists are searched afresh
  const asked = api.post<ScanReply>("/scan", { code, again, shop }, { quiet: true, wait: 60_000 });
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
 * Which lists to search without a press: the one the person asked for, else those the shop's
 * category names, else all. None without a title.
 */
export function firstLists(
  shop: ShopAnswer,
  choices: readonly ByTitle[],
  said?: string,
): ByTitle[] {
  if (said) return choices.filter((choice) => choice.category === said);
  if (!shop.title) return [];
  const named = choices.filter((choice) => shop.categories?.includes(choice.category));
  return named.length ? named : [...choices];
}

export const forgetAsked = (): void => {
  kept.clear();
  searched.clear();
};

/** The category to add a code to by hand: the one that claims its prefix, if any. */
export function byHand(code: string, categories: readonly CategoryInfo[]): string | undefined {
  const taking = categories.filter((category) => moduleFor(category.key)?.barcodes);
  const claiming = taking.find((category) =>
    category.lookups.some((lookup) => lookup.scans?.some((prefix) => code.startsWith(prefix))),
  );
  return (claiming ?? taking[0])?.key;
}
