const SHELL_CACHE = "tracktv-pwa-__BUILD_ID__";
const IMAGE_CACHE = "tracktv-images-v2";
const MAX_IMAGE_ENTRIES = 2500;
const SHELL_URLS = [
  "/",
  "/manifest.webmanifest",
  "/logo.png",
  "/apple-touch-icon.png",
  "/icons/favicon-32.png",
  "/icons/icon-192.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_URLS))
      .catch(() => {})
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
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k !== SHELL_CACHE && k !== IMAGE_CACHE)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

async function trimImageCache(cache, forceHalf = false) {
  const keys = await cache.keys();
  let limit = forceHalf ? Math.max(200, Math.floor(MAX_IMAGE_ENTRIES / 2)) : MAX_IMAGE_ENTRIES;
  try {
    if (!forceHalf && navigator.storage && navigator.storage.estimate) {
      const est = await navigator.storage.estimate();
      if (est.quota && est.usage && est.usage / est.quota > 0.85) {
        limit = Math.max(200, Math.floor(keys.length * 0.75));
      }
    }
  } catch {
    // ignore estimate errors
  }
  if (forceHalf || keys.length > limit + 40) {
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

  // Persistent poster/backdrop/still cache that survives app deployments
  if (url.pathname.startsWith("/api/images/")) {
    event.respondWith(
      caches.open(IMAGE_CACHE).then(async (cache) => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const fresh = await fetch(req);
        if (fresh && fresh.status === 200) {
          cache
            .put(req, fresh.clone())
            .then(() => trimImageCache(cache))
            .catch(() => trimImageCache(cache, true).catch(() => {}));
        }
        return fresh;
      })
    );
    return;
  }

  // Immutable Vite bundles, fonts, icons & manifest
  if (
    url.pathname.startsWith("/assets/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.webmanifest" ||
    url.pathname === "/apple-touch-icon.png" ||
    url.pathname === "/apple-touch-icon-precomposed.png" ||
    url.pathname === "/logo.png" ||
    url.pathname === "/favicon.ico"
  ) {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const fresh = await fetch(req);
        if (fresh && fresh.status === 200) {
          cache.put(req, fresh.clone()).catch(() => {});
        }
        return fresh;
      })
    );
    return;
  }

  if (req.mode === "navigate") {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const cachedShell = await cache.match("/");
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 1500);
        try {
          const resp = await fetch(req, { signal: controller.signal });
          clearTimeout(timer);
          if (resp && resp.ok && url.pathname === "/") {
            cache.put("/", resp.clone()).catch(() => {});
          }
          return resp;
        } catch {
          clearTimeout(timer);
          if (cachedShell) return cachedShell;
          return Response.error();
        }
      })
    );
  }
});
