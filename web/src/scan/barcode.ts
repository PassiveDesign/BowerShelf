// Product barcodes: the rules and messages of `barcodes.py`, and the short UPC-E form.

export class BarcodeError extends Error {}

export const FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e"] as const;

/** The one stored form of a code, or a BarcodeError. */
export function normalise(raw: string): string {
  const code = raw.replace(/[ -]/g, "");
  if (!/^[0-9]+$/.test(code)) throw new BarcodeError("A barcode holds only the digits 0 to 9");
  if (![8, 12, 13].includes(code.length)) {
    throw new BarcodeError("A barcode has 8, 12 or 13 digits");
  }
  // GS1: weights 3, 1, 3, ... starting beside the check digit.
  const total = [...code.slice(0, -1)]
    .reverse()
    .reduce((sum, digit, place) => sum + Number(digit) * (place % 2 === 0 ? 3 : 1), 0);
  if ((total + Number(code.at(-1))) % 10) {
    throw new BarcodeError("The check digit is wrong, so a digit was mistyped");
  }
  // UPC-A is the EAN-13 with a leading zero. EAN-8 stays as it is.
  return code.length === 12 ? `0${code}` : code;
}

/** The 12-digit UPC-A that an 8-digit UPC-E stands for. */
export function expandUpcE(eight: string): string {
  const system = eight[0]!;
  const d = eight.slice(1, 7);
  const check = eight[7]!;
  const last = d[5]!;
  const body =
    last <= "2"
      ? `${d.slice(0, 2)}${last}0000${d.slice(2, 5)}`
      : last === "3"
        ? `${d.slice(0, 3)}00000${d.slice(3, 5)}`
        : last === "4"
          ? `${d.slice(0, 4)}00000${d[4]}`
          : `${d.slice(0, 5)}0000${last}`;
  return `${system}${body}${check}`;
}

const attempt = (read: () => string): string | null => {
  try {
    return read();
  } catch (error) {
    if (error instanceof BarcodeError) return null;
    throw error;
  }
};

/** What a detector read, or null when it is not a good barcode. */
export function fromScan(format: string, raw: string): string | null {
  return attempt(() => normalise(format === "upc_e" && raw.length === 8 ? expandUpcE(raw) : raw));
}

/** What a person typed. Eight digits are tried as EAN-8 first, then as UPC-E. */
export function fromTyped(raw: string): string {
  try {
    return normalise(raw);
  } catch (error) {
    const code = raw.replace(/[ -]/g, "");
    if (/^[01][0-9]{7}$/.test(code)) {
      const expanded = attempt(() => normalise(expandUpcE(code)));
      if (expanded) return expanded;
    }
    throw error;
  }
}
