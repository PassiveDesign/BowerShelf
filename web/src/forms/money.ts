// Money is whole cents. Text is read digit by digit, never through a fraction.

/** Cents, null when empty, or undefined when it is not an amount. */
export function parseMoney(typed: string): number | null | undefined {
  const text = typed.trim();
  if (!text) return null;
  const found = /^(\d{0,11})(?:\.(\d{0,2}))?$/.exec(text);
  if (!found || (!found[1] && !found[2])) return undefined;
  return Number(found[1] || "0") * 100 + Number((found[2] ?? "").padEnd(2, "0"));
}

export function moneyInput(cents: number | null): string {
  if (cents === null) return "";
  const digits = String(cents).padStart(3, "0");
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

export function formatMoney(cents: number, currency: string | null): string {
  if (!currency) return moneyInput(cents);
  return new Intl.NumberFormat("en-AU", { style: "currency", currency }).format(cents / 100);
}
