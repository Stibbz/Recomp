/* Minimal app-shell cache (BUILD_SPEC §8.4).
 *
 * Without a service worker, launching the home-screen PWA with no connection
 * gives a Safari error page inside a chrome-less window, which reads as "the app
 * is broken" rather than "you are offline". With one, the app opens and says so.
 *
 * NEVER cache /api/*. Stale health data presented as current would be worse than
 * no data, and offline writes are explicitly out of scope for v1.
 *
 * The page and the files it names are kept as a pair, and replaced as a pair on
 * every visit that reaches the server: the page alone is a blank screen. */

const CACHE = "shell-v2";
const EXTRAS = ["/manifest.webmanifest", "/icons/icon-192.png"];

async function keepShell(response) {
  const cache = await caches.open(CACHE);
  const html = await response.clone().text();
  const files = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map((m) => m[1]);
  for (const file of files) {
    if (!(await cache.match(file))) await cache.add(file);
  }
  await cache.put("/", response);
  for (const request of await cache.keys()) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith("/assets/") && !files.includes(pathname)) {
      await cache.delete(request);
    }
  }
}

/** Only the app itself: never a redirect to the sign-in page, nor an error. */
const isShell = (response) => response.ok && !response.redirected && response.type === "basic";

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      await cache.addAll(EXTRAS);
      const page = await fetch("/", { cache: "no-cache" });
      if (isShell(page)) await keepShell(page);
      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)));
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;

  // The network first: the sign-in redirect has to reach the browser, and a
  // deploy has to show up. The cache is for having no connection at all.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (url.pathname === "/" && isShell(response)) {
            event.waitUntil(keepShell(response.clone()).catch(() => {}));
          }
          return response;
        })
        .catch(async () => (await caches.match("/")) ?? Response.error())
    );
    return;
  }

  event.respondWith(caches.match(request).then((hit) => hit ?? fetch(request)));
});
