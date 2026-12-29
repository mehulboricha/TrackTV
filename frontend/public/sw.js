const CACHE_NAME = "tracktv-pwa-__BUILD_ID__";
const MAX_CACHE_ENTRIES = 400;
const SHELL_URLS = ["/", "/manifest.webmanifest", "/logo.png", "/apple-touch-icon.png", "/icons/favicon-32.png", "/icons/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_URLS)).catch(() => {})
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

async function trimCache(cache, forceHalf = false) {
  const keys = await cache.keys();
  const limit = forceHalf ? Math.max(40, Math.floor(MAX_CACHE_ENTRIES / 2)) : MAX_CACHE_ENTRIES;
  if (forceHalf || keys.length > MAX_CACHE_ENTRIES + 20) {
    const excess = Math.max(0, keys.length - limit);
    if (excess > 0) {
      await Promise.all(keys.slice(0, excess).map((k) => cache.delete(k)));
    }
  }
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/api/") && !url.pathname.startsWith("/api/images/")) {
    return;
  }

  if (
    url.pathname.startsWith("/api/images/") ||
    url.pathname.startsWith("/assets/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.webmanifest" ||
    url.pathname === "/apple-touch-icon.png" ||
    url.pathname === "/apple-touch-icon-precomposed.png" ||
    url.pathname === "/logo.png" ||
    url.pathname === "/favicon.ico"
  ) {
    event.respondWith(
      caches.open(CACHE_NAME).then(async (cache) => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const fresh = await fetch(req);
        if (fresh && fresh.status === 200) {
          cache
            .put(req, fresh.clone())
            .then(() => trimCache(cache))
            .catch(() => trimCache(cache, true).catch(() => {}));
        }
        return fresh;
      })
    );
    return;
  }

  if (req.mode === "navigate") {
    event.respondWith(
      caches.open(CACHE_NAME).then(async (cache) => {
        const cachedShell = await cache.match("/");
        const networkPromise = fetch(req)
          .then((resp) => {
            if (resp && resp.ok && url.pathname === "/") {
              cache.put("/", resp.clone()).catch(() => {});
            }
            return resp;
          })
          .catch(() => null);
        if (cachedShell) {
          event.waitUntil(networkPromise);
          return cachedShell;
        }
        return (await networkPromise) || Response.error();
      })
    );
  }
});
