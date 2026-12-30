// What has been shown is kept on this device only, by account and type. No request holds it.
// Signing out clears it with the rest of the copy.
import { database } from "../local/copy";
import { picksInMemory, type Account } from "../local/db";
import { NOTHING, type Memory } from "./round";

const keyFor = (user: string, type: string) => `picks:${user}:${type}` as const;

export async function recall(user: string, type: string): Promise<Memory> {
  const key = keyFor(user, type);
  const db = await database();
  if (!db) return picksInMemory.get(key) ?? NOTHING;
  return ((await db.get("meta", key)) as Memory | undefined) ?? NOTHING;
}

/**
 * Read, change and write in one step, so that two tabs lose none of each other's picks.
 * Nothing is written once the account has signed out: a pick on its way cannot come back.
 */
export async function remember(
  user: string,
  type: string,
  change: (memory: Memory) => Memory,
): Promise<void> {
  const key = keyFor(user, type);
  const db = await database();
  if (!db) {
    picksInMemory.set(key, change(picksInMemory.get(key) ?? NOTHING));
    return;
  }
  const tx = db.transaction("meta", "readwrite");
  const account = (await tx.store.get("account")) as Account | undefined;
  if (account?.user.id === user) {
    const before = (await tx.store.get(key)) as Memory | undefined;
    await tx.store.put(change(before ?? NOTHING), key);
  }
  await tx.done;
}
