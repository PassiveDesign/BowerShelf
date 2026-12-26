import type { CategoryModule } from "./contract";
import * as registry from "./registry";

export const modules: readonly CategoryModule[] = Object.values(registry);

/** The module for a category, or undefined when this app does not know it. */
export function moduleFor(key: string): CategoryModule | undefined {
  return modules.find((module) => module.key === key);
}
