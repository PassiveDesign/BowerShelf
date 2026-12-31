// Which title comes next. Everything that matches is shown once before anything is shown twice.
// Within that, what was not played lately can be given more of a chance.

/** What one account has been shown of one type: how often, and what came last. */
export interface Memory {
  shown: Record<string, number>;
  last: string | null;
  /** What has appeared since "Starting again" was last due. Missing in an older version's memory. */
  since?: readonly string[];
}
export const NOTHING: Memory = { shown: {}, last: null };

const times = (memory: Memory, id: string) => memory.shown[id] ?? 0;

/**
 * Whether showing `id` starts again: it has appeared since that was last said, so it is never
 * said twice in one time through. An older memory does not say: then only when all are even.
 */
function startsAgain(ids: readonly string[], memory: Memory, id: string): boolean {
  if (memory.since) return memory.since.includes(id);
  const first = times(memory, ids[0]!);
  return first > 0 && ids.every((one) => times(memory, one) === first);
}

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
  return { id, again: startsAgain(ids, memory, id) };
}

/** `id` has appeared. It now counts as shown in the round that `ids` are in. */
export function appeared(ids: readonly string[], memory: Memory, id: string): Memory {
  const most = ids.reduce((high, one) => Math.max(high, times(memory, one)), 0);
  const count = Math.max(times(memory, id) + 1, most);
  // An older memory's time through is what is up with the most.
  const before = memory.since ?? ids.filter((one) => most > 0 && times(memory, one) === most);
  const since = startsAgain(ids, memory, id) ? [id] : [...new Set([...before, id])];
  return { shown: { ...memory.shown, [id]: count }, last: id, since };
}
