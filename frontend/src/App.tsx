import { Component, ErrorInfo, lazy, ReactNode, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Eye, RefreshCw, ServerOff, Undo2, WifiOff } from "lucide-react";
import { api, ApiError, flushOfflineMutations, prewarmPersistentCache, UserProfile } from "./api/client";
import {
  clearAllClientCache,
  listOfflineMutations,
  requestPersistentStorage,
  setActiveQueueUserId,
  triggerHaptic,
  updateAppBadge,
} from "./api/cache";
import { HomePage } from "./components/HomePage";
import { LoginPage } from "./components/LoginPage";
import { Logo } from "./components/Logo";
import { Navbar } from "./components/Navbar";
import { ShortcutModal } from "./components/ShortcutModal";
import { CommandPaletteModal } from "./components/CommandPaletteModal";
import { useKeyboardShortcuts } from "./hooks/useKeyboardShortcuts";

class RouteErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  componentDidCatch(_err: Error, _info: ErrorInfo): void {
    // Handled cleanly via fallback UI
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="mx-auto my-16 max-w-md rounded-2xl border border-white/10 bg-[#11141D] p-6 text-center space-y-3">
          <p className="text-base font-semibold text-white">Something went wrong</p>
          <p className="text-xs text-zinc-400">
            A view failed to load. Reloading usually resolves stale app chunks after an update.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
          >
            Reload TrackTV
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const AdminPage = lazy(() => import("./components/AdminPage").then((m) => ({ default: m.AdminPage })));
const CacheStatsPage = lazy(() => import("./components/CacheStatsPage").then((m) => ({ default: m.CacheStatsPage })));
const CalendarPage = lazy(() => import("./components/CalendarPage").then((m) => ({ default: m.CalendarPage })));
const DetailPage = lazy(() => import("./components/DetailPage").then((m) => ({ default: m.DetailPage })));
const ImporterPage = lazy(() => import("./components/ImporterPage").then((m) => ({ default: m.ImporterPage })));
const IntegrationsPage = lazy(() => import("./components/IntegrationsPage").then((m) => ({ default: m.IntegrationsPage })));
const LibraryPage = lazy(() => import("./components/LibraryPage").then((m) => ({ default: m.LibraryPage })));
const ListsPage = lazy(() => import("./components/ListsPage").then((m) => ({ default: m.ListsPage })));
const ProfilePage = lazy(() => import("./components/ProfilePage").then((m) => ({ default: m.ProfilePage })));
const RecommendationsPage = lazy(() => import("./components/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage })));
const StatsPage = lazy(() => import("./components/StatsPage").then((m) => ({ default: m.StatsPage })));
const UpNextPage = lazy(() => import("./components/UpNextPage").then((m) => ({ default: m.UpNextPage })));

export function App() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [serverOffline, setServerOffline] = useState(false);
  const [retryingServer, setRetryingServer] = useState(false);
  const [country, setCountry] = useState<string>(() => localStorage.getItem("tracktv_country") || "IN");
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [closeDropdownSignal, setCloseDropdownSignal] = useState(0);
  const [markSignal, setMarkSignal] = useState(0);
  const [installPromptEvent, setInstallPromptEvent] = useState<any>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const [swRegistration, setSwRegistration] = useState<ServiceWorkerRegistration | null>(null);
  const [wanOffline, setWanOffline] = useState(false);
  const [offlineBannerDismissed, setOfflineBannerDismissed] = useState(false);
  const [browserOffline, setBrowserOffline] = useState(!navigator.onLine);
  const [queuedCount, setQueuedCount] = useState(0);
  const [checkingConn, setCheckingConn] = useState(false);
  const [pullDistance, setPullDistance] = useState(0);
  const [pullRefreshing, setPullRefreshing] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const pullStartYRef = useRef<number | null>(null);
  const pullStartXRef = useRef<number | null>(null);
  const pullDistanceRef = useRef<number>(0);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    requestPersistentStorage();
    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallPromptEvent(e);
    };
    const onSwUpdate = (e: Event) => {
      setSwRegistration((e as CustomEvent<ServiceWorkerRegistration>).detail);
    };
    const syncQueueCount = () => {
      listOfflineMutations().then((items) => setQueuedCount(items.length)).catch(() => {});
    };
    const onOnline = () => {
      setBrowserOffline(false);
      void flushOfflineMutations().then(() => syncQueueCount());
    };
    const onOffline = () => setBrowserOffline(true);

    syncQueueCount();
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("tracktv:sw-update", onSwUpdate);
    window.addEventListener("tracktv:queue-changed", syncQueueCount);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("tracktv:sw-update", onSwUpdate);
      window.removeEventListener("tracktv:queue-changed", syncQueueCount);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  // Swipe-down pull-to-refresh for mobile / installed PWA
  useEffect(() => {
    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length !== 1 || (window.scrollY || document.documentElement.scrollTop || 0) > 2 || pullRefreshing) {
        pullStartYRef.current = null;
        pullStartXRef.current = null;
        pullDistanceRef.current = 0;
        return;
      }
      const target = e.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [role="dialog"], .fixed.inset-0, .modal-backdrop')) {
        pullStartYRef.current = null;
        pullStartXRef.current = null;
        pullDistanceRef.current = 0;
        return;
      }
      let cur = target;
      while (cur && cur !== document.body) {
        if (cur.scrollTop > 0) {
          pullStartYRef.current = null;
          pullStartXRef.current = null;
          pullDistanceRef.current = 0;
          return;
        }
        cur = cur.parentElement;
      }
      pullStartYRef.current = e.touches[0].clientY;
      pullStartXRef.current = e.touches[0].clientX;
      pullDistanceRef.current = 0;
    };

