import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Eye, Undo2 } from "lucide-react";
import { api, UserProfile } from "./api/client";
import { AdminPage } from "./components/AdminPage";
import { CacheStatsPage } from "./components/CacheStatsPage";
import { CalendarPage } from "./components/CalendarPage";
import { DetailPage } from "./components/DetailPage";
import { HiddenPage } from "./components/HiddenPage";
import { HomePage } from "./components/HomePage";
import { ImporterPage } from "./components/ImporterPage";
import { IntegrationsPage } from "./components/IntegrationsPage";
import { LibraryPage } from "./components/LibraryPage";
import { ListsPage } from "./components/ListsPage";
import { LoginPage } from "./components/LoginPage";
import { Navbar } from "./components/Navbar";
import { ProfilePage } from "./components/ProfilePage";
import { RecommendationsPage } from "./components/RecommendationsPage";
import { ShortcutModal } from "./components/ShortcutModal";
import { StatsPage } from "./components/StatsPage";
import { UpNextPage } from "./components/UpNextPage";
import { useKeyboardShortcuts } from "./hooks/useKeyboardShortcuts";

export function App() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [country, setCountry] = useState<string>(() => localStorage.getItem("tracktv_country") || "IN");
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [closeDropdownSignal, setCloseDropdownSignal] = useState(0);
  const [markSignal, setMarkSignal] = useState(0);
  const [installPromptEvent, setInstallPromptEvent] = useState<any>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallPromptEvent(e);
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    return () => window.removeEventListener("beforeinstallprompt", onBeforeInstall);
  }, []);

  useEffect(() => {
    api
      .me()
      .then((u) => {
        setUser(u);
        if (!localStorage.getItem("tracktv_country") && u.preferred_country) {
          setCountry(u.preferred_country);
        }
      })
      .catch(() => {
        setUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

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

  if (!user) {
    return (
      <LoginPage
        onSuccess={(signedInUser) => {
          setUser(signedInUser);
          if (!localStorage.getItem("tracktv_country") && signedInUser.preferred_country) {
            setCountry(signedInUser.preferred_country);
          }
        }}
      />
    );
  }

  return (
    <BrowserRouter>
      <div className="min-h-screen bg-[#090A0F] text-zinc-100">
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
        <main className="pb-20 lg:pb-0">
          <Routes>
            <Route path="/" element={<HomePage user={user} />} />
            <Route
              path="/up-next"
              element={<UpNextPage user={user} onUserUpdated={setUser} />}
            />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/lists" element={<ListsPage />} />
            <Route path="/lists/:listId" element={<ListsPage />} />
            <Route path="/hidden" element={<HiddenPage />} />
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
        </main>
        <ShortcutModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
      </div>
    </BrowserRouter>
  );
}

export default App;
