// Which title comes next. Everything that matches is shown once before anything is shown twice.
//
// A date of last playing, should there be one, would come in here: the pool below could be
// narrowed to those not played for longest.

/** What one account has been shown of one type: how often, and what came last. */
export interface Memory {
  shown: Record<string, number>;
  last: string | null;
}
export const NOTHING: Memory = { shown: {}, last: null };

const times = (memory: Memory, id: string) => memory.shown[id] ?? 0;

/** One of `ids`, all alike in chance, from those shown the fewest times. Null when there are none. */
export function choose(ids: readonly string[], memory: Memory, random: () => number) {
  if (!ids.length) return null;
  const all = ids.map((id) => times(memory, id));
  const least = all.reduce((a, b) => Math.min(a, b));
  const most = all.reduce((a, b) => Math.max(a, b));
  // Never the same twice running, unless it is the only one.
  const others = ids.length > 1 ? ids.filter((id) => id !== memory.last) : ids;
  const fewest = others.reduce((low, id) => Math.min(low, times(memory, id)), Infinity);
  const pool = others.filter((id) => times(memory, id) === fewest);
  const id = pool[Math.min(pool.length - 1, Math.floor(random() * pool.length))]!;
  return { id, again: least > 0 && least === most };
}

/** `id` has appeared. It now counts as shown in the round that `ids` are in. */
export function appeared(ids: readonly string[], memory: Memory, id: string): Memory {
  const most = ids.reduce((high, one) => Math.max(high, times(memory, one)), 0);
  const count = Math.max(times(memory, id) + 1, most);
  return { shown: { ...memory.shown, [id]: count }, last: id };
}
