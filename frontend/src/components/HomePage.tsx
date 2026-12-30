import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, Check, Clock, Film, Flame, Play, RefreshCw, Sparkles, Star, Tv } from "lucide-react";
import { api, HouseholdNudge, imageProxyUrl, MediaSummary, StarterDeckItem, UpNextItem, UpNextQueueResponse, UserProfile } from "../api/client";
import { getIdbCached, getMemCached, subscribeCacheUpdated } from "../api/cache";
import { MediaCard, MediaCardSkeleton } from "./MediaCard";
import { HideButton } from "./HideButton";

interface HomePageProps {
  user: UserProfile;
}

type DiscoverFilter = "all" | "tv" | "movie";

function parseDiscoverFilter(raw: string | null): DiscoverFilter {
  return raw === "tv" || raw === "movie" ? raw : "all";
}

export function HomePage({ user }: HomePageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const filter = parseDiscoverFilter(searchParams.get("type"));

  const upNextHintKey = `tracktv_has_upnext_${user.id}`;
  const [items, setItems] = useState<MediaSummary[]>([]);
  const [upNextItems, setUpNextItems] = useState<UpNextItem[]>(
    () => getMemCached<UpNextQueueResponse>("/api/tracking/up-next")?.items ?? []
  );
  const [upNextLoaded, setUpNextLoaded] = useState<boolean>(
    () => getMemCached<UpNextQueueResponse>("/api/tracking/up-next") !== null
  );
  const [expectUpNext] = useState<boolean>(() => {
    try {
      return localStorage.getItem(upNextHintKey) === "1";
    } catch {
      return false;
    }
  });
  const [source, setSource] = useState<"tmdb_cached" | "local_fallback">("tmdb_cached");
  const [tmdbConfigured, setTmdbConfigured] = useState(true);
  const [loading, setLoading] = useState(true);
  const [refreshSeed, setRefreshSeed] = useState(0);
  const [skippedKeys, setSkippedKeys] = useState<string[]>([]);
  const gridRef = useRef<HTMLDivElement>(null);
  const [gridCols, setGridCols] = useState<number>(6);

  const [nudges, setNudges] = useState<HouseholdNudge[]>([]);
  const [starterDeck, setStarterDeck] = useState<StarterDeckItem[]>([]);
  const [starterOpen, setStarterOpen] = useState(false);

  useEffect(() => {
    api.householdNudges().then(setNudges).catch(() => {});
    api
      .library()
      .then((lib) => {
        if (lib.length < 5) {
          api.starterDeck().then(setStarterDeck).catch(() => {});
        }
      })
      .catch(() => {});
  }, []);

  const setFilter = (next: DiscoverFilter) => {
    setRefreshSeed(0);
    setSkippedKeys([]);
    const nextParams = new URLSearchParams(searchParams);
    if (next === "all") {
      nextParams.delete("type");
    } else {
      nextParams.set("type", next);
    }
    setSearchParams(nextParams);
  };

  useEffect(() => {
    const el = gridRef.current;
    if (!el) return;

    const measure = () => {
      const style = window.getComputedStyle(el);
      const cols = style.gridTemplateColumns.split(" ").filter(Boolean).length;
      if (cols > 0) setGridCols(cols);
    };

    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [loading]);

  const loadTrending = useCallback(() => {
    let cancelled = false;
    setLoading(true);
    api
      .trending(filter, {
        exclude_ids: skippedKeys.length > 0 ? skippedKeys.join(",") : undefined,
        seed: refreshSeed > 0 ? refreshSeed : undefined,
      })
      .then((res) => {
        if (!cancelled) {
          setItems(res.results);
          setSource(res.source);
          setTmdbConfigured(res.tmdb_configured);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [filter, refreshSeed, skippedKeys]);

  const handleRefreshDiscover = () => {
    const currentKeys = items.map((item) => `${item.media_type}:${item.tmdb_id}`);
    setSkippedKeys((prev) => Array.from(new Set([...prev, ...currentKeys])).slice(-96));
    setRefreshSeed((s) => s + 1);
  };

  useEffect(() => loadTrending(), [loadTrending]);

  useEffect(() => {
    let cancelled = false;
    getIdbCached<UpNextQueueResponse>("/api/tracking/up-next").then((cached) => {
      if (cancelled || !cached) return;
      setUpNextItems((prev) => (prev.length > 0 ? prev : cached.items));
      setUpNextLoaded(true);
    });
    api
      .upNext()
      .then((res) => {
        if (cancelled) return;
        setUpNextItems(res.items);
        setUpNextLoaded(true);
        try {
          localStorage.setItem(upNextHintKey, res.items.length > 0 ? "1" : "0");
        } catch {
          // ignore storage errors
        }
      })
      .catch(() => {
        if (!cancelled) setUpNextLoaded(true);
      });
    const unsub = subscribeCacheUpdated("/api/tracking/up-next", (_url, data) => {
      if (cancelled) return;
      const payload = data as UpNextQueueResponse;
      if (payload?.items) {
        setUpNextItems(payload.items);
        setUpNextLoaded(true);
      }
    });
    return () => {
      cancelled = true;
      unsub();
    };
  }, [upNextHintKey]);

  useEffect(() => {
    if (upNextItems.length === 0) return;
    const topItems = upNextItems.slice(0, 2);
    const runPrefetch = () => {
      for (const ep of topItems) {
        void api.detail("tv", ep.tmdb_id, user.preferred_country).catch(() => {});
        void api.season(ep.tmdb_id, ep.next_season).catch(() => {});
      }
    };
    const w = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    if (typeof w.requestIdleCallback === "function") {
      const id = w.requestIdleCallback(runPrefetch, { timeout: 1500 });
      return () => w.cancelIdleCallback?.(id);
    }
    const timer = window.setTimeout(runPrefetch, 600);
    return () => window.clearTimeout(timer);
  }, [upNextItems, user.preferred_country]);

  const quickMarkNext = async (ep: UpNextItem) => {
    const snapshot = upNextItems;
    setUpNextItems((current) =>
      current.map((x) =>
        x.tmdb_id === ep.tmdb_id
          ? {
              ...x,
              watched_count: x.watched_count + 1,
              next_episode: x.next_episode + 1,
              progress_percent: Math.min(100, Math.round(((x.watched_count + 1) / Math.max(1, x.total_episodes)) * 100)),
              remaining_minutes: Math.max(0, x.remaining_minutes - (x.next_episode_runtime || 42)),
            }
          : x
      )
    );
    try {
      const res = await api.watchEpisode({
        tmdb_id: ep.tmdb_id,
        season_number: ep.next_season,
        episode_number: ep.next_episode,
      });
      if (res === undefined) return; // Queued offline: keep optimistic state
      const refreshed = await api.upNext();
      // Keep the quick-mark strip stable too: advance this show in place until refresh.
      setUpNextItems((current) => {
        const index = current.findIndex((x) => x.tmdb_id === ep.tmdb_id);
        const nextForShow = refreshed.items.find((x) => x.tmdb_id === ep.tmdb_id);
        if (index === -1) return refreshed.items;
        const updated = [...current];
        if (nextForShow) updated[index] = nextForShow;
        else updated.splice(index, 1);
        return updated;
      });
    } catch {
      setUpNextItems(snapshot);
    }
  };

  const hero = items[0];
  const heroBackdrop = imageProxyUrl(hero?.backdrop_path, "original");
  const gridCandidates = items.slice(1);
  const evenLimit =
    gridCandidates.length >= gridCols
      ? Math.floor(gridCandidates.length / gridCols) * gridCols
      : gridCandidates.length;
  const visibleGridItems = gridCandidates.slice(0, evenLimit);

  return (
    <div className="mx-auto max-w-7xl space-y-7 sm:space-y-10 px-3.5 py-4 sm:px-6 sm:py-6 pb-16">
      {!tmdbConfigured && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 text-sm text-amber-200">
          <div className="flex items-start gap-3">
            <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400 mt-0.5" />
            <div>
              <p className="font-semibold">TMDB API Key Not Configured</p>
              <p className="mt-0.5 text-xs text-amber-200/80">
                Add your TMDB API key in Admin Settings to fetch live metadata, OTT badges, and WebP artwork. Cached titles remain browsable.
              </p>
            </div>
          </div>
          {user.role === "admin" && (
            <Link
              to="/admin"
              className="rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              Configure in Admin →
            </Link>
          )}
        </div>
      )}

      {nudges.length > 0 && (
        <section className="space-y-2.5 rounded-2xl border border-amber-400/25 bg-amber-500/[0.06] p-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-bold text-amber-300">
              <Sparkles className="h-4 w-4" /> Household &amp; Mystery Picks ({nudges.length})
            </h2>
          </div>
          <div className="flex gap-3 overflow-x-auto pb-1">
            {nudges.map((n) => (
              <div
                key={n.id}
                className="flex min-w-[230px] max-w-[260px] shrink-0 items-center justify-between gap-2 rounded-xl border border-white/10 bg-[#11141D] p-2.5 text-xs"
              >
                <Link to={`/${n.media_type}/${n.tmdb_id}`} className="min-w-0 flex-1">
                  <div className="truncate font-semibold text-white hover:text-amber-300">{n.title}</div>
                  <div className="truncate text-[11px] text-zinc-400">
                    From {n.sender_name}
                    {n.note ? ` · "${n.note}"` : ""}
                  </div>
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setNudges((prev) => prev.filter((x) => x.id !== n.id));
                    void api.dismissHouseholdNudge(n.id).catch(() => {});
                  }}
                  className="shrink-0 rounded-lg border border-white/10 px-2 py-1 text-[10px] font-semibold text-zinc-400 hover:text-white"
                >
                  Dismiss
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {starterDeck.length > 0 && (
        <section className="rounded-2xl border border-sky-400/30 bg-sky-500/[0.07] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-sky-300">Quick-Start Taste Deck</h2>
              <p className="text-xs text-zinc-400">Tap a few titles you have seen or want to watch to calibrate Picks immediately.</p>
            </div>
            <button
              type="button"
              onClick={() => setStarterOpen((o) => !o)}
              className="rounded-xl bg-sky-400 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-sky-300"
            >
              {starterOpen ? "Hide Deck" : `Start (${starterDeck.length})`}
            </button>
          </div>
          {starterOpen && (
            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
              {starterDeck.map((s) => {
                const p = imageProxyUrl(s.poster_path, "w342");
                return (
                  <div key={`${s.media_type}-${s.tmdb_id}`} className="rounded-xl border border-white/10 bg-[#11141D] p-2 space-y-2 text-xs">
                    <div className="aspect-[2/3] overflow-hidden rounded-lg bg-zinc-900">
                      {p && <img src={p} alt={s.title} className="h-full w-full object-cover" loading="lazy" />}
                    </div>
                    <div className="truncate font-semibold text-white">{s.title}</div>
                    <div className="flex gap-1">
                      <button
                        type="button"
                        onClick={async () => {
                          setStarterDeck((prev) => prev.filter((x) => x.tmdb_id !== s.tmdb_id));
                          await api.upsertLibrary({ tmdb_id: s.tmdb_id, media_type: s.media_type, title: s.title, poster_path: s.poster_path, status: "Plan to Watch" });
                        }}
                        className="flex-1 rounded bg-amber-400/90 py-1 text-[10px] font-bold text-zinc-950"
                      >
                        Want
                      </button>
                      <button
                        type="button"
                        onClick={() => setStarterDeck((prev) => prev.filter((x) => x.tmdb_id !== s.tmdb_id))}
                        className="rounded border border-white/10 px-2 py-1 text-[10px] text-zinc-400"
                      >
                        Skip
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Up Next Strip */}
      {!upNextLoaded && expectUpNext ? (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-lg font-bold text-white">
              <Play className="h-4 w-4 text-amber-400" /> Up Next for {user.display_name}
            </h2>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-[88px] rounded-2xl skeleton-shimmer" />
            ))}
          </div>
        </section>
      ) : upNextItems.length > 0 && (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-lg font-bold text-white">
              <Play className="h-4 w-4 text-amber-400" /> Up Next for {user.display_name}
            </h2>
            <Link to="/up-next" className="text-xs font-semibold text-amber-300 hover:underline">
              Open Full Queue ({upNextItems.length}) →
            </Link>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {upNextItems.slice(0, 3).map((ep) => {
              const poster = imageProxyUrl(ep.poster_path, "w342");
              const epUrl = `/tv/${ep.tmdb_id}?season=${ep.next_season}&episode=${ep.next_episode}`;
              return (
                <div
                  key={ep.tmdb_id}
                  className="flex items-center gap-3 rounded-2xl border border-white/10 bg-[#11141D] p-3"
                >
                  <Link to={epUrl} className="h-16 w-11 shrink-0 overflow-hidden rounded-lg bg-zinc-900">
                    {poster && <img src={poster} alt={ep.title} decoding="async" className="h-full w-full object-cover" />}
                  </Link>
                  <div className="min-w-0 flex-1">
                    <Link
                      to={epUrl}
                      className="block truncate text-sm font-semibold text-white hover:text-amber-300"
                    >
                      {ep.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-1.5 text-xs text-zinc-400">
                      <span className="font-mono-tech font-semibold text-amber-300">
                        S{String(ep.next_season).padStart(2, "0")}E{String(ep.next_episode).padStart(2, "0")}
                      </span>
                      <span className={`truncate ${user.spoiler_shield ? "blur-[4px] select-none" : ""}`}>
                        · {ep.next_episode_name}
                      </span>
                      {ep.is_upcoming && (
                        <span className="shrink-0 font-mono-tech text-[10px] text-sky-300">
                          · {ep.days_until_air ?? "?"}d
                        </span>
                      )}
                    </div>
                  </div>
                  {ep.is_upcoming ? (
                    <span className="shrink-0 rounded-xl border border-sky-400/30 bg-sky-400/10 p-2 text-sky-300" title="Not aired yet">
                      <Clock className="h-4 w-4" />
                    </span>
                  ) : (
                    <button
                      onClick={() => void quickMarkNext(ep)}
                      className="shrink-0 rounded-xl bg-amber-400 p-2 text-zinc-950 transition hover:bg-amber-300"
                      title="Mark episode watched"
                    >
                      <Check className="h-4 w-4" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Cinema Spotlight Hero */}
      {loading ? (
        <div className="h-[340px] w-full rounded-3xl skeleton-shimmer" />
      ) : hero ? (
        <section className="relative overflow-hidden rounded-3xl border border-white/10 bg-[#11141D]">
          {heroBackdrop && (
            <div className="absolute inset-0">
              <img src={heroBackdrop} alt="" className="h-full w-full object-cover opacity-45" />
              <div className="absolute inset-0 bg-gradient-to-r from-[#090A0F] via-[#090A0F]/85 to-transparent" />
              <div className="absolute inset-0 bg-gradient-to-t from-[#090A0F] via-transparent to-transparent" />
            </div>
          )}
          <div className="relative z-10 max-w-2xl space-y-4 p-7 sm:p-10">
            <div className="inline-flex items-center gap-2 rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs font-medium text-amber-300">
              <Sparkles className="h-3.5 w-3.5" />
              {user.debug_mode
                ? source === "tmdb_cached"
                  ? "Trending This Week · Cached"
                  : "Local Cache Spotlight"
                : source === "tmdb_cached"
                  ? "Trending This Week"
                  : "Featured From Library"}
            </div>
            <h1 className="font-display text-4xl sm:text-5xl tracking-tight text-white">{hero.title}</h1>
            <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-300">
              <span className="rounded bg-white/10 px-2 py-0.5 font-mono-tech uppercase">{hero.media_type}</span>
              {hero.year && <span className="font-mono-tech">{hero.year}</span>}
              {hero.vote_average > 0 && (
                <span className="flex items-center gap-1 text-amber-300 font-semibold">
                  <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                  {hero.vote_average.toFixed(1)}
                </span>
              )}
              {hero.genres.slice(0, 3).map((g) => (
                <span key={g} className="text-zinc-400">
                  · {g}
                </span>
              ))}
            </div>
            <p className="line-clamp-3 text-sm leading-relaxed text-zinc-300">{hero.overview}</p>
            <div className="flex items-center gap-2 pt-1">
              <Link
                to={`/${hero.media_type}/${hero.tmdb_id}`}
                className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-5 py-2.5 text-sm font-semibold text-zinc-950 transition hover:bg-amber-300"
              >
                Open Screening Room
              </Link>
              <HideButton
                tmdbId={hero.tmdb_id}
                mediaType={hero.media_type}
                title={hero.title}
                posterPath={hero.poster_path}
                onHidden={() => void loadTrending()}
                className="ring-1 ring-white/15"
              />
              <span className="inline-flex items-center gap-1 text-[11px] text-zinc-400">
                Not your vibe? Less like this
              </span>
            </div>
          </div>
        </section>
      ) : (
        <section className="rounded-3xl border border-dashed border-white/15 bg-[#11141D]/60 p-10 text-center">
          <p className="text-base font-semibold text-white">Your local TrackTV cache is ready</p>
          <p className="mt-1 text-sm text-zinc-400">
            Press <kbd className="font-mono-tech rounded border border-white/15 px-1.5 py-0.5 text-amber-300">/</kbd> to
            search any movie, TV series, or anime.
          </p>
        </section>
      )}

      {/* Trending Grid */}
      <section>
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Flame className="h-5 w-5 text-amber-400" />
            <h2 className="text-xl font-bold text-white">Discover</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleRefreshDiscover}
              disabled={loading}
              title="Show a fresh batch without hiding anything permanently"
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs font-semibold text-zinc-200 transition hover:border-amber-400/40 hover:text-amber-300 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <div className="flex items-center gap-1 rounded-xl border border-white/10 bg-[#11141D] p-1">
            {[
              { id: "all", label: "All", icon: Sparkles },
              { id: "tv", label: "TV Series", icon: Tv },
              { id: "movie", label: "Movies", icon: Film },
            ].map((tab) => {
              const Icon = tab.icon;
              const active = filter === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setFilter(tab.id as "all" | "tv" | "movie")}
                  className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    active ? "bg-amber-400 text-zinc-950" : "text-zinc-400 hover:text-white"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                </button>
              );
            })}
            </div>
          </div>
        </div>

        <div ref={gridRef} className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
          {loading
            ? Array.from({ length: gridCols * 2 }).map((_, i) => <MediaCardSkeleton key={i} />)
            : visibleGridItems.map((item) => (
                <MediaCard
                  key={`${item.media_type}-${item.tmdb_id}`}
                  item={item}
                  onHidden={() => void loadTrending()}
                />
              ))}
        </div>
      </section>
    </div>
  );
}
