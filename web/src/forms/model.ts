// Between what a form holds and what the server takes.
import type { Details, FieldSpec } from "../categories/contract";

export type Row = Record<string, string>;
export type Input = string | string[] | Row[];
export type Values = Record<string, unknown>;

/** A stored value as a form holds it. */
export function toInput(spec: FieldSpec, value: unknown): Input {
  if (spec.kind === "choices") return Array.isArray(value) ? value.map(String) : [];
  if (spec.kind === "rows") {
    if (!Array.isArray(value)) return [];
    return value.map((item: Record<string, unknown>) =>
      Object.fromEntries(
        (spec.columns ?? []).map((column) => [column.key, String(item[column.key] ?? "")]),
      ),
    );
  }
  if (spec.kind === "list") return Array.isArray(value) ? value.join("\n") : "";
  return value === undefined || value === null ? "" : String(value);
}

/** A whole number where it is one. Anything else goes as typed, for the server to refuse. */
export function toNumber(typed: string): number | string | null {
  const trimmed = typed.trim();
  if (!trimmed) return null;
  return /^\d+$/.test(trimmed) ? Number(trimmed) : trimmed;
}

/** What the form holds as a value, with null for empty. */
export function fromInput(spec: FieldSpec, input: Input | undefined): unknown {
  if (input === undefined) return null;
  if (typeof input === "string") {
    if (spec.kind === "int") return toNumber(input);
    if (spec.kind === "list") {
      const lines = input
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      return lines.length ? lines : null;
    }
    return input.trim() || null;
  }
  if (spec.kind === "rows") {
    const filled = (input as Row[])
      .map((row) =>
        Object.fromEntries(
          Object.entries(row)
            .map(([key, value]) => [key, value.trim()])
            .filter(([, value]) => value),
        ),
      )
      .filter((row) => Object.keys(row).length > 0);
    return filled.length ? filled : null;
  }
  return input.length ? input : null;
}

const empty = (value: unknown) => value === undefined || value === null || value === "";

/** Equal as far as saving goes: key order and the kinds of emptiness do not count. */
export function same(a: unknown, b: unknown): boolean {
  if (empty(a) || empty(b)) return empty(a) && empty(b);
  if (Array.isArray(a) || Array.isArray(b)) {
    return (
      Array.isArray(a) &&
      Array.isArray(b) &&
      a.length === b.length &&
      a.every((item, index) => same(item, b[index]))
    );
  }
  if (typeof a === "object" && typeof b === "object") {
    const left = a as Values;
    const right = b as Values;
    const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
    return [...keys].every((key) => same(left[key], right[key]));
  }
  return a === b;
}

/**
 * Only what differs. A cleared value is null. Inside `details`, only changed keys, and
 * never a key the draft does not hold: what this app does not know stays as it is.
 */
export function changes(original: Values, draft: Values): Values {
  const found: Values = {};
  for (const [key, value] of Object.entries(draft)) {
    if (key === "details") {
      const inner = changes((original.details ?? {}) as Details, value as Details);
      if (Object.keys(inner).length) found.details = inner;
    } else if (!same(original[key], value)) {
      found[key] = empty(value) ? null : value;
    }
  }
  return found;
}
