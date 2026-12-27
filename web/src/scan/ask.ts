// One question to the server for one scanned code.
import { api } from "../api/client";
import type { CategoryInfo, ScanReply } from "../api/types";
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

export const forgetAsked = (): void => kept.clear();

/** The category to add a code to by hand: the one that claims its prefix, if any. */
export function byHand(code: string, categories: readonly CategoryInfo[]): string | undefined {
  const taking = categories.filter((category) => moduleFor(category.key)?.barcodes);
  const claiming = taking.find((category) =>
    category.lookups.some((lookup) => lookup.scans?.some((prefix) => code.startsWith(prefix))),
  );
  return (claiming ?? taking[0])?.key;
}