    const onTouchMove = (e: TouchEvent) => {
      if (pullStartYRef.current === null || pullStartXRef.current === null || e.touches.length !== 1) return;
      if ((window.scrollY || document.documentElement.scrollTop || 0) > 2) {
        pullStartYRef.current = null;
        pullStartXRef.current = null;
        pullDistanceRef.current = 0;
        setPullDistance(0);
        return;
      }
      const deltaY = e.touches[0].clientY - pullStartYRef.current;
      const deltaX = e.touches[0].clientX - pullStartXRef.current;
      if (Math.abs(deltaX) > Math.abs(deltaY)) {
        pullStartYRef.current = null;
        pullStartXRef.current = null;
        pullDistanceRef.current = 0;
        setPullDistance(0);
        return;
      }
      if (deltaY > 8) {
        const nextDist = Math.min(110, deltaY * 0.5);
        pullDistanceRef.current = nextDist;
        setPullDistance(nextDist);
      } else {
        pullDistanceRef.current = 0;
        setPullDistance(0);
      }
    };

    const onTouchEnd = () => {
      if (pullStartYRef.current === null) return;
      const finalDist = pullDistanceRef.current;
      pullStartYRef.current = null;
      pullStartXRef.current = null;
      pullDistanceRef.current = 0;
      setPullDistance(0);
      if (finalDist >= 52 && !pullRefreshing) {
        setPullRefreshing(true);
        triggerHaptic(12);
        void clearAllClientCache()
          .then(() => {
            setRefreshNonce((n) => n + 1);
            api.connectivity().then((c) => setWanOffline(c.local_mode)).catch(() => {});
            api.upNext().then((q) => updateAppBadge(q.items.filter((i) => !i.is_upcoming).length)).catch(() => {});
          })
          .finally(() => {
            window.setTimeout(() => setPullRefreshing(false), 350);
          });
      }
    };

