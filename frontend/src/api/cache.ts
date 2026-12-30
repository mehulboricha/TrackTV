/**
 * Client-side multi-layer cache (Memory LRU + IndexedDB SWR) and offline mutation queue.
 * Keeps UI snappy on Raspberry Pi 4 LANs and preserves check-ins/ratings when off-LAN.
 */

const DB_NAME = "tracktv-swr-v2";
const STORE_CACHE = "responses";
const STORE_QUEUE = "offline_queue";
const MAX_MEM_ENTRIES = 250;
const SWR_SCHEMA_VER = "3";

interface CacheRecord<T = unknown> {
  key: string;
  data: T;
  etag?: string;
  updatedAt: number;
}

export interface QueuedMutation {
  id?: number;
  userId?: number;
  path: string;
  method: string;
  body?: string;
  createdAt: number;
}

let activeQueueUserId: number | null = null;

export function setActiveQueueUserId(userId: number | null): void {
  activeQueueUserId = userId;
}

const memCache = new Map<string, CacheRecord>();
const inflight = new Map<string, Promise<unknown>>();
let dbPromise: Promise<IDBDatabase> | null = null;

function openDB(): Promise<IDBDatabase> {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_CACHE)) {
        db.createObjectStore(STORE_CACHE, { keyPath: "key" });
      }
      if (!db.objectStoreNames.contains(STORE_QUEUE)) {
        db.createObjectStore(STORE_QUEUE, { keyPath: "id", autoIncrement: true });
      }
    };
    req.onsuccess = () => {
      const db = req.result;
      try {
        if (typeof localStorage !== "undefined" && localStorage.getItem("tracktv_swr_ver") !== SWR_SCHEMA_VER) {
          localStorage.setItem("tracktv_swr_ver", SWR_SCHEMA_VER);
          if (db.objectStoreNames.contains(STORE_CACHE)) {
            const tx = db.transaction(STORE_CACHE, "readwrite");
            tx.objectStore(STORE_CACHE).clear();
            tx.oncomplete = () => resolve(db);
            tx.onerror = () => resolve(db);
            return;
          }
        }
      } catch {
        // ignore storage errors
      }
      resolve(db);
    };
    req.onerror = () => reject(req.error);
  });
  return dbPromise;
}

export function requestPersistentStorage(): void {
  if (typeof navigator !== "undefined" && navigator.storage?.persist) {
    navigator.storage.persist().catch(() => {});
  }
}

export function getMemCacheEntry<T>(key: string): CacheRecord<T> | null {
  const hit = memCache.get(key);
  if (!hit) return null;
  // Refresh LRU position
  memCache.delete(key);
  memCache.set(key, hit);
  return hit as CacheRecord<T>;
}

export function getMemCached<T>(key: string): T | null {
  return getMemCacheEntry<T>(key)?.data ?? null;
}

export async function getIdbCacheEntry<T>(key: string): Promise<CacheRecord<T> | null> {
  const mem = getMemCacheEntry<T>(key);
  if (mem !== null) return mem;
  try {
    const db = await openDB();
    return await new Promise<CacheRecord<T> | null>((resolve) => {
      const tx = db.transaction(STORE_CACHE, "readonly");
      const req = tx.objectStore(STORE_CACHE).get(key);
      req.onsuccess = () => {
        const rec = req.result as CacheRecord<T> | undefined;
        if (rec) {
          setMemCached(key, rec.data, rec.etag, rec.updatedAt);
          resolve(rec);
        } else {
          resolve(null);
        }
      };
      req.onerror = () => resolve(null);
    });
  } catch {
    return null;
  }
}

export async function getIdbCached<T>(key: string): Promise<T | null> {
  return (await getIdbCacheEntry<T>(key))?.data ?? null;
}

export function setMemCached<T>(key: string, data: T, etag?: string, updatedAt = Date.now()): void {
  if (memCache.has(key)) memCache.delete(key);
  memCache.set(key, { key, data, etag, updatedAt });
  if (memCache.size > MAX_MEM_ENTRIES) {
    const oldest = memCache.keys().next().value;
    if (oldest !== undefined) memCache.delete(oldest);
  }
}

export async function setCached<T>(key: string, data: T, etag?: string): Promise<void> {
  const now = Date.now();
  setMemCached(key, data, etag, now);
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    tx.objectStore(STORE_CACHE).put({ key, data, etag, updatedAt: now } satisfies CacheRecord<T>);
  } catch {
    // Ignore IDB quota/privacy errors
  }
}

export async function touchCachedTimestamp(key: string): Promise<void> {
  const now = Date.now();
  const mem = memCache.get(key);
  if (mem) {
    mem.updatedAt = now;
  }
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    const store = tx.objectStore(STORE_CACHE);
    const req = store.get(key);
    req.onsuccess = () => {
      const rec = req.result as CacheRecord | undefined;
      if (rec) {
        rec.updatedAt = now;
        store.put(rec);
      }
    };
  } catch {
    // Ignore
  }
}

export async function invalidateCachePrefixes(prefixes: string | string[]): Promise<void> {
  const list = Array.isArray(prefixes) ? prefixes : [prefixes];
  if (list.length === 0) return;
  for (const k of Array.from(memCache.keys())) {
    if (list.some((p) => k.startsWith(p))) memCache.delete(k);
  }
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    const store = tx.objectStore(STORE_CACHE);
    const req = store.openCursor();
    req.onsuccess = () => {
      const cursor = req.result;
      if (!cursor) return;
      const keyStr = String(cursor.key);
      if (list.some((p) => keyStr.startsWith(p))) {
        cursor.delete();
      }
      cursor.continue();
    };
  } catch {
    // Ignore
  }
}

