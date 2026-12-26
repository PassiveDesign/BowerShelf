// Field names and values in words, for showing theirs beside yours.
import type { Location, User } from "../api/types";
import type { CategoryModule } from "../categories/contract";
import { rawText } from "../categories/unknown";
import { personName } from "../people";
import { valueText } from "../parts/TitleFacts";
import { formatMoney } from "./money";

const CORE: Record<string, string> = {
  name: "Name",
  year: "Year",
  barcodes: "Barcodes",
  cover_photo_id: "Cover",
  owner: "Owner",
  location_id: "Location",
  quantity: "Quantity",
  price_cents: "Price paid",
  currency: "Currency",
  purchase_date: "Purchase date",
  bought_from: "Where bought",
  notes: "Notes",
  priority: "Priority",
  target_price_cents: "Target price",
  link: "Link",
};

export const PRIORITIES: Record<string, string> = { "1": "High", "2": "Medium", "3": "Low" };

export interface Words {
  module: CategoryModule;
  users: readonly User[];
  locations: readonly Location[];
}

const spec = (field: string, { module }: Words) => {
  const key = field.replace(/^details\./, "");
  return [...module.titleFields, ...module.copyFields].find((item) => item.key === key);
};

export function fieldLabel(field: string, words: Words): string {
  if (field === "name") return words.module.nameLabel;
  return spec(field, words)?.label ?? CORE[field] ?? field.replace(/^details\./, "");
}

export function valueWords(field: string, value: unknown, words: Words): string {
  if (value === null || value === undefined || value === "") return "Nothing";
  if (field === "owner") return personName(words.users, String(value));
  if (field === "location_id") {
    return words.locations.find((item) => item.id === value)?.name ?? "A removed location";
  }
  if (field === "price_cents" || field === "target_price_cents") {
    return formatMoney(Number(value), null);
  }
  if (field === "priority") return PRIORITIES[String(value)] ?? String(value);
  const found = field.startsWith("details.") ? spec(field, words) : undefined;
  return found ? valueText(found, value) : rawText(value) || "Nothing";
}
