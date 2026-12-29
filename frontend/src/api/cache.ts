/**
 * Client-side multi-layer cache (Memory LRU + IndexedDB SWR) and offline mutation queue.
 * Keeps UI snappy on Raspberry Pi 4 LANs and preserves check-ins/ratings when off-LAN.
 */

const DB_NAME = "tracktv-swr-v2";
const STORE_CACHE = "responses";
const STORE_QUEUE = "offline_queue";
const MAX_MEM_ENTRIES = 120;
const SWR_SCHEMA_VER = "3";

interface CacheRecord<T = unknown> {
  key: string;
  data: T;
  updatedAt: number;
}

export interface QueuedMutation {
  id?: number;
  path: string;
  method: string;
  body?: string;
  createdAt: number;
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

export async function getIdbCached<T>(key: string): Promise<T | null> {
  const mem = getMemCached<T>(key);
  if (mem !== null) return mem;
  try {
    const db = await openDB();
    return await new Promise<T | null>((resolve) => {
      const tx = db.transaction(STORE_CACHE, "readonly");
      const req = tx.objectStore(STORE_CACHE).get(key);
      req.onsuccess = () => {
        const rec = req.result as CacheRecord<T> | undefined;
        if (rec) {
          setMemCached(key, rec.data);
          resolve(rec.data);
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

export function setMemCached<T>(key: string, data: T): void {
  if (memCache.has(key)) memCache.delete(key);
  memCache.set(key, { key, data, updatedAt: Date.now() });
  if (memCache.size > MAX_MEM_ENTRIES) {
    const oldest = memCache.keys().next().value;
    if (oldest !== undefined) memCache.delete(oldest);
  }
}

export async function setCached<T>(key: string, data: T): Promise<void> {
  setMemCached(key, data);
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    tx.objectStore(STORE_CACHE).put({ key, data, updatedAt: Date.now() } satisfies CacheRecord<T>);
  } catch {
    // Ignore IDB quota/privacy errors
  }
}

export async function invalidateCachePrefix(prefix: string): Promise<void> {
  for (const k of Array.from(memCache.keys())) {
    if (k.startsWith(prefix)) memCache.delete(k);
  }
  try {
    const db = await openDB();
    const tx = db.transaction(STORE_CACHE, "readwrite");
    const store = tx.objectStore(STORE_CACHE);
    const req = store.openCursor();
    req.onsuccess = () => {
      const cursor = req.result;
      if (!cursor) return;
      if (String(cursor.key).startsWith(prefix)) {
        cursor.delete();
      }
      cursor.continue();
    };
  } catch {
    // Ignore
  }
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

export async function listOfflineMutations(): Promise<QueuedMutation[]> {
  try {
    const db = await openDB();
    return await new Promise<QueuedMutation[]>((resolve) => {
      const tx = db.transaction(STORE_QUEUE, "readonly");
      const req = tx.objectStore(STORE_QUEUE).getAll();
      req.onsuccess = () => resolve((req.result as QueuedMutation[]) || []);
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
