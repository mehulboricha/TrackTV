import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useScrollLock } from "../hooks/useScrollLock";
import {
  Activity,
  BarChart3,
  Bookmark,
  Calendar,
  ChevronDown,
  Clock,
  Compass,
  Database,
  Download,
  Eye,
  EyeOff,
  Film,
  Globe,
  Keyboard,
  ListPlus,
  Loader2,
  LogOut,
  Menu,
  Play,
  Search,
  Server,
  Shield,
  Sparkles,
  Tv,
  Upload,
  User as UserIcon,
  Users,
  X,
} from "lucide-react";
import { api, imageProxyUrl, MediaSummary, SearchResponse, UserProfile } from "../api/client";
import { Logo } from "./Logo";

interface NavbarProps {
  user: UserProfile;
  country: string;
  onCountryChange: (c: string) => void;
  searchInputRef: React.RefObject<HTMLInputElement | null>;
  onOpenShortcuts: () => void;
  onToggleSpoilerShield: () => void;
  onLogout: () => void;
  canInstallPwa: boolean;
  onInstallPwa: () => void;
  closeDropdownSignal: number;
}

const COUNTRIES = ["IN", "US", "GB", "CA", "AU", "DE", "JP"];
const RECENT_SEARCHES_KEY = "tracktv_recent_searches";

type SearchFilter = "all" | "tv" | "movie" | "local";

