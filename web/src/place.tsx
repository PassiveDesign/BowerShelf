// Where the person is: inside one type, or in what covers every type.
import { createContext, useContext } from "react";

import type { CategoryInfo } from "./api/types";
import { moduleFor } from "./categories";
import { typePath } from "./addresses";

export interface Place {
  type: string | null;
  /** The type's own name, or "" outside a type. */
  label: string;
  /** The page at this path, as seen from here: inside a type it keeps that type. */
  to(path: string): string;
  /** A page that learns its type only once loaded, a title's, says it here. */
  belongs(type: string): void;
}

const labelOf = (categories: readonly CategoryInfo[], type: string) =>
  categories.find((one) => one.key === type)?.label ?? type;

export function placeOf(
  type: string | null,
  categories: readonly CategoryInfo[] = [],
  belongs: Place["belongs"] = () => {},
): Place {
  return {
    type,
    label: type === null ? "" : labelOf(categories, type),
    to: (path) => (type === null ? path : `${typePath(type)}${path}`),
    belongs,
  };
}

export const PlaceContext = createContext<Place>(placeOf(null));

export const usePlace = (): Place => useContext(PlaceContext);

/**
 * Every type to show, in order: those this app has a module for as the server gives them,
 * then the server's others, then what only has titles.
 */
export function typesInOrder(
  categories: readonly CategoryInfo[],
  counts: readonly { category: string }[],
): { key: string; label: string }[] {
  const known = categories.filter((one) => moduleFor(one.key));
  const others = categories.filter((one) => !moduleFor(one.key));
  const held = counts
    .map((count) => count.category)
    .filter((key) => !categories.some((one) => one.key === key))
    .sort()
    .map((key) => ({ key, label: key }));
  return [...known, ...others, ...held].map(({ key, label }) => ({ key, label }));
}