    window.addEventListener("touchstart", onTouchStart, { passive: true });
    window.addEventListener("touchmove", onTouchMove, { passive: true });
    window.addEventListener("touchend", onTouchEnd, { passive: true });
    return () => {
      window.removeEventListener("touchstart", onTouchStart);
      window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("touchend", onTouchEnd);
    };
  }, [pullRefreshing]);

  useEffect(() => {
    setActiveQueueUserId(user?.id ?? null);
    if (!user) return;
    api.connectivity().then((c) => setWanOffline(c.local_mode)).catch(() => {});
    if (navigator.onLine) {
      void flushOfflineMutations(user.id).then((n) => {
        if (n > 0) {
          window.dispatchEvent(new CustomEvent("tracktv:queue-changed"));
        }
        api.upNext().then((q) => updateAppBadge(q.items.filter((i) => !i.is_upcoming).length)).catch(() => {});
      });
    } else {
      api.upNext().then((q) => updateAppBadge(q.items.filter((i) => !i.is_upcoming).length)).catch(() => {});
    }
    const w = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    let idleId: number | undefined;
    let timerId: number | undefined;
    const country = user.preferred_country || "IN";
    if (w.requestIdleCallback) {
      idleId = w.requestIdleCallback(() => void prewarmPersistentCache(country), { timeout: 4000 });
    } else {
      timerId = window.setTimeout(() => void prewarmPersistentCache(country), 2500);
    }
    return () => {
      if (idleId !== undefined && w.cancelIdleCallback) w.cancelIdleCallback(idleId);
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, [user]);

  const checkSession = useCallback(async (manual = false) => {
    if (manual) setRetryingServer(true);
    try {
      const u = await api.me();
      setUser(u);
      setServerOffline(false);
      if (!localStorage.getItem("tracktv_country") && u.preferred_country) {
        setCountry(u.preferred_country);
      }
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setUser(null);
        setServerOffline(false);
      } else {
        setServerOffline(true);
      }
    } finally {
      setAuthChecked(true);
      if (manual) setRetryingServer(false);
    }
  }, []);

  useEffect(() => {
    void checkSession(false);
  }, [checkSession]);

  useEffect(() => {
    if (!serverOffline) return;
    const id = window.setInterval(() => {
      void checkSession(false);
    }, 4000);
    const onResume = () => {
      if (document.visibilityState === "visible") {
        void checkSession(false);
      }
    };
    window.addEventListener("online", onResume);
    document.addEventListener("visibilitychange", onResume);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("online", onResume);
      document.removeEventListener("visibilitychange", onResume);
    };
  }, [serverOffline, checkSession]);

  const handleCountryChange = (next: string) => {
    setCountry(next);
    localStorage.setItem("tracktv_country", next);
  };

  const handleLogout = async () => {
    await api.logout().catch(() => {});
    setUser(null);
  };

  const handleStopImpersonate = async () => {
    try {
      const res = await api.stopImpersonate();
      setUser(res.user);
      if (res.user.preferred_country) {
        setCountry(res.user.preferred_country);
        localStorage.setItem("tracktv_country", res.user.preferred_country);
      }
    } catch {
      // ignore
    }
  };

  const handleToggleSpoilerShield = async () => {
    if (!user) return;
    try {
      const updated = await api.updateMe({ spoiler_shield: !user.spoiler_shield });
      setUser(updated);
    } catch {
      // ignore
    }
  };

  useKeyboardShortcuts({
    onFocusSearch: () => searchInputRef.current?.focus(),
    onEscape: () => {
      setShortcutsOpen(false);
      setCloseDropdownSignal((n) => n + 1);
      searchInputRef.current?.blur();
    },
    onMarkWatched: () => setMarkSignal((n) => n + 1),
    onToggleHelp: () => setShortcutsOpen((open) => !open),
  });

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090A0F]">
        <div className="h-10 w-10 animate-spin rounded-full border-2 border-amber-400 border-t-transparent" />
      </div>
    );
  }

  if (serverOffline) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#090A0F] px-6 text-center text-zinc-100">
        <div className="w-full max-w-sm rounded-3xl border border-white/10 bg-[#11141D] p-7 shadow-2xl">
          <div className="mb-5 flex justify-center">
            <Logo />
          </div>
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-amber-500/30 bg-amber-500/10 text-amber-400">
            <ServerOff className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-bold text-white">TrackTV Server Offline</h1>
          <p className="mt-2 text-sm text-zinc-400">
            Can&apos;t reach the TrackTV container right now. Your session is still saved — this page will connect automatically once the server is back up.
          </p>
          <button
            type="button"
            onClick={() => void checkSession(true)}
            disabled={retryingServer}
            className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-amber-400 px-4 py-2.5 text-sm font-semibold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${retryingServer ? "animate-spin" : ""}`} />
            {retryingServer ? "Checking server..." : "Retry Connection"}
          </button>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <LoginPage
        onSuccess={(signedInUser) => {
          setUser(signedInUser);
          setServerOffline(false);
          if (!localStorage.getItem("tracktv_country") && signedInUser.preferred_country) {
            setCountry(signedInUser.preferred_country);
          }
        }}
      />
    );
  }

  return (
      <div className="flex min-h-screen flex-col bg-[#090A0F] text-zinc-100">
        <Navbar
          user={user}
          country={country}
          onCountryChange={handleCountryChange}
          searchInputRef={searchInputRef}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onToggleSpoilerShield={() => void handleToggleSpoilerShield()}
          onLogout={() => void handleLogout()}
          canInstallPwa={Boolean(installPromptEvent)}
          onInstallPwa={() => {
            if (installPromptEvent?.prompt) {
              void installPromptEvent.prompt();
              setInstallPromptEvent(null);
            }
          }}
          closeDropdownSignal={closeDropdownSignal}
        />
        {user.impersonated_by_username && (
          <div className="border-b border-sky-400/30 bg-sky-500/15 px-4 py-2 text-xs text-sky-200">
            <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 sm:px-2">
              <div className="flex items-center gap-2">
                <Eye className="h-3.5 w-3.5 text-sky-300" />
                <span>
                  Impersonating <strong>{user.display_name}</strong>{" "}
                  <span className="font-mono-tech text-sky-300">@{user.username}</span> (signed in from admin{" "}
                  <span className="font-mono-tech">@{user.impersonated_by_username}</span>)
                </span>
              </div>
              <button
                onClick={() => void handleStopImpersonate()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-400 px-3 py-1 text-[11px] font-bold text-zinc-950 transition hover:bg-sky-300"
              >
                <Undo2 className="h-3 w-3" />
                Return to Admin
              </button>
            </div>
          </div>
        )}
        {(browserOffline || (wanOffline && !offlineBannerDismissed)) && (
          <div className="border-b border-amber-400/25 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
            <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <WifiOff className="h-3.5 w-3.5 text-amber-300" />
                <span>
                  {browserOffline
                    ? "Offline Mode · Viewing cached data"
                    : "Internet Offline · Local Mode Active"}
                  {queuedCount > 0 ? ` (${queuedCount} pending check-in${queuedCount === 1 ? "" : "s"} queued)` : ""}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {!browserOffline && (
                  <button
                    type="button"
                    disabled={checkingConn}
                    onClick={async () => {
                      setCheckingConn(true);
                      try {
                        const res = await api.checkConnectivity();
                        setWanOffline(res.local_mode);
                      } finally {
                        setCheckingConn(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-amber-400/30 bg-amber-400/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-400/25"
                  >
                    <RefreshCw className={`h-3 w-3 ${checkingConn ? "animate-spin" : ""}`} />
                    Check Connection
                  </button>
                )}
                {!browserOffline && (
                  <button
                    type="button"
                    onClick={() => setOfflineBannerDismissed(true)}
                    className="text-[11px] text-amber-300/70 hover:text-amber-200"
                  >
                    Dismiss
                  </button>
                )}
              </div>
            </div>
          </div>
        )}
        {(pullDistance > 12 || pullRefreshing) && (
          <div className="pointer-events-none fixed left-1/2 top-16 z-50 -translate-x-1/2 pt-[env(safe-area-inset-top)]">
            <div className="inline-flex items-center gap-2 rounded-full border border-amber-400/40 bg-[#11141D]/95 px-3.5 py-1.5 text-xs font-semibold text-amber-300 shadow-lg">
              <RefreshCw className={`h-3.5 w-3.5 ${pullRefreshing || pullDistance >= 68 ? "animate-spin" : ""}`} />
              {pullRefreshing ? "Refreshing..." : pullDistance >= 68 ? "Release to refresh" : "Pull to refresh"}
            </div>
          </div>
        )}
        <main key={refreshNonce} className="flex-1 pb-20 lg:pb-8">
          <RouteErrorBoundary>
          <Suspense
            fallback={
              <div className="flex min-h-[50vh] items-center justify-center">
                <div className="h-8 w-8 animate-spin rounded-full border-2 border-amber-400 border-t-transparent" />
              </div>
            }
          >
            <Routes>
            <Route path="/" element={<HomePage user={user} />} />
            <Route
              path="/up-next"
              element={<UpNextPage user={user} onUserUpdated={setUser} />}
            />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/lists" element={<ListsPage />} />
            <Route path="/lists/:listId" element={<ListsPage />} />
            <Route path="/hidden" element={<Navigate to="/library?status=Less+Like+This" replace />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/stats" element={<StatsPage />} />
            <Route path="/picks" element={<RecommendationsPage user={user} />} />
            <Route path="/import" element={<ImporterPage user={user} />} />
            <Route path="/integrations" element={<IntegrationsPage />} />
            <Route
              path="/profile"
              element={
                <ProfilePage
                  user={user}
                  onUpdated={(updated) => {
                    setUser(updated);
                    setCountry(updated.preferred_country);
                    localStorage.setItem("tracktv_country", updated.preferred_country);
                  }}
                />
              }
            />
            <Route
              path="/admin"
              element={
                user.role === "admin" ? (
                  <AdminPage
                    currentUser={user}
                    onUserUpdated={setUser}
                    onImpersonated={(impersonatedUser) => {
                      setUser(impersonatedUser);
                      if (impersonatedUser.preferred_country) {
                        setCountry(impersonatedUser.preferred_country);
                        localStorage.setItem("tracktv_country", impersonatedUser.preferred_country);
                      }
                    }}
                  />
                ) : (
                  <Navigate to="/" replace />
                )
              }
            />
            <Route
              path="/cache"
              element={user.role === "admin" ? <CacheStatsPage /> : <Navigate to="/" replace />}
            />
            <Route
              path="/:mediaType/:id"
              element={
                <DetailPage
                  country={country}
                  markSignal={markSignal}
                  user={user}
                  onUserUpdated={setUser}
                />
              }
            />
          </Routes>
          </Suspense>
          </RouteErrorBoundary>
        </main>
        <footer className="border-t border-white/[0.06] px-4 py-5 pb-24 text-center text-[11px] text-zinc-500 lg:pb-6">
          <p>
            Metadata &amp; artwork powered by{" "}
            <a href="https://www.themoviedb.org/" target="_blank" rel="noreferrer" className="text-zinc-400 underline hover:text-amber-300">
              TMDB
            </a>{" "}
            (not endorsed or certified by TMDB). Ratings dataset courtesy of{" "}
            <a href="https://developer.imdb.com/non-commercial-datasets/" target="_blank" rel="noreferrer" className="text-zinc-400 underline hover:text-amber-300">
              IMDb
            </a>
            .
          </p>
        </footer>
        {swRegistration && (
          <div className="fixed bottom-20 right-4 z-50 flex items-center gap-3 rounded-2xl border border-amber-400/40 bg-[#11141D] px-4 py-3 text-xs text-white shadow-xl lg:bottom-5">
            <span>New TrackTV update ready</span>
            <button
              type="button"
              onClick={() => {
                if (!swRegistration.waiting) {
                  window.location.reload();
                  return;
                }
                let reloaded = false;
                const reloadOnce = () => {
                  if (reloaded) return;
                  reloaded = true;
                  window.location.reload();
                };
                navigator.serviceWorker?.addEventListener("controllerchange", reloadOnce, { once: true });
                swRegistration.waiting.postMessage({ type: "SKIP_WAITING" });
                window.setTimeout(reloadOnce, 800);
              }}
              className="rounded-lg bg-amber-400 px-3 py-1 font-semibold text-zinc-950 hover:bg-amber-300"
            >
              Reload
            </button>
          </div>
        )}
        <ShortcutModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
        <CommandPaletteModal
          open={commandOpen}
          onClose={() => setCommandOpen(false)}
          onRefreshApp={() => {
            void clearAllClientCache().then(() => setRefreshNonce((n) => n + 1));
          }}
        />
      </div>
  );
}

export default App;
