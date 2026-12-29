// The order of the types, and the paths as seen from inside one.
import { describe, expect, it } from "vitest";

import type { CategoryInfo } from "../src/api/types";
import { modules } from "../src/categories";
import { placeOf, typesInOrder } from "../src/place";

const info = (key: string, label: string) => ({ key, label }) as CategoryInfo;

describe("the types", () => {
  it("orders known types, then the server's others, then what only has titles", () => {
    const known = modules.map((module) => info(module.key, module.label));
    const server = [info("stamps", "Stamps"), ...known];
    const counts = [{ category: "zz" }, { category: known[0]!.key }, { category: "coins" }];
    expect(typesInOrder(server, counts).map((type) => type.key)).toEqual([
      ...known.map((type) => type.key),
      "stamps",
      "coins",
      "zz",
    ]);
  });

  it("keeps the type in the paths of its own pages", () => {
    const inside = placeOf("stamps", [info("stamps", "Stamps")]);
    expect([inside.label, inside.to("/bin"), inside.to("/scan?code=1")]).toEqual([
      "Stamps",
      "/t/stamps/bin",
      "/t/stamps/scan?code=1",
    ]);
    expect([placeOf(null).label, placeOf(null).to("/bin")]).toEqual(["", "/bin"]);
    expect(placeOf("zz").label).toBe("zz");
  });
});
