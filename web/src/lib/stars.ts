// A rating is a number of half stars, 1 to 10.

/** "Half a star", "1 star", "3 and a half stars" */
export function starWords(halves: number): string {
  if (halves === 1) return "Half a star";
  const whole = Math.floor(halves / 2);
  if (halves % 2) return `${whole} and a half stars`;
  return `${whole} ${whole === 1 ? "star" : "stars"}`;
}

/** "3½", to stand beside a star */
export const starShort = (halves: number): string =>
  `${Math.floor(halves / 2) || ""}${halves % 2 ? "½" : ""}`;
