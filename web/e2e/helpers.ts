import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";

export type Server = "main" | "unknown" | "big" | "vendors" | "covers" | "old" | "alone" | "games";
export type Who = "first" | "second";

// Sessions are kept outside the checkout, so that they are never uploaded.
export const folder = join(tmpdir(), "bowershelf-e2e");
export const state = (server: Server, who: Who) => join(folder, `${server}-${who}.json`);

export const url = (server: Server) => process.env[`E2E_${server.toUpperCase()}_URL`]!;

/** A name no other test or width uses. */
export const named = (base: string, info: TestInfo) =>
  `${base} ${info.project.name} ${info.testId.slice(-6)}`;

export interface Person {
  id: string;
  display_name: string;
}

/** The API as the person whose session the request context holds. */
export async function api(request: APIRequestContext) {
  const session = await (await request.get("/api/v1/session")).json();
  const headers = { "X-BowerShelf-CSRF": session.csrf_token as string };
  // eslint: replies are whatever the server said.
  async function reply(
    response: Awaited<ReturnType<APIRequestContext["get"]>>,
  ): Promise<any> {
    expect(response.ok(), `${response.status()} ${response.url()}`).toBe(true);
    return response.status() === 204 ? null : response.json();
  }
  return {
    raw: request,
    user: session.user as Person,
    get: async (path: string) => reply(await request.get(`/api/v1${path}`)),
    post: async (path: string, data: unknown) =>
      reply(await request.post(`/api/v1${path}`, { headers, data })),
    patch: async (path: string, version: number, changes: object) =>
      reply(await request.patch(`/api/v1${path}`, { headers, data: { version, changes } })),
    remove: async (path: string) => reply(await request.delete(`/api/v1${path}`, { headers })),
    upload: async (copyId: string, data: Buffer) =>
      reply(
        await request.post(`/api/v1/copies/${copyId}/photos`, {
          headers: { ...headers, "Content-Type": "image/png" },
          data,
        }),
      ),
    async person(name: string): Promise<Person> {
      const users = (await this.get("/users")) as Person[];
      return users.find((user) => user.display_name === name)!;
    },
  };
}

export const record = (name: string, copies: object[] = [{ owner: "shared" }], extra = {}) => ({
  category: "vinyl",
  name,
  details: { artists: ["Artist One"], label: "Label One", genres: ["Jazz"] },
  copies,
  ...extra,
});

export const dialog = (page: Page, name: string | RegExp) => page.getByRole("dialog", { name });

export const isPhone = (page: Page) => (page.viewportSize()?.width ?? 0) < 700;

/** A link of the menu, at the top or at the bottom, whichever the width shows. */
export const menu = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true });

/** A type's tile on Home, named by the type and then how many it holds. */
export const tile = (page: Page, label: string) =>
  page
    .getByRole("navigation", { name: "Types" })
    .getByRole("link", { name: new RegExp(`^${label}( [\\d,]+ titles?)?$`) });

/** To a type's collection by way of Home, as a person goes, so it works with no connection. */
export async function openType(page: Page, label: string): Promise<void> {
  await menu(page, "Home").click();
  await tile(page, label).click();
}

export async function openAdd(page: Page, label: string): Promise<void> {
  await openType(page, label);
  await menu(page, "Add").click();
}

/** The list of a collection, apart from the row of newest ones above it. */
export const titles = (page: Page) => page.getByRole("list", { name: "Titles" });
