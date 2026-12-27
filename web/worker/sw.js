// Filled in by the build: a hash of the built files, and their addresses.
const VERSION = "__VERSION__";
const FILES = __FILES__;
const SHELL = `bowershelf-shell-${VERSION}`;
const PICTURES = "bowershelf-pictures";
const PICTURE = /^\/api\/v1\/(photos|covers)\/[0-9a-f-]{36}$/;

const wanted = (path) =>
  new Request(path, { cache: "reload", headers: path === "/" ? { Accept: "text/html" } : {} });

// The bundled barcode reader. Only pages whose browser has none of its own ask for it.
const READER = __READER__;
const KEPT_READER = "bowershelf-reader";

/** From the cache, else fetched and kept. Its names change with its contents. */
async function reader(path) {
  const cache = await caches.open(KEPT_READER);
  const held = await cache.match(path, { ignoreVary: true });
  if (held) return held;
  const response = await fetch(wanted(path));
  const page = (response.headers.get("content-type") ?? "").startsWith("text/html");
  if (response.status === 200 && !page) await cache.put(path, response.clone()).catch(() => {});
  return response;
}

/** With an update, where this browser already keeps a reader. */
async function nextReader() {
  if (await caches.has(KEPT_READER)) await Promise.all(READER.map(reader));
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    Promise.all([
      caches.open(SHELL).then((cache) => cache.addAll(FILES.map(wanted))),
      // A reader that cannot be fetched never stops the app's install.
      nextReader().catch(() => {}),
    ]),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith("bowershelf-shell-") && name !== SHELL) await caches.delete(name);
      }
      if (await caches.has(KEPT_READER)) {
        const cache = await caches.open(KEPT_READER);
        for (const request of await cache.keys()) {
          if (!READER.includes(new URL(request.url).pathname)) await cache.delete(request);
        }
      }
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "update") self.skipWaiting();
});

async function shell(path, request) {
  const cache = await caches.open(SHELL);
  return (await cache.match(path, { ignoreVary: true })) ?? fetch(request);
}

async function picture(request) {
  const cache = await caches.open(PICTURES);
  const held = await cache.match(request.url, { ignoreVary: true });
  if (held) return held;
  const response = await fetch(request);
  // A full disk must not hide a picture that did arrive.
  if (response.status === 200) await cache.put(request.url, response.clone()).catch(() => {});
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  // Other sites' pictures are left alone: this worker may only call its own server.
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (PICTURE.test(url.pathname)) event.respondWith(picture(request));
  else if (url.pathname.startsWith("/api/")) return;
  else if (READER.includes(url.pathname)) event.respondWith(reader(url.pathname));
  else if (FILES.includes(url.pathname)) event.respondWith(shell(url.pathname, request));
  else if (request.mode === "navigate") event.respondWith(shell("/", request));
});
