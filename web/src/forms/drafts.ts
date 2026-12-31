// What the title, copy and wishlist forms hold, and the values they send.
import type { CategoryModule, Details, FieldSpec } from "../categories/contract";
import type { Copy, Entry, TitleRecord } from "../api/types";
import { fromInput, toInput, toNumber, type Input, type Values } from "./model";
import { moneyInput, parseMoney } from "./money";

export type Inputs = Record<string, Input>;

export interface TitleDraft {
  name: string;
  year: string;
  barcodes: string;
  details: Inputs;
}

export interface CopyDraft {
  owner: string;
  quantity: string;
  location_id: string;
  price: string;
  currency: string;
  purchase_date: string;
  bought_from: string;
  notes: string;
  details: Inputs;
}

export interface WishDraft {
  priority: string;
  price: string;
  currency: string;
  link: string;
  notes: string;
}

const inputs = (fields: readonly FieldSpec[], details: Details): Inputs =>
  Object.fromEntries(fields.map((spec) => [spec.key, toInput(spec, details[spec.key])]));

const details = (fields: readonly FieldSpec[], held: Inputs): Values =>
  Object.fromEntries(fields.map((spec) => [spec.key, fromInput(spec, held[spec.key])]));

/** Details for something new: only what was filled in. */
export const filled = (values: Values): Values =>
  Object.fromEntries(Object.entries(values).filter(([, value]) => value !== null));

export function titleDraft(module: CategoryModule, title?: TitleRecord): TitleDraft {
  return {
    name: title?.name ?? "",
    year: title?.year === null || title?.year === undefined ? "" : String(title.year),
    barcodes: title?.barcodes.join(" ") ?? "",
    details: inputs(module.titleFields, title?.details ?? {}),
  };
}

export function titleValues(module: CategoryModule, draft: TitleDraft) {
  return {
    name: draft.name.trim(),
    year: toNumber(draft.year),
    barcodes: draft.barcodes.split(/[\s,;]+/).filter(Boolean),
    details: details(module.titleFields, draft.details),
  };
}

export function copyDraft(
  module: CategoryModule,
  owner: string,
  currency: string,
  copy?: Copy,
): CopyDraft {
  return {
    owner: copy?.owner ?? owner,
    quantity: String(copy?.quantity ?? 1),
    location_id: copy?.location_id ?? "",
    price: moneyInput(copy?.price_cents ?? null),
    currency: copy?.currency ?? currency,
    purchase_date: copy?.purchase_date ?? "",
    bought_from: copy?.bought_from ?? "",
    notes: copy?.notes ?? "",
    details: inputs(module.copyFields, copy?.details ?? module.copyDefaults),
  };
}

export const BAD_MONEY = { field: "price_cents", message: "Use a number like 12.50" };

/** The values to send, or null when the price is not an amount. */
export function copyValues(module: CategoryModule, draft: CopyDraft) {
  const cents = parseMoney(draft.price);
  if (cents === undefined) return null;
  // What this copy does not have is cleared, whatever the form held before it was hidden.
  const hidden = new Set(module.hides?.(draft.details) ?? []);
  const found = details(module.copyFields, draft.details);
  return {
    owner: draft.owner,
    quantity: toNumber(draft.quantity) ?? 1,
    location_id: hidden.has("location_id") ? null : draft.location_id || null,
    price_cents: cents,
    currency: cents === null ? null : draft.currency.trim().toUpperCase() || null,
    purchase_date: draft.purchase_date || null,
    bought_from: draft.bought_from.trim() || null,
    notes: draft.notes.trim() || null,
    details: Object.fromEntries(
      Object.entries(found).map(([key, value]) => [key, hidden.has(key) ? null : value]),
    ),
  };
}

export function wishDraft(currency: string, entry?: Entry): WishDraft {
  return {
    priority: String(entry?.priority ?? 2),
    price: moneyInput(entry?.target_price_cents ?? null),
    currency: entry?.currency ?? currency,
    link: entry?.link ?? "",
    notes: entry?.notes ?? "",
  };
}

export function wishValues(draft: WishDraft) {
  const cents = parseMoney(draft.price);
  if (cents === undefined) return null;
  return {
    priority: Number(draft.priority),
    target_price_cents: cents,
    currency: cents === null ? null : draft.currency.trim().toUpperCase() || null,
    link: draft.link.trim() || null,
    notes: draft.notes.trim() || null,
  };
}

export const BAD_TARGET = { field: "target_price_cents", message: "Use a number like 12.50" };

/** An id this form keeps, so that sending it twice adds one thing. */
export function newId(): string {
  // Not randomUUID: that needs HTTPS, and this works on a home network without it.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})/, "$1-$2-$3-$4-");
}
