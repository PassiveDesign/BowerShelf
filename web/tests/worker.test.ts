// The service worker, run with small stand-ins for the browser.
import { readFileSync } from "node:fs";
import { createContext, runInContext } from "node:vm";
import { describe, expect, it } from "vitest";

const ORIGIN = "https://shelf.example.test";
const ID = "0f7d7c1a-4b9e-4a53-9a57-2f0f1d6f7b11";
const FILES = ["/", "/assets/app.js", "/third-party.txt"];

interface Asked {
  url: string;
  method: string;
  mode: string;
  init?: RequestInit;
}

const address = (key: string | Asked) =>
  new URL(typeof key === "string" ? key : key.url, ORIGIN).href;

function browser(file: string, existing: string[] = []) {
  const source = readFileSync(new URL(`../worker/${file}`, import.meta.url), "utf8")
    .replace("__VERSION__", "v2")
    .replace("__FILES__;", `${JSON.stringify(FILES)};`);
  const handlers = new Map<string, (event: object) => void>();
  const stored = new Map(existing.map((name) => [name, new Map<string, Response>()]));
  const fetched: string[] = [];
  const asked: Asked[] = [];
  const done: string[] = [];
  let status = 200;
  const fetch = async (request: Asked) => {
    fetched.push(new URL(address(request)).pathname);
    asked.push(request);
    return new Response("body", { status });
  };
  const caches = {
    keys: async () => [...stored.keys()],
    delete: async (name: string) => stored.delete(name),
    async open(name: string) {
      const held = stored.get(name) ?? new Map<string, Response>();
      stored.set(name, held);
      return {
        match: async (key: string) => held.get(address(key))?.clone(),
        put: async (key: string, response: Response) => void held.set(address(key), response),
        async addAll(requests: Asked[]) {
          for (const request of requests) held.set(address(request), await fetch(request));
        },
      };
    },
  };
  const page = {
    url: `${ORIGIN}/collection`,
    navigate: (url: string) => {
      done.push(`navigate ${url}`);
      return new Promise(() => {}); // never settles: it must not be waited for
    },
  };
  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type: string, handler: (event: object) => void) =>
      handlers.set(type, handler),
    skipWaiting: () => done.push("skipWaiting"),
    clients: { claim: async () => done.push("claim"), matchAll: async () => [page] },
    registration: { unregister: async () => done.push("unregister") },
  };
  class Request {
    method = "GET";
    mode = "cors";
    constructor(
      readonly url: string,
      readonly init?: RequestInit,
    ) {}
  }
  runInContext(source, createContext({ self, caches, fetch, Request, URL, Response }));

  async function run(type: "install" | "activate"): Promise<void> {
    let work: Promise<unknown> = Promise.resolve();
    handlers.get(type)?.({ waitUntil: (promise: Promise<unknown>) => (work = promise) });
    await work;
  }
  /** The worker's reply, or undefined when it leaves the request alone. */
  async function get(url: string, mode = "cors", method = "GET") {
    let reply: Promise<Response> | undefined;
    handlers.get("fetch")?.({
      request: { url: new URL(url, ORIGIN).href, mode, method },
      respondWith: (promise: Promise<Response>) => (reply = promise),
    });
    return reply && (await reply);
  }
  return {
    handlers,
    stored,
    fetched,
    asked,
    done,
    run,
    get,
    answer: (next: number) => (status = next),
  };
}

describe("the service worker", () => {
  it("serves the built app from its cache, and any page address as the app", async () => {
    const app = browser("sw.js");
    await app.run("install");
    expect(app.fetched).toEqual(FILES);
    expect(app.asked[0]!.init).toEqual({ cache: "reload", headers: { Accept: "text/html" } });
    expect(app.asked[1]!.init).toEqual({ cache: "reload", headers: {} });
    app.fetched.length = 0;
    expect(await app.get("/assets/app.js")).toBeDefined();
    expect(await app.get("/title/abc?x=1", "navigate")).toBeDefined();
    expect(await app.get("/third-party.txt", "navigate")).toBeDefined();
    expect(app.fetched).toEqual([]);
  });

  it("leaves the API and other sites alone", async () => {
    const app = browser("sw.js");
    for (const url of ["/api/v1/sync", "/api/health", `https://cards.example.test/x.jpg`]) {
      expect(await app.get(url)).toBeUndefined();
    }
    expect(await app.get(`/api/v1/photos/${ID}`, "cors", "DELETE")).toBeUndefined();
  });

  it("fetches a picture once and keeps it, but not a refusal", async () => {
    const app = browser("sw.js");
    const url = `/api/v1/photos/${ID}?size=small`;
    await app.get(url);
    await app.get(url);
    expect(app.fetched).toHaveLength(1);
    app.answer(401);
    const refused = `/api/v1/covers/${ID}?size=large`;
    expect((await app.get(refused))!.status).toBe(401);
    await app.get(refused);
    expect(app.fetched).toHaveLength(3);
    expect([...app.stored.get("bowershelf-pictures")!.keys()]).toEqual([`${ORIGIN}${url}`]);
  });

  it("removes old shells and keeps the pictures", async () => {
    const app = browser("sw.js", ["bowershelf-shell-v1", "bowershelf-pictures", "other"]);
    await app.run("install");
    await app.run("activate");
    expect([...app.stored.keys()].sort()).toEqual([
      "bowershelf-pictures",
      "bowershelf-shell-v2",
      "other",
    ]);
    expect(app.done).toEqual(["claim"]);
    app.handlers.get("message")!({ data: "update" });
    expect(app.done).toEqual(["claim", "skipWaiting"]);
  });
});

describe("the worker that removes it", () => {
  it("takes over at once, clears our caches, leaves and reloads the pages", async () => {
    const app = browser("remove.js", ["bowershelf-shell-v1", "bowershelf-pictures", "other"]);
    await app.run("install");
    expect(app.done).toEqual(["skipWaiting"]);
    await app.run("activate");
    expect([...app.stored.keys()]).toEqual(["other"]);
    expect(app.done).toEqual(["skipWaiting", "unregister", `navigate ${ORIGIN}/collection`]);
    expect(app.handlers.has("fetch")).toBe(false);
  });
});
