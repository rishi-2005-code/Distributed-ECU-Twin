const name = "ecu-field-shell-v2";
const files = ["./", "field.js", "app.css", "app.webmanifest", "icon.svg"];
const urls = files.map((x) => new URL(x, self.registration.scope).href);
self.addEventListener("install", (e) =>
  e.waitUntil(
    caches
      .open(name)
      .then((c) => c.addAll(files))
      .then(() => self.skipWaiting()),
  ),
);
self.addEventListener("activate", (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys())
        if (k.startsWith("ecu-field-shell-") && k !== name)
          await caches.delete(k);
      await self.clients.claim();
    })(),
  ),
);
self.addEventListener("fetch", (e) => {
  if (e.request.method === "GET" && urls.includes(e.request.url))
    e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
