// Days without a time of day, written YYYY-MM-DD.

const two = (number: number) => String(number).padStart(2, "0");

/** The day it is here, on this phone. */
export const today = (now: Date = new Date()): string =>
  `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;

const format = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short", year: "numeric" });

/** "31 Dec 2026" */
export function showDay(day: string): string {
  const [year = 0, month = 1, date = 1] = day.split("-").map(Number);
  return format.format(new Date(year, month - 1, date));
}
