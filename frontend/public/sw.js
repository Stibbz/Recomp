/* Minimal app-shell cache (BUILD_SPEC §8.4).
 *
 * Without a service worker, launching the home-screen PWA with no connection
 * gives a Safari error page inside a chrome-less window, which reads as "the app
 * is broken" rather than "you are offline".
 *
 * NEVER cache /api/*. Stale health data presented as current would be worse than
 * no data, and offline writes are explicitly out of scope for v1.
 */

const CACHE = "shell-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icons/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  // Let the Authentik redirect dance happen against the network, never a cache.
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match("/")));
    return;
  }

  event.respondWith(
    caches.match(request).then((hit) => hit || fetch(request))
  );
});
