// Nine invented pressings of one record, as the server would describe them.

export const pressing = (ref: number) => ({
  ref: String(ref),
  name: `Pressing ${ref}`,
  detail: `${ref <= 3 ? "Year not given" : 1980 + ref} · Nowhere · Vinyl, LP`,
  link: `https://www.discogs.com/release/${ref}`,
  image: null,
});

export const searched = (count: number) => ({
  candidates: Array.from({ length: count }, (_, place) => pressing(place + 1)),
  more: false,
});

/** Pressings 1 to 3 have no year, 4 has no codes and 5 has six variants a side. */
export function comparison(ref: string) {
  const number = Number(ref);
  const code = (text: string, where: string) => ({ text, where, kind: "Matrix / Runout" });
  let codes = [
    code(`Ⓜ INV-${1000 + number}-A`, "Side A"),
    code(`INV-${1000 + number}-B`, "Side B"),
  ];
  if (number === 4) codes = [];
  if (number === 5) {
    codes = ["A", "B"].flatMap((side) =>
      [1, 2, 3, 4, 5, 6].map((variant) => code(`INV-1005-${side}${variant}`, `Side ${side}`)),
    );
  }
  return {
    ref,
    year: number <= 3 ? null : 1980 + number,
    date: number <= 3 ? "" : `${1980 + number}-03-01`,
    country: "Nowhere",
    format: "Vinyl, LP",
    companies: [["Pressed By", "Plant One"]],
    codes,
    notes: number === 2 ? "An invented note. ".repeat(20) : "",
  };
}
