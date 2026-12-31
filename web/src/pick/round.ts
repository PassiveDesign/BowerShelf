// Which title comes next. Everything that matches is shown once before anything is shown twice.
// Within that, what was not played lately can be given more of a chance.

/** What one account has been shown of one type: how often, and what came last. */
export interface Memory {
  shown: Record<string, number>;
  last: string | null;
  /** How often the last had been shown before that. Missing in an older version's memory. */
  level?: number;
}
export const NOTHING: Memory = { shown: {}, last: null };

const times = (memory: Memory, id: string) => memory.shown[id] ?? 0;

const DAY = 24 * 60 * 60 * 1000;
const LONG = 365; // days: played longer ago than this counts as never

/** How much of a chance, from 1 for played today to 10 for never or a year ago. */
function weight(lastPlayed: string | null | undefined, today: string): number {
  if (!lastPlayed) return 10;
  const days = Math.max(0, (Date.parse(today) - Date.parse(lastPlayed)) / DAY);
  return 1 + (9 * Math.min(days, LONG)) / LONG;
}

/**
 * One of `ids`, from those shown the fewest times. All alike in chance, unless `lastPlayed`
 * gives each title's date of last playing: then the longer ago, the likelier. Null when there
 * are none.
 */
export function choose(
  ids: readonly string[],
  memory: Memory,
  random: () => number,
  lastPlayed?: ReadonlyMap<string, string | null>,
  today = "",
) {
  if (!ids.length) return null;
  const all = ids.map((id) => times(memory, id));
  const least = all.reduce((a, b) => Math.min(a, b));
  const most = all.reduce((a, b) => Math.max(a, b));
  // Never the same twice running, unless it is the only one.
  const others = ids.length > 1 ? ids.filter((id) => id !== memory.last) : ids;
  const fewest = others.reduce((low, id) => Math.min(low, times(memory, id)), Infinity);
  const pool = others.filter((id) => times(memory, id) === fewest);
  const drawn = random();
  let id = pool[Math.min(pool.length - 1, Math.floor(drawn * pool.length))]!;
  if (lastPlayed) {
    const weights = pool.map((one) => weight(lastPlayed.get(one), today));
    let left = drawn * weights.reduce((sum, one) => sum + one, 0);
    id = pool[weights.findIndex((one) => (left -= one) < 0)] ?? pool[pool.length - 1]!;
  }
  // A new round begins with the first that repeats what was shown more often than the last
  // pick had been. An older memory does not say: then only when all are even.
  const again =
    memory.level === undefined
      ? least > 0 && least === most
      : fewest > 0 && fewest > memory.level;
  return { id, again };
}

/** `id` has appeared. It now counts as shown in the round that `ids` are in. */
export function appeared(ids: readonly string[], memory: Memory, id: string): Memory {
  const most = ids.reduce((high, one) => Math.max(high, times(memory, one)), 0);
  const count = Math.max(times(memory, id) + 1, most);
  return { shown: { ...memory.shown, [id]: count }, last: id, level: times(memory, id) };
}
