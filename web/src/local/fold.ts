// Text for searching: the same folding as `search.py` on the server.

const BARCODE = /^[0-9]{8,13}$/;
const MAX_TERMS = 10;

/** Text without accents or case. */
export function fold(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/ß/g, "ss")
    .replace(/ς/g, "σ");
}

/** What must all be found. Something shaped like a barcode is one term. */
export function terms(query: string): string[] {
  const compact = query.replace(/[ -]/g, "");
  if (BARCODE.test(compact)) return [compact];
  return fold(query).split(/\s+/).filter(Boolean).slice(0, MAX_TERMS);
}