export async function invalidateCachePrefix(prefix: string): Promise<void> {
  return invalidateCachePrefixes([prefix]);
}

export async function markCachePrefixesStale(prefixes: string | string[]): Promise<void> {
  const list = Array.isArray(prefixes) ? prefixes : [prefixes];
  if (list.length === 0) return;
  for (const [k, rec] of memCache.entries()) {
    if (list.some((p) => k.startsWith(p))) {
      rec.updatedAt = 0;
    }
  }
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    const store = tx.objectStore(STORE_CACHE);
    const req = store.openCursor();
    req.onsuccess = () => {
      const cursor = req.result;
      if (!cursor) return;
      const keyStr = String(cursor.key);
      if (list.some((p) => keyStr.startsWith(p))) {
        const rec = cursor.value as CacheRecord;
        rec.updatedAt = 0;
        cursor.update(rec);
      }
      cursor.continue();
    };
  } catch {
    // Ignore
  }
}

export function subscribeCacheUpdated(
  urlOrPrefix: string,
  onUpdate: (url: string, data: unknown) => void
): () => void {
  const handler = (e: Event) => {
    const detail = (e as CustomEvent<{ url: string; data: unknown }>).detail;
    if (detail && detail.url.startsWith(urlOrPrefix)) {
      onUpdate(detail.url, detail.data);
    }
  };
  window.addEventListener("tracktv:cache-updated", handler);
  return () => window.removeEventListener("tracktv:cache-updated", handler);
}

export async function getBrowserStorageStats(): Promise<{
  persisted: boolean;
  usageBytes: number;
  quotaBytes: number;
  idbEntries: number;
}> {
  let persisted = false;
  let usageBytes = 0;
  let quotaBytes = 0;
  let idbEntries = 0;
  try {
    if (navigator.storage?.persisted) {
      persisted = await navigator.storage.persisted();
    }
    if (navigator.storage?.estimate) {
      const est = await navigator.storage.estimate();
      usageBytes = est.usage ?? 0;
      quotaBytes = est.quota ?? 0;
    }
    const db = await openDB();
    idbEntries = await new Promise<number>((resolve) => {
      const tx = db.transaction(STORE_CACHE, "readonly");
      const req = tx.objectStore(STORE_CACHE).count();
      req.onsuccess = () => resolve(req.result || 0);
      req.onerror = () => resolve(0);
    });
  } catch {
    // ignore
  }
  return { persisted, usageBytes, quotaBytes, idbEntries };
}

export async function clearAllClientCache(): Promise<void> {
  memCache.clear();
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    tx.objectStore(STORE_CACHE).clear();
  } catch {
    // Ignore
  }
}

export async function clearOfflineQueue(): Promise<void> {
  try {
    const db = await openDB();
    await new Promise<void>((resolve) => {
      const tx = db.transaction(STORE_QUEUE, "readwrite");
      tx.objectStore(STORE_QUEUE).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    });
    window.dispatchEvent(new CustomEvent("tracktv:queue-changed"));
  } catch {
    // Ignore
  }
}

export function dedupeInflight<T>(key: string, fn: () => Promise<T>): Promise<T> {
  const existing = inflight.get(key) as Promise<T> | undefined;
  if (existing) return existing;
  const p = fn().finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

export async function enqueueOfflineMutation(path: string, method: string, body?: string): Promise<void> {
  try {
    const db = await openDB();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_QUEUE, "readwrite");
      tx.objectStore(STORE_QUEUE).add({
        userId: activeQueueUserId ?? undefined,
        path,
        method,
        body,
        createdAt: Date.now(),
      } satisfies QueuedMutation);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    window.dispatchEvent(new CustomEvent("tracktv:queue-changed"));
  } catch {
    // Ignore
  }
}

export async function listOfflineMutations(userId?: number): Promise<QueuedMutation[]> {
  try {
    const db = await openDB();
    return await new Promise<QueuedMutation[]>((resolve) => {
      const tx = db.transaction(STORE_QUEUE, "readonly");
      const req = tx.objectStore(STORE_QUEUE).getAll();
      req.onsuccess = () => {
        const all = (req.result as QueuedMutation[]) || [];
        if (typeof userId === "number") {
          resolve(all.filter((m) => m.userId === userId));
        } else {
          resolve(all);
        }
      };
      req.onerror = () => resolve([]);
    });
  } catch {
    return [];
  }
}

export async function removeOfflineMutation(id: number): Promise<void> {
  try {
    const db = await openDB();
    await new Promise<void>((resolve) => {
      const tx = db.transaction(STORE_QUEUE, "readwrite");
      tx.objectStore(STORE_QUEUE).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    });
    window.dispatchEvent(new CustomEvent("tracktv:queue-changed"));
  } catch {
    // Ignore
  }
}

export function triggerHaptic(ms = 10): void {
  if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
    try {
      navigator.vibrate(ms);
    } catch {
      // Ignore
    }
  }
}

export function updateAppBadge(count: number): void {
  const nav = navigator as Navigator & {
    setAppBadge?: (c?: number) => Promise<void>;
    clearAppBadge?: () => Promise<void>;
  };
  if (count > 0 && typeof nav.setAppBadge === "function") {
    nav.setAppBadge(count).catch(() => {});
  } else if (count <= 0 && typeof nav.clearAppBadge === "function") {
    nav.clearAppBadge().catch(() => {});
  }
}
