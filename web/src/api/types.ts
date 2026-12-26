export type Details = Record<string, unknown>;

export interface User {
  id: string;
  username: string;
  display_name: string;
  is_admin: boolean;
  version: number;
}

interface Versioned {
  id: string;
  version: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface Location extends Versioned {
  name: string;
}

export interface Copy extends Versioned {
  title_id: string;
  owner: string; // a user id, or "shared"
  location_id: string | null;
  quantity: number;
  price_cents: number | null;
  currency: string | null;
  purchase_date: string | null;
  bought_from: string | null;
  notes: string | null;
  details: Details;
}

export interface Photo extends Versioned {
  copy_id: string;
  width: number;
  height: number;
}

export interface Entry extends Versioned {
  title_id: string;
  user_id: string;
  priority: 1 | 2 | 3;
  target_price_cents: number | null;
  currency: string | null;
  link: string | null;
  notes: string | null;
  /** Never present on your own list. */
  marked_by?: string | null;
}

export interface TitleRecord extends Versioned {
  category: string;
  name: string;
  year: number | null;
  barcodes: string[];
  details: Details;
  cover_photo_id: string | null;
}

export interface Title extends TitleRecord {
  copies: Copy[];
  photos: Photo[];
  wishlist: Entry[];
}

export interface Summary {
  copies: number;
  quantity: number;
  owners: string[];
  location_ids: string[];
  lowest_price: { cents: number; currency: string } | null;
  wanted_by: string[];
  cover: string | null;
}

export interface ListItem extends TitleRecord {
  summary: Summary;
}

export interface Page<Item> {
  items: Item[];
  total: number;
}

export interface WishItem extends Entry {
  title: {
    id: string;
    name: string;
    category: string;
    year: number | null;
    details: Details;
    copies: Copy[];
    cover: string | null;
  };
}

export interface CategoryInfo {
  key: string;
  label: string;
  allows_stacks: boolean;
}

export interface Settings {
  version: string;
  currency: string;
  photo_max_bytes: number;
}

export interface Home {
  recent: ListItem[];
  counts: { category: string; titles: number; quantity: number }[];
  wanted: number;
}

export interface BinItem {
  deletion_id: string;
  type: "title" | "copy" | "wishlist" | "photo" | "location";
  name: string;
  detail: string;
  deleted_at: string;
  expires_at: string;
}

export interface LocatedCopy extends Copy {
  title: { id: string; name: string; category: string };
}
