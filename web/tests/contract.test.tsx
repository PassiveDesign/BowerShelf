// Hard problem 1, web half: a new category is one folder and one line, with no other change.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

const web = resolve(__dirname, "..");
const source = join(web, "src");
const copy = join(web, ".contract");
const added = join(copy, "src");

function files(root: string): string[] {
  return readdirSync(root).flatMap((name) => {
    const path = join(root, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const hashes = (root: string) =>
  new Map(
    files(root).map((path) => [
      relative(root, path),
      createHash("sha256").update(readFileSync(path)).digest("hex"),
    ]),
  );

function addStamps(): void {
  rmSync(copy, { recursive: true, force: true });
  cpSync(source, added, { recursive: true });
  cpSync(join(web, "tests/dummy/stamps"), join(added, "categories/stamps"), { recursive: true });
  const registry = join(added, "categories/registry.ts");
  writeFileSync(
    registry,
    `${readFileSync(registry, "utf8")}export { default as stamps } from "./stamps";\n`,
  );
  writeFileSync(
    join(copy, "tsconfig.json"),
    JSON.stringify({ extends: "../tsconfig.json", include: ["src"], exclude: [] }),
  );
}

const load = (path: string) => import(/* @vite-ignore */ join(added, path));

describe("a new category", () => {
  it("needs only its folder and one line, and then works", { timeout: 120_000 }, async () => {
    addStamps();
    const before = hashes(source);
    const after = hashes(added);
    const changed = [...after].filter(([path, hash]) => before.get(path) !== hash);
    expect(changed.map(([path]) => path).sort()).toEqual([
      "categories/registry.ts",
      "categories/stamps/index.tsx",
    ]);
    expect([...before.keys()].filter((path) => !after.has(path))).toEqual([]);

    execFileSync(
      process.execPath,
      [join(web, "node_modules/typescript/bin/tsc"), "--noEmit", "-p", ".contract"],
      { cwd: web, stdio: "pipe" },
    );

    const { moduleFor } = await load("categories/index.ts");
    const { ListRow } = await load("parts/ListRow.tsx");
    const { TitleFacts } = await load("parts/TitleFacts.tsx");
    const { TitleForm } = await load("forms/TitleForm.tsx");
    const { titleDraft } = await load("forms/drafts.ts");
    const module = moduleFor("stamps");
    const title = {
      id: "t1",
      category: "stamps",
      name: "Penny Test",
      year: 1900,
      barcodes: [],
      details: { country: "Freedonia", face_value: "1d" },
      summary: { owners: ["shared"], quantity: 2, wanted_by: [], cover: null, lowest_price: null, ratings: [], statuses: [] },
    };
    const row = renderToString(
      createElement(ListRow, { item: title, module, label: "Stamps", users: [] }),
    );
    expect(row).toContain("Penny Test");
    expect(row).toContain("Freedonia · 1d");
    const detail = renderToString(
      createElement(TitleFacts, { title, module, label: "Stamps" }),
    );
    expect(detail).toContain("Face value");
    expect(detail).toContain("Freedonia");
    const form = renderToString(
      createElement(TitleForm, {
        module,
        draft: titleDraft(module),
        onChange: () => {},
        errors: [],
      }),
    );
    expect(form).toContain("Country (required)");
    expect(form).toContain("Barcodes");
  });

  it("is named nowhere else", () => {
    const named = files(source).filter((path) => {
      const inside = relative(source, path);
      if (inside.startsWith("categories") || inside.startsWith("kit")) return false;
      return /\b(vinyl|cd|book|video_game|board_game|magic|stamps)\b/i.test(readFileSync(path, "utf8"));
    });
    expect(named.map((path) => relative(source, path))).toEqual([]);
  });
});