function loadRecentSearches(): MediaSummary[] {
  try {
    const raw = localStorage.getItem(RECENT_SEARCHES_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.slice(0, 5) : [];
  } catch {
    return [];
  }
}

export function Navbar({
  user,
  country,
  onCountryChange,
  searchInputRef,
  onOpenShortcuts,
  onToggleSpoilerShield,
  onLogout,
  canInstallPwa,
  onInstallPwa,
  closeDropdownSignal,
}: NavbarProps) {
  const [query, setQuery] = useState("");
  const [searchFilter, setSearchFilter] = useState<SearchFilter>("all");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [loadingLocal, setLoadingLocal] = useState(false);
  const [loadingRemote, setLoadingRemote] = useState(false);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [recentItems, setRecentItems] = useState<MediaSummary[]>(() => loadRecentSearches());
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [moreSheetOpen, setMoreSheetOpen] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const userMenuRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useScrollLock(moreSheetOpen);

  useEffect(() => {
    setOpen(false);
    setUserMenuOpen(false);
    setMoreSheetOpen(false);
  }, [closeDropdownSignal, location.pathname]);

  useEffect(() => {
    const onClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults(null);
      setLoadingLocal(false);
      setLoadingRemote(false);
      return;
    }

    let cancelled = false;
    setLoadingLocal(true);
    api
      .search(trimmed, true)
      .then((res) => {
        if (!cancelled) {
          setResults((prev) => ({
            ...res,
            remote_results: prev?.query === res.query ? prev.remote_results : [],
          }));
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoadingLocal(false);
      });

    setLoadingRemote(true);
    const timer = window.setTimeout(() => {
      api
        .search(trimmed, false)
        .then((res) => {
          if (!cancelled) setResults(res);
        })
        .catch(() => {})
        .finally(() => {
          if (!cancelled) setLoadingRemote(false);
        });
    }, 320);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  useEffect(() => {
    setActiveIndex(-1);
  }, [query, searchFilter, open]);

  const goToItem = (item: MediaSummary) => {
    setRecentItems((prev) => {
      const next = [
        item,
        ...prev.filter((p) => !(p.tmdb_id === item.tmdb_id && p.media_type === item.media_type)),
      ].slice(0, 5);
      try {
        localStorage.setItem(RECENT_SEARCHES_KEY, JSON.stringify(next));
      } catch {
        // ignore storage quota
      }
      return next;
    });
    setOpen(false);
    setQuery("");
    setActiveIndex(-1);
    navigate(`/${item.media_type}/${item.tmdb_id}`);
  };

  const filterList = (items: MediaSummary[] | undefined) => {
    if (!items) return [];
    if (searchFilter === "tv" || searchFilter === "movie") {
      return items.filter((item) => item.media_type === searchFilter);
    }
    return items;
  };

  const visibleLocal = filterList(results?.local_results);
  const visibleRemote = searchFilter === "local" ? [] : filterList(results?.remote_results).slice(0, 8);
  const keyboardSelectable =
    query.trim().length > 0 ? [...visibleLocal, ...visibleRemote] : recentItems;

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      if (!keyboardSelectable.length) return;
      e.preventDefault();
      setOpen(true);
      setActiveIndex((idx) => (idx + 1) % keyboardSelectable.length);
    } else if (e.key === "ArrowUp") {
      if (!keyboardSelectable.length) return;
      e.preventDefault();
      setOpen(true);
      setActiveIndex((idx) => (idx <= 0 ? keyboardSelectable.length - 1 : idx - 1));
    } else if (e.key === "Enter" && open && keyboardSelectable.length > 0) {
      e.preventDefault();
      const target = keyboardSelectable[activeIndex >= 0 ? activeIndex : 0];
      if (target) goToItem(target);
    }
  };

  const navLinkClass = (path: string) =>
    `inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 rounded-lg px-3 py-1.5 text-[13px] font-medium transition ${
      location.pathname === path
        ? "bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/30"
        : "text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
    }`;

  const mobileTabClass = (path: string) =>
    `flex flex-1 flex-col items-center justify-center gap-0.5 py-1.5 text-[10px] font-semibold transition active:scale-95 ${
      location.pathname === path ? "text-amber-400" : "text-zinc-400"
    }`;
  const isSecondaryRoute = ![
    "/",
    "/up-next",
    "/picks",
    "/library",
  ].includes(location.pathname);

  return (
    <>
      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#090A0F]/96 md:bg-[#090A0F]/92 md:backdrop-blur-xl pt-[env(safe-area-inset-top)]">
        {/* Tier 1: Brand + Spacious Command Search Bar + Region/Controls/Profile */}
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-4 gap-y-2.5 px-4 py-2.5 sm:px-6 md:flex-nowrap">
          <Link to="/" className="order-1 shrink-0">
            <Logo />
          </Link>

          {/* Global Instant Dual-Mode Command Search (Full-width on mobile, spacious centered bar on tablet/desktop) */}
          <div
            ref={containerRef}
            className="order-3 relative w-full md:order-2 md:flex-1 md:max-w-2xl"
          >
            <div className="relative flex items-center">
              <Search className="pointer-events-none absolute left-4 h-4 w-4 text-amber-400/80" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onFocus={() => setOpen(true)}
                onKeyDown={handleSearchKeyDown}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setOpen(true);
                }}
                placeholder="Search shows or movies..."
                className="h-10 md:h-11 w-full rounded-2xl border border-white/12 bg-[#11141D]/95 pl-11 pr-20 text-sm text-white placeholder-zinc-400 shadow-inner shadow-black/30 transition focus:border-amber-400/70 focus:bg-[#141824] focus:outline-none focus:ring-2 focus:ring-amber-400/20"
              />
              <div className="absolute right-3 flex items-center gap-1.5">
                {(loadingLocal || loadingRemote) && query.trim().length > 0 && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-400" />
                )}
                {query ? (
                  <button
                    type="button"
                    onClick={() => {
                      setQuery("");
                      setResults(null);
                      searchInputRef.current?.focus();
                    }}
                    className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                    aria-label="Clear search"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                ) : (
                  <kbd className="pointer-events-none hidden sm:inline-flex items-center rounded-md border border-white/15 bg-white/[0.06] px-2 py-0.5 font-mono-tech text-[11px] text-zinc-300">
                    /
                  </kbd>
                )}
              </div>
            </div>

            {open && (
              <div className="absolute left-0 right-0 top-full z-50 mt-2 max-h-[75vh] overflow-y-auto rounded-2xl border border-white/12 bg-[#11141D]/98 p-2.5 shadow-[0_24px_64px_rgba(0,0,0,0.75)] backdrop-blur-xl">
                {query.trim().length > 0 ? (
                  <>
                    {/* Filter Pills */}
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] px-1.5 pb-2">
                      <div className="flex items-center gap-1">
                        {(
                          [
                            { id: "all", label: "All", icon: null },
                            { id: "tv", label: "TV Shows", icon: Tv },
                            { id: "movie", label: "Movies", icon: Film },
                            { id: "local", label: "Cached Only", icon: Database },
                          ] as const
                        ).map((tab) => {
                          const Icon = tab.icon;
                          const active = searchFilter === tab.id;
                          return (
                            <button
                              key={tab.id}
                              type="button"
                              onClick={() => setSearchFilter(tab.id)}
                              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                                active
                                  ? "bg-amber-400/20 text-amber-300 ring-1 ring-amber-400/40"
                                  : "text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
                              }`}
                            >
                              {Icon && <Icon className="h-3 w-3" />}
                              {tab.label}
                            </button>
                          );
                        })}
                      </div>
                      <span className="hidden sm:inline font-mono-tech text-[10px] text-zinc-500">
                        ↑↓ navigate · ↵ open
                      </span>
                    </div>

                    {visibleLocal.length > 0 && (
                      <div className="mb-2">
                        <div className="flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                          <span className="flex items-center gap-1.5">
                            <Database className="h-3 w-3" />{" "}
                            {user.debug_mode ? "Instant Local Cache (0 API Calls)" : "Saved & Recently Viewed"}
                          </span>
                          {user.debug_mode && (
                            <span className="font-mono-tech text-[10px] text-zinc-500">SQLite FTS5</span>
                          )}
                        </div>
                        {visibleLocal.map((item, idx) => (
                          <SearchResultRow
                            key={`local-${item.media_type}-${item.tmdb_id}`}
                            item={item}
                            highlighted={idx === activeIndex}
                            onSelect={goToItem}
                          />
                        ))}
                      </div>
                    )}

                    {searchFilter !== "local" && (
                      <div>
                        <div className="flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-400">
                          <span className="flex items-center gap-1.5">
                            <Sparkles className="h-3 w-3" /> TMDB Catalog
                          </span>
                          {loadingRemote && <span className="text-[10px] text-zinc-400">Searching...</span>}
                        </div>

                        {results?.notice && (
                          <p className="mx-3 mb-2 rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                            {results.notice}
                          </p>
                        )}

                        {visibleRemote.length > 0 ? (
                          visibleRemote.map((item, idx) => (
                            <SearchResultRow
                              key={`remote-${item.media_type}-${item.tmdb_id}`}
                              item={item}
                              highlighted={visibleLocal.length + idx === activeIndex}
                              onSelect={goToItem}
                            />
                          ))
                        ) : !loadingLocal &&
                          !loadingRemote &&
                          visibleLocal.length === 0 ? (
                          <div className="px-4 py-6 text-center text-sm text-zinc-400">
                            No matching {searchFilter === "tv" ? "TV shows" : searchFilter === "movie" ? "movies" : "titles"} found for "{query.trim()}".
                          </div>
                        ) : null}
                      </div>
                    )}

                    {searchFilter === "local" && !loadingLocal && visibleLocal.length === 0 && (
                      <div className="px-4 py-6 text-center text-sm text-zinc-400">
                        No cached local matches for "{query.trim()}". Switch to <button type="button" onClick={() => setSearchFilter("all")} className="text-amber-300 underline">All</button> to query TMDB.
                      </div>
                    )}
                  </>
                ) : (
                  <div className="space-y-3 p-1">
                    {recentItems.length > 0 && (
                      <div>
                        <div className="flex items-center justify-between px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                          <span className="flex items-center gap-1.5">
                            <Clock className="h-3 w-3 text-amber-400" /> Recently Opened
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setRecentItems([]);
                              localStorage.removeItem(RECENT_SEARCHES_KEY);
                            }}
                            className="text-[10px] font-medium text-zinc-500 hover:text-zinc-300"
                          >
                            Clear
                          </button>
                        </div>
                        {recentItems.map((item, idx) => (
                          <SearchResultRow
                            key={`recent-${item.media_type}-${item.tmdb_id}`}
                            item={item}
                            highlighted={idx === activeIndex}
                            onSelect={goToItem}
                          />
                        ))}
                      </div>
                    )}

                    <div>
                      <div className="px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                        Quick Jump
                      </div>
                      <div className="mt-1 grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                        {[
                          { to: "/up-next", label: "Up Next", icon: Play },
                          { to: "/picks", label: "Tonight's Pick", icon: Sparkles },
                          { to: "/library", label: "My Library", icon: Bookmark },
                          { to: "/calendar", label: "Calendar", icon: Calendar },
                        ].map((qlink) => {
                          const Icon = qlink.icon;
                          return (
                            <button
                              key={qlink.to}
                              type="button"
                              onClick={() => {
                                setOpen(false);
                                navigate(qlink.to);
                              }}
                              className="flex items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-2 text-xs font-medium text-zinc-200 transition hover:border-amber-400/40 hover:bg-amber-400/10 hover:text-amber-200"
                            >
                              <Icon className="h-3.5 w-3.5 text-amber-400" />
                              <span className="truncate">{qlink.label}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Region, Spoiler Shield & User Menu */}
          <div className="order-2 md:order-3 flex items-center gap-1.5 shrink-0">
            <div className="hidden sm:flex items-center gap-1 rounded-xl border border-white/10 bg-[#11141D] px-2 py-1.5 text-xs text-zinc-300">
              <Globe className="h-3.5 w-3.5 text-amber-400" />
              <select
                value={country}
                onChange={(e) => onCountryChange(e.target.value)}
                aria-label="OTT streaming region"
                className="bg-transparent font-mono-tech text-xs font-medium text-zinc-200 focus:outline-none cursor-pointer"
              >
                {COUNTRIES.map((c) => (
                  <option key={c} value={c} className="bg-[#11141D] text-white">
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={onToggleSpoilerShield}
              className={`hidden sm:flex items-center gap-1.5 rounded-xl border p-2 text-xs font-medium transition ${
                user.spoiler_shield
                  ? "border-sky-400/40 bg-sky-400/15 text-sky-200"
                  : "border-white/10 bg-[#11141D] text-zinc-400 hover:text-white"
              }`}
              title="Toggle Spoiler Shield on unwatched episodes"
            >
              {user.spoiler_shield ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            </button>

            <button
              onClick={onOpenShortcuts}
              className="hidden xl:flex items-center justify-center rounded-xl border border-white/10 bg-[#11141D] p-2 text-zinc-400 transition hover:border-amber-400/40 hover:text-amber-300"
              title="Keyboard shortcuts (?)"
              aria-label="Keyboard shortcuts"
            >
              <Keyboard className="h-4 w-4" />
            </button>

            <div ref={userMenuRef} className="relative">
              <button
                onClick={() => setUserMenuOpen((o) => !o)}
                className="flex items-center gap-2 rounded-xl border border-white/10 bg-[#11141D] py-1 pl-1.5 pr-2 text-xs transition hover:border-amber-400/40"
              >
                <span
                  className="flex h-6 w-6 items-center justify-center rounded-lg text-[10px] font-bold text-zinc-950"
                  style={{ backgroundColor: user.avatar_color }}
                >
                  {user.display_name.slice(0, 2).toUpperCase()}
                </span>
                <span className="hidden sm:inline font-medium text-zinc-100 max-w-20 truncate">
                  {user.display_name}
                </span>
                <ChevronDown className="h-3.5 w-3.5 text-zinc-400" />
              </button>

              {userMenuOpen && (
                <div className="absolute right-0 top-full mt-2 w-60 overflow-hidden rounded-2xl border border-white/10 bg-[#11141D]/98 p-1.5 shadow-2xl backdrop-blur-xl">
                  <div className="border-b border-white/[0.07] px-3 py-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-white">
                      {user.display_name}
                      {user.role === "admin" && <Shield className="h-3 w-3 text-amber-400" />}
                    </div>
                    <div className="font-mono-tech text-[11px] text-zinc-400">@{user.username}</div>
                  </div>
                  <Link
                    to="/integrations"
                    className="mt-1 flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-zinc-200 hover:bg-white/[0.06]"
                  >
                    <Server className="h-3.5 w-3.5 text-amber-400" />
                    Media Servers (Plex/Jellyfin)
                  </Link>
                  <Link
                    to="/profile"
                    className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-zinc-200 hover:bg-white/[0.06]"
                  >
                    <UserIcon className="h-3.5 w-3.5 text-amber-400" />
                    Profile & Security
                  </Link>
                  {canInstallPwa && (
                    <button
                      onClick={() => {
                        setUserMenuOpen(false);
                        onInstallPwa();
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs text-emerald-300 hover:bg-emerald-500/10"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Install TrackTV App
                    </button>
                  )}
                  {user.role === "admin" && (
                    <>
                      <Link
                        to="/admin"
                        className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-zinc-200 hover:bg-white/[0.06]"
                      >
                        <Users className="h-3.5 w-3.5 text-amber-400" />
                        Admin Controls
                      </Link>
                      <Link
                        to="/cache"
                        className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-zinc-200 hover:bg-white/[0.06]"
                      >
                        <Activity className="h-3.5 w-3.5 text-sky-400" />
                        Cache Lab
                      </Link>
                    </>
                  )}
                  <button
                    onClick={onLogout}
                    className="mt-1 flex w-full items-center gap-2 rounded-xl border-t border-white/[0.07] px-3 py-2 text-xs text-red-300 hover:bg-red-500/10"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Switch Profile / Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Tier 2 (Desktop): Spacious Cinema Navigation Rail */}
        <div className="hidden lg:block border-t border-white/[0.05] bg-[#0B0D14]/70">
          <nav
            aria-label="Primary navigation"
            className="mx-auto flex max-w-7xl items-center justify-between px-6 py-1.5"
          >
            <div className="flex items-center gap-1">
              <Link to="/" className={navLinkClass("/")}>
                <Compass className="h-3.5 w-3.5" />
                Discover
              </Link>
              <Link to="/up-next" className={navLinkClass("/up-next")}>
                <Play className="h-3.5 w-3.5" />
                Up Next
              </Link>
              <Link to="/picks" className={navLinkClass("/picks")}>
                <Sparkles className="h-3.5 w-3.5" />
                Picks
              </Link>
              <Link to="/library" className={navLinkClass("/library")}>
                <Bookmark className="h-3.5 w-3.5" />
                Library
              </Link>

              <span className="mx-2 h-4 w-px bg-white/10" aria-hidden="true" />

              <Link to="/lists" className={navLinkClass("/lists")}>
                <ListPlus className="h-3.5 w-3.5" />
                Lists
              </Link>
              <Link to="/calendar" className={navLinkClass("/calendar")}>
                <Calendar className="h-3.5 w-3.5" />
                Calendar
              </Link>
              <Link to="/stats" className={navLinkClass("/stats")}>
                <BarChart3 className="h-3.5 w-3.5" />
                Stats
              </Link>
              <Link to="/import" className={navLinkClass("/import")}>
                <Upload className="h-3.5 w-3.5" />
                Import
              </Link>
            </div>

            <div className="flex items-center gap-2 text-[11px] text-zinc-500">
              {user.role === "admin" && user.debug_mode && (
                <Link
                  to="/cache"
                  className={`inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono-tech transition ${
                    location.pathname === "/cache"
                      ? "bg-sky-400/15 text-sky-300"
                      : "text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-200"
                  }`}
                >
                  <Activity className="h-3 w-3 text-sky-400" />
                  Cache Lab
                </Link>
              )}
              <Link
                to="/integrations"
                className={`inline-flex items-center gap-1 rounded-md px-2 py-1 transition ${
                  location.pathname === "/integrations"
                    ? "bg-amber-400/15 text-amber-300"
                    : "text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-200"
                }`}
              >
                <Server className="h-3 w-3 text-amber-400" />
                Scrobble
              </Link>
            </div>
          </nav>
        </div>
      </header>

      {/* Mobile-First Fixed Bottom Navigation Bar */}
      <nav className="fixed bottom-0 inset-x-0 z-40 flex lg:hidden items-center border-t border-white/10 bg-[#090A0F]/96 px-2 pb-[max(0.35rem,env(safe-area-inset-bottom))] pt-1">
        {(
          [
            { path: "/", label: "Discover", icon: <Compass className="h-5 w-5" /> },
            { path: "/up-next", label: "Up Next", icon: <Play className="h-5 w-5" /> },
            { path: "/picks", label: "Picks", icon: <Sparkles className="h-5 w-5" /> },
            { path: "/library", label: "Library", icon: <Bookmark className="h-5 w-5" /> },
          ] as const
        ).map((tab) => (
          <Link
            key={tab.path}
            to={tab.path}
            onClick={(e) => {
              if (location.pathname === tab.path && window.scrollY > 24) {
                e.preventDefault();
                window.scrollTo({ top: 0, behavior: "smooth" });
              }
            }}
            className={mobileTabClass(tab.path)}
          >
            {tab.icon}
            <span>{tab.label}</span>
          </Link>
        ))}
        <button
          type="button"
          onClick={() => setMoreSheetOpen((o) => !o)}
          className={`flex flex-1 flex-col items-center justify-center gap-0.5 py-1.5 text-[10px] font-semibold transition active:scale-95 ${
            moreSheetOpen || isSecondaryRoute ? "text-amber-400" : "text-zinc-400"
          }`}
        >
          <Menu className="h-5 w-5" />
          <span>More</span>
        </button>
      </nav>

      {/* Mobile More Drawer */}
      {moreSheetOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-end bg-black/70 backdrop-blur-sm lg:hidden"
          onClick={() => setMoreSheetOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full rounded-t-3xl border-t border-white/10 bg-[#11141D] p-5 pb-[max(1.5rem,env(safe-area-inset-bottom))] space-y-3"
          >
            <div
              onTouchStart={(e) => {
                if (e.touches.length === 1) (e.currentTarget as HTMLDivElement).dataset.sy = String(e.touches[0].clientY);
              }}
              onTouchEnd={(e) => {
                const sy = Number((e.currentTarget as HTMLDivElement).dataset.sy || "");
                if (sy && e.changedTouches.length === 1 && e.changedTouches[0].clientY - sy >= 56) {
                  setMoreSheetOpen(false);
                }
              }}
              className="flex items-center justify-between border-b border-white/10 pb-2"
            >
              <span className="text-sm font-bold text-white">More Tools</span>
              <button onClick={() => setMoreSheetOpen(false)} className="rounded-lg p-1 text-zinc-400">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2.5 text-xs">
              {[
                { to: "/lists", label: "Lists", icon: ListPlus },
                { to: "/calendar", label: "Calendar", icon: Calendar },
                { to: "/stats", label: "Stats", icon: BarChart3 },
                { to: "/import", label: "Import", icon: Upload },
                { to: "/integrations", label: "Servers", icon: Server },
                { to: "/profile", label: "Profile", icon: UserIcon },
                ...(user.role === "admin"
                  ? [
                      { to: "/admin", label: "Admin", icon: Users },
                      { to: "/cache", label: "Cache Lab", icon: Activity },
                    ]
                  : []),
              ].map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className="flex flex-col items-center gap-1.5 rounded-2xl border border-white/10 bg-white/[0.03] p-3 text-zinc-200 hover:border-amber-400/40"
                  >
                    <Icon className="h-5 w-5 text-amber-400" />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function SearchResultRow({
  item,
  highlighted = false,
  onSelect,
}: {
  item: MediaSummary;
  highlighted?: boolean;
  onSelect: (m: MediaSummary) => void;
}) {
  const thumb = imageProxyUrl(item.poster_path, "w185");
  return (
    <button
      type="button"
      onClick={() => onSelect(item)}
      className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition ${
        highlighted
          ? "bg-amber-400/15 ring-1 ring-amber-400/40"
          : "hover:bg-white/[0.06]"
      }`}
    >
      <div className="h-12 w-8 shrink-0 overflow-hidden rounded-md bg-zinc-800">
        {thumb ? (
          <img src={thumb} alt={item.title} className="h-full w-full object-cover" loading="lazy" />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-500">N/A</div>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate text-sm font-medium text-white">{item.title}</span>
          {item.in_library && (
            <span className="shrink-0 rounded bg-amber-400/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
              {item.library_status}
            </span>
          )}
        </div>
        <div className="mt-0.5 flex items-center gap-2 text-xs text-zinc-400">
          <span className="uppercase font-mono-tech text-[10px] text-zinc-300">{item.media_type}</span>
          {item.year && <span>{item.year}</span>}
          {item.vote_average > 0 && <span className="text-amber-300">★ {item.vote_average.toFixed(1)}</span>}
        </div>
      </div>
    </button>
  );
}
