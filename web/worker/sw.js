// Filled in by the build: a hash of the built files, and their addresses.
const VERSION = "__VERSION__";
const FILES = __FILES__;
const SHELL = `bowershelf-shell-${VERSION}`;
const PICTURES = "bowershelf-pictures";
const PICTURE = /^\/api\/v1\/(photos|covers)\/[0-9a-f-]{36}$/;

const wanted = (path) =>
  new Request(path, { cache: "reload", headers: path === "/" ? { Accept: "text/html" } : {} });

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.addAll(FILES.map(wanted))));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith("bowershelf-shell-") && name !== SHELL) await caches.delete(name);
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
  else if (FILES.includes(url.pathname)) event.respondWith(shell(url.pathname, request));
  else if (request.mode === "navigate") event.respondWith(shell("/", request));
});
