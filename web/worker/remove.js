// Released as /sw.js to take the service worker off every phone. Unsent additions stay.
self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith("bowershelf-")) await caches.delete(name);
      }
      const pages = await self.clients.matchAll({ type: "window" });
      await self.registration.unregister();
      // Not awaited: a page that cannot be reloaded gets the new app when it is next opened.
      for (const page of pages) page.navigate(page.url).catch(() => {});
    })(),
  );
});
