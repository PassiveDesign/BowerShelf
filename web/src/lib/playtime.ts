// What Steam says about each person's playing of a title, in words.
import type { Playtime, User } from "../api/types";
import { personName } from "../people";
import { showDay } from "./days";

/** "12.5 hours" */
export const hours = (minutes: number): string => `${(minutes / 60).toFixed(1)} hours`;

/** One line for each person; several apps of one title are added up, and the latest date counts. */
export function fromSteam(playtimes: readonly Playtime[], users: readonly User[]): string[] {
  const people = new Map<string, { minutes: number; last: string }>();
  for (const one of playtimes) {
    if (one.source !== "steam") continue;
    const held = people.get(one.user_id) ?? { minutes: 0, last: "" };
    const day = one.last_played_on ?? "";
    people.set(one.user_id, {
      minutes: held.minutes + one.minutes,
      last: day > held.last ? day : held.last,
    });
  }
  return [...people].map(([person, { minutes, last }]) => {
    const played = last ? `, last played ${showDay(last)}` : "";
    return `${personName(users, person)}: ${hours(minutes)}${played}, from Steam`;
  });
}
