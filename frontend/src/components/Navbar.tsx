import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bookmark,
  Calendar,
  ChevronDown,
  Compass,
  Database,
  Download,
  Eye,
  EyeOff,
  Globe,
  Keyboard,
  ListPlus,
  LogOut,
  Menu,
  Play,
  Search,
  Server,
  Shield,
  Sparkles,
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
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [loadingLocal, setLoadingLocal] = useState(false);
  const [loadingRemote, setLoadingRemote] = useState(false);
  const [open, setOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [moreSheetOpen, setMoreSheetOpen] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const userMenuRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const location = useLocation();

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

  const goToItem = (item: MediaSummary) => {
    setOpen(false);
    setQuery("");
    navigate(`/${item.media_type}/${item.tmdb_id}`);
  };

  const navLinkClass = (path: string) =>
    `flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium transition ${
      location.pathname === path
        ? "bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/30"
        : "text-zinc-400 hover:bg-white/5 hover:text-zinc-100"
    }`;

  const mobileTabClass = (path: string) =>
    `flex flex-1 flex-col items-center justify-center gap-0.5 py-1.5 text-[10px] font-semibold transition ${
      location.pathname === path ? "text-amber-400" : "text-zinc-400"
    }`;

  return (
    <>
      <header className="sticky top-0 z-40 border-b border-white/[0.07] bg-[#090A0F]/90 backdrop-blur-xl pt-[env(safe-area-inset-top)]">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Link to="/" className="shrink-0">
              <Logo />
            </Link>
            <nav className="hidden lg:flex items-center gap-0.5">
              <Link to="/" className={navLinkClass("/")}>
                <Compass className="h-4 w-4" />
                Discover
              </Link>
              <Link to="/up-next" className={navLinkClass("/up-next")}>
                <Play className="h-4 w-4" />
                Up Next
              </Link>
              <Link to="/picks" className={navLinkClass("/picks")}>
                <Sparkles className="h-4 w-4" />
                Picks
              </Link>
              <Link to="/library" className={navLinkClass("/library")}>
                <Bookmark className="h-4 w-4" />
                Library
              </Link>
              <Link to="/lists" className={navLinkClass("/lists")}>
                <ListPlus className="h-4 w-4" />
                Lists
              </Link>
              <Link to="/calendar" className={navLinkClass("/calendar")}>
                <Calendar className="h-4 w-4" />
                Calendar
              </Link>
              <Link to="/stats" className={navLinkClass("/stats")}>
                <BarChart3 className="h-4 w-4" />
                Stats
              </Link>
              <Link to="/import" className={navLinkClass("/import")}>
                <Upload className="h-4 w-4" />
                Import
              </Link>
            </nav>
          </div>

          {/* Global Instant Dual-Mode Search */}
          <div ref={containerRef} className="relative flex-1 max-w-md">
            <div className="relative flex items-center">
              <Search className="pointer-events-none absolute left-3.5 h-4 w-4 text-zinc-400" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onFocus={() => setOpen(true)}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setOpen(true);
                }}
                placeholder="Search shows, movies..."
                className="w-full rounded-xl border border-white/10 bg-[#11141D] py-2 pl-10 pr-10 text-sm text-white placeholder-zinc-500 transition focus:border-amber-400/60 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
              />
              {query ? (
                <button
                  onClick={() => {
                    setQuery("");
                    setResults(null);
                    searchInputRef.current?.focus();
                  }}
                  className="absolute right-2.5 rounded p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                  aria-label="Clear search"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              ) : (
                <kbd className="pointer-events-none absolute right-2.5 hidden sm:inline-block rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono-tech text-[11px] text-zinc-400">
                  /
                </kbd>
              )}
            </div>

            {open && query.trim().length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-2 max-h-[75vh] overflow-y-auto rounded-2xl border border-white/10 bg-[#11141D]/98 p-2 shadow-2xl backdrop-blur-xl">
                {results?.local_results && results.local_results.length > 0 && (
                  <div className="mb-2">
                    <div className="flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                      <span className="flex items-center gap-1.5">
                        <Database className="h-3 w-3" /> Instant Local Cache (0 API Calls)
                      </span>
                      <span className="font-mono-tech text-[10px] text-zinc-500">SQLite FTS5</span>
                    </div>
                    {results.local_results.map((item) => (
                      <SearchResultRow
                        key={`local-${item.media_type}-${item.tmdb_id}`}
                        item={item}
                        onSelect={goToItem}
                      />
                    ))}
                  </div>
                )}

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

                  {results?.remote_results && results.remote_results.length > 0 ? (
                    results.remote_results
                      .slice(0, 8)
                      .map((item) => (
                        <SearchResultRow
                          key={`remote-${item.media_type}-${item.tmdb_id}`}
                          item={item}
                          onSelect={goToItem}
                        />
                      ))
                  ) : !loadingLocal &&
                    !loadingRemote &&
                    (!results?.local_results || results.local_results.length === 0) ? (
                    <div className="px-4 py-6 text-center text-sm text-zinc-400">
                      No matching shows or movies found for "{query.trim()}".
                    </div>
                  ) : null}
                </div>
              </div>
            )}
          </div>

          {/* Region, Spoiler Shield & User Menu */}
          <div className="flex items-center gap-1.5 shrink-0">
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
      </header>

      {/* Mobile-First Fixed Bottom Navigation Bar */}
      <nav className="fixed bottom-0 inset-x-0 z-40 flex lg:hidden items-center border-t border-white/10 bg-[#090A0F]/95 px-2 pb-[max(0.35rem,env(safe-area-inset-bottom))] pt-1 backdrop-blur-xl">
        <Link to="/" className={mobileTabClass("/")}>
          <Compass className="h-5 w-5" />
          <span>Discover</span>
        </Link>
        <Link to="/up-next" className={mobileTabClass("/up-next")}>
          <Play className="h-5 w-5" />
          <span>Up Next</span>
        </Link>
        <Link to="/picks" className={mobileTabClass("/picks")}>
          <Sparkles className="h-5 w-5" />
          <span>Picks</span>
        </Link>
        <Link to="/library" className={mobileTabClass("/library")}>
          <Bookmark className="h-5 w-5" />
          <span>Library</span>
        </Link>
        <button
          type="button"
          onClick={() => setMoreSheetOpen((o) => !o)}
          className={`flex flex-1 flex-col items-center justify-center gap-0.5 py-1.5 text-[10px] font-semibold ${
            moreSheetOpen ? "text-amber-400" : "text-zinc-400"
          }`}
        >
          <Menu className="h-5 w-5" />
          <span>More</span>
        </button>
      </nav>

      {/* Mobile More Drawer */}
      {moreSheetOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end bg-black/70 backdrop-blur-sm lg:hidden"
          onClick={() => setMoreSheetOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full rounded-t-3xl border-t border-white/10 bg-[#11141D] p-5 pb-[max(1.5rem,env(safe-area-inset-bottom))] space-y-3"
          >
            <div className="flex items-center justify-between border-b border-white/10 pb-2">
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

function SearchResultRow({ item, onSelect }: { item: MediaSummary; onSelect: (m: MediaSummary) => void }) {
  const thumb = imageProxyUrl(item.poster_path, "w185");
  return (
    <button
      onClick={() => onSelect(item)}
      className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition hover:bg-white/[0.06]"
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
