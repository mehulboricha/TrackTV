import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  BookmarkPlus,
  Check,
  Clock,
  Columns3,
  Film,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Star,
  ThumbsDown,
  Tv,
  Users,
  X,
} from "lucide-react";
import {
  api,
  imageProxyUrl,
  PublicProfile,
  REACTION_TAGS,
  RecommendationCard,
  RecommendationsResponse,
  UserProfile,
} from "../api/client";
import { getMemCached } from "../api/cache";
import { useScrollLock, useSwipeToDismiss } from "../hooks/useScrollLock";

const EXCLUDE_GENRE_CHIPS = ["Horror", "Documentary", "Animation", "Romance", "Crime", "Reality"];
const RUNTIME_OPTIONS = [
  { label: "Any", value: undefined },
  { label: "≤ 45m", value: 45 },
  { label: "≤ 95m", value: 95 },
  { label: "≤ 120m", value: 120 },
  { label: "≤ 150m", value: 150 },
];

type PicksMode = "for_you" | "tonight" | "blend";

function parsePicksMode(raw: string | null): PicksMode {
  return raw === "tonight" || raw === "blend" ? raw : "for_you";
}

export function RecommendationsPage({ user }: { user: UserProfile }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const mode = parsePicksMode(searchParams.get("tab"));
  const initialCacheUrl = mode === "tonight" ? "/api/recommendations?mode=tonight" : mode === "for_you" ? "/api/recommendations?mode=for_you" : "";
  const [data, setData] = useState<RecommendationsResponse | null>(() =>
    initialCacheUrl ? getMemCached<RecommendationsResponse>(initialCacheUrl) : null
  );
  const [loading, setLoading] = useState(() => (initialCacheUrl ? getMemCached(initialCacheUrl) === null : true));

  const setMode = (next: PicksMode) => {
    const nextParams = new URLSearchParams(searchParams);
    if (next === "for_you") {
      nextParams.delete("tab");
    } else {
      nextParams.set("tab", next);
    }
    setSearchParams(nextParams);
  };

  // Tonight's Pick filters
  const [mediaType, setMediaType] = useState<"all" | "movie" | "tv">("all");
  const [maxRuntime, setMaxRuntime] = useState<number | undefined>(undefined);
  const [mood, setMood] = useState<string>("");
  const [minRating, setMinRating] = useState<number>(0);
  const [language, setLanguage] = useState<string>("");
  const [excludedGenres, setExcludedGenres] = useState<string[]>([]);
  const [fromWatchlist, setFromWatchlist] = useState(false);

  // Watch-Together Blend
  const [profiles, setProfiles] = useState<PublicProfile[]>([]);
  const [partnerId, setPartnerId] = useState<number | null>(null);
  const [includeWatchlistBlend, setIncludeWatchlistBlend] = useState(true);

  // Temporary refresh rotation & Track D steering (never persisted to hidden_titles)
  const [refreshSeed, setRefreshSeed] = useState(0);
  const [skippedKeys, setSkippedKeys] = useState<string[]>([]);
  const [steer, setSteer] = useState<"lighter" | "shorter" | "wildcard" | "switch_vibe" | undefined>(undefined);
  const [moreLike, setMoreLike] = useState<string | undefined>(undefined);
  const [batchHistory, setBatchHistory] = useState<RecommendationsResponse[]>([]);
  const [aiConfigured, setAiConfigured] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiGems, setAiGems] = useState<Array<{ tmdb_id: number; media_type: "movie" | "tv"; title: string; poster_path: string | null; year: string | null; vote_average: number; reason: string }>>([]);

  // Quick Compare
  const [compareItems, setCompareItems] = useState<RecommendationCard[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);

  useScrollLock(compareOpen);
  const compareSwipeDismiss = useSwipeToDismiss(() => setCompareOpen(false));
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    api
      .profiles()
      .then((list) => {
        const others = list.filter((p) => p.id !== user.id);
        setProfiles(others);
        if (others.length > 0 && partnerId === null) {
          setPartnerId(others[0].id);
        }
      })
      .catch(() => {});
    api.arrStatus().then((s) => setAiConfigured(s.ai_configured)).catch(() => {});
  }, [user.id, partnerId]);

  useEffect(() => {
    setRefreshSeed(0);
    setSkippedKeys([]);
    setSteer(undefined);
    setMoreLike(undefined);
    setBatchHistory([]);
  }, [mode, mediaType, maxRuntime, mood, minRating, language, excludedGenres, fromWatchlist, partnerId, includeWatchlistBlend]);

  const loadRecommendations = useCallback(() => {
    let cancelled = false;
    setLoading(true);
    const excludeParam = skippedKeys.length > 0 ? skippedKeys.join(",") : undefined;
    const seedParam = refreshSeed > 0 ? refreshSeed : undefined;
    const req =
      mode === "blend"
        ? partnerId
          ? api.recommendationBlend(partnerId, mediaType, maxRuntime, includeWatchlistBlend, {
              exclude_ids: excludeParam,
              seed: seedParam,
            })
          : Promise.resolve(null)
        : api.recommendations({
            mode,
            media_type: mediaType,
            max_runtime: mode === "tonight" ? maxRuntime : undefined,
            mood: mode === "tonight" && mood ? mood : undefined,
            min_rating: mode === "tonight" && minRating > 0 ? minRating : undefined,
            language: mode === "tonight" && language.trim() ? language.trim() : undefined,
            exclude_genres: mode === "tonight" && excludedGenres.length > 0 ? excludedGenres.join(",") : undefined,
            from_watchlist: mode === "tonight" ? fromWatchlist : false,
            exclude_ids: excludeParam,
            seed: seedParam,
            steer,
            more_like: moreLike,
          });

    req
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [
    mode,
    mediaType,
    maxRuntime,
    mood,
    minRating,
    language,
    excludedGenres,
    fromWatchlist,
    partnerId,
    includeWatchlistBlend,
    refreshSeed,
    skippedKeys,
    steer,
    moreLike,
  ]);

  const handleRefreshPicks = (nextSteer?: "lighter" | "shorter" | "wildcard" | "switch_vibe", nextMoreLike?: string) => {
    if (data) setBatchHistory((prev) => [...prev.slice(-4), data]);
    const currentKeys = (data?.results || []).map((c) => `${c.media_type}:${c.tmdb_id}`);
    setSkippedKeys((prev) => Array.from(new Set([...prev, ...currentKeys])).slice(-96));
    setSteer(nextSteer);
    setMoreLike(nextMoreLike);
    setRefreshSeed((s) => s + 1);
  };

  const handleBacktrack = () => {
    if (batchHistory.length === 0) return;
    const prev = batchHistory[batchHistory.length - 1];
    setBatchHistory((h) => h.slice(0, -1));
    setData(prev);
  };

  useEffect(() => loadRecommendations(), [loadRecommendations]);

  const toggleExcludeGenre = (g: string) => {
    setExcludedGenres((prev) => (prev.includes(g) ? prev.filter((x) => x !== g) : [...prev, g]));
  };

  const toggleCompare = (card: RecommendationCard) => {
    setCompareItems((prev) => {
      const exists = prev.some((x) => x.tmdb_id === card.tmdb_id && x.media_type === card.media_type);
      if (exists) return prev.filter((x) => !(x.tmdb_id === card.tmdb_id && x.media_type === card.media_type));
      if (prev.length >= 3) return [...prev.slice(1), card];
      return [...prev, card];
    });
  };

  const quickWatchlist = async (card: RecommendationCard) => {
    await api.upsertLibrary({
      tmdb_id: card.tmdb_id,
      media_type: card.media_type,
      title: card.title,
      poster_path: card.poster_path,
      status: "Plan to Watch",
    });
    setToast(`Added "${card.title}" to Plan to Watch`);
    window.setTimeout(() => setToast(null), 2400);
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-3.5 py-4 sm:px-6 sm:py-8 pb-16">
      {toast && (
        <div className="fixed bottom-24 left-4 right-4 sm:left-auto sm:right-6 sm:bottom-6 z-50 flex items-center gap-2 rounded-xl border border-amber-400/40 bg-[#11141D]/95 px-4 py-2.5 text-sm font-medium text-amber-200 shadow-2xl">
          <Check className="h-4 w-4 text-amber-400" />
          {toast}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Sparkles className="h-6 w-6 text-amber-400" />
            Picks For You
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Personalized recommendations shaped by your ratings, moods, and rewatches.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {batchHistory.length > 0 && (
            <button
              type="button"
              onClick={handleBacktrack}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-2 text-xs font-semibold text-zinc-300 hover:text-white"
            >
              ← Previous Batch
            </button>
          )}
          <button
            type="button"
            onClick={() => handleRefreshPicks()}
            disabled={loading}
            title="Show fresh recommendations without hiding these permanently"
            className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/35 bg-amber-400/10 px-3.5 py-2 text-xs font-semibold text-amber-300 transition hover:bg-amber-400/20 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Picks
          </button>
          {aiConfigured && (
            <button
              type="button"
              disabled={aiLoading}
              onClick={async () => {
                setAiLoading(true);
                try {
                  const res = await api.aiDeepCutCurator();
                  setAiGems(res.results);
                } finally {
                  setAiLoading(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-purple-400/35 bg-purple-500/15 px-3 py-2 text-xs font-semibold text-purple-200 hover:bg-purple-500/25"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {aiLoading ? "Curating..." : "Ask AI for 5 Obscure Gems"}
            </button>
          )}
          <Link
            to="/library?status=Less+Like+This"
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3.5 py-2 text-xs font-semibold text-zinc-300 hover:border-rose-400/40 hover:text-rose-200"
          >
            <ThumbsDown className="h-4 w-4" />
            Less Like This
          </Link>
          {compareItems.length >= 2 && (
            <button
              onClick={() => setCompareOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-sky-400/40 bg-sky-400/15 px-3.5 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-400/25"
            >
              <Columns3 className="h-4 w-4" />
              Compare ({compareItems.length})
            </button>
          )}
          <div className="flex rounded-xl border border-white/10 bg-[#11141D] p-1">
            {[
              { id: "for_you", label: "For You", icon: Sparkles },
              { id: "tonight", label: "Tonight’s Pick", icon: SlidersHorizontal },
              { id: "blend", label: "Watch-Together Blend", icon: Users },
            ].map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  onClick={() => setMode(tab.id as "for_you" | "tonight" | "blend")}
                  className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    mode === tab.id ? "bg-amber-400 text-zinc-950" : "text-zinc-400 hover:text-white"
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

      {/* Taste DNA Strip */}
      {data?.taste_summary && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-white/10 bg-[#11141D] px-4 py-3 text-xs">
          <span className="font-semibold text-amber-300">Taste DNA:</span>
          <span className="text-zinc-400">
            {data.taste_summary.positive_titles_count} positive · {data.taste_summary.negative_titles_count} negative
          </span>
          {data.taste_summary.top_genres.length > 0 && (
            <span className="text-emerald-300">
              Loves: {data.taste_summary.top_genres.slice(0, 3).join(", ")}
            </span>
          )}
          {data.taste_summary.top_people.length > 0 && (
            <span className="text-sky-300">
              Creators/Cast: {data.taste_summary.top_people.slice(0, 3).join(", ")}
            </span>
          )}
          {data.taste_summary.avoided_signals.length > 0 && (
            <span className="text-rose-300">
              Deprioritized: {data.taste_summary.avoided_signals.slice(0, 3).join(", ")}
            </span>
          )}
        </div>
      )}

      {/* Mode-Specific Controls */}
      {mode === "tonight" && (
        <div className="rounded-2xl border border-amber-400/25 bg-[#11141D] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <SlidersHorizontal className="h-4 w-4 text-amber-400" />
              Tonight’s Pick Filters
            </div>
            <label className="flex items-center gap-2 text-xs text-zinc-200 cursor-pointer">
              <input
                type="checkbox"
                checked={fromWatchlist}
                onChange={(e) => setFromWatchlist(e.target.checked)}
                className="accent-amber-400"
              />
              From My Plan-to-Watch Backlog Only
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div>
              <span className="text-zinc-400">Format & Max Runtime</span>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {(["all", "movie", "tv"] as const).map((mt) => (
                  <button
                    key={mt}
                    onClick={() => setMediaType(mt)}
                    className={`rounded-lg px-2.5 py-1 font-semibold uppercase ${
                      mediaType === mt ? "bg-amber-400 text-zinc-950" : "border border-white/10 text-zinc-300"
                    }`}
                  >
                    {mt}
                  </button>
                ))}
                {RUNTIME_OPTIONS.map((rt) => (
                  <button
                    key={rt.label}
                    onClick={() => setMaxRuntime(rt.value)}
                    className={`rounded-lg px-2.5 py-1 font-mono-tech ${
                      maxRuntime === rt.value ? "bg-sky-400 text-zinc-950 font-semibold" : "border border-white/10 text-zinc-300"
                    }`}
                  >
                    {rt.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="text-zinc-400">Mood</span>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {REACTION_TAGS.map((m) => (
                  <button
                    key={m}
                    onClick={() => setMood((prev) => (prev === m ? "" : m))}
                    className={`rounded-lg px-2.5 py-1 font-semibold ${
                      mood === m ? "bg-amber-400 text-zinc-950" : "border border-white/10 text-zinc-300"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <span className="text-zinc-400">Min Score (0–10)</span>
                <input
                  type="number"
                  min={0}
                  max={10}
                  step={0.5}
                  value={minRating}
                  onChange={(e) => setMinRating(Number(e.target.value) || 0)}
                  className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-1.5 text-white"
                />
              </div>
              <div>
                <span className="text-zinc-400">Language (e.g. en, ja)</span>
                <input
                  type="text"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  placeholder="Any"
                  className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-1.5 text-white"
                />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-zinc-400">Exclude Genres:</span>
            {EXCLUDE_GENRE_CHIPS.map((g) => {
              const active = excludedGenres.includes(g);
              return (
                <button
                  key={g}
                  onClick={() => toggleExcludeGenre(g)}
                  className={`rounded-lg px-2.5 py-1 ${
                    active ? "bg-rose-500/25 text-rose-200 border border-rose-500/40" : "border border-white/10 text-zinc-400"
                  }`}
                >
                  {active ? `✕ ${g}` : g}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {mode === "blend" && (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-sky-400/30 bg-[#11141D] p-5">
          <div>
            <div className="text-sm font-semibold text-white">Watch-Together Household Blend</div>
            <p className="text-xs text-zinc-400">
              Combines both of your ratings and watchlists to find something great to watch together.
            </p>
          </div>
          {profiles.length === 0 ? (
            <span className="text-xs text-amber-300">
              Add another household user in Admin Controls to enable Watch-Together Blend.
            </span>
          ) : (
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 text-xs text-zinc-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeWatchlistBlend}
                  onChange={(e) => setIncludeWatchlistBlend(e.target.checked)}
                  className="accent-sky-400"
                />
                Include Plan to Watch
              </label>
              <div className="flex items-center gap-2">
                <span className="text-xs text-zinc-400">Partner:</span>
                <select
                  value={partnerId ?? ""}
                  onChange={(e) => setPartnerId(Number(e.target.value))}
                  className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
                >
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.display_name} (@{p.username})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Track D Steering Nudges & Pivot Banner */}
      {mode !== "blend" && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-zinc-500">Steer next refresh:</span>
            {(
              [
                ["switch_vibe", "Switch Vibe"],
                ["lighter", "Lighter"],
                ["shorter", "Shorter"],
                ["wildcard", "Wildcard"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => handleRefreshPicks(id)}
                className={`rounded-lg border px-2.5 py-1 font-medium transition ${
                  steer === id
                    ? "border-amber-400/60 bg-amber-400/15 text-amber-200"
                    : "border-white/10 bg-[#11141D] text-zinc-400 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          {data?.pivot_reason && (
            <span className="rounded-lg border border-sky-400/30 bg-sky-400/10 px-2.5 py-1 text-[11px] font-medium text-sky-200">
              {data.pivot_reason}
            </span>
          )}
        </div>
      )}

      {/* Optional AI Deep-Cut Curator Results */}
      {aiGems.length > 0 && (
        <div className="rounded-2xl border border-purple-400/30 bg-purple-500/[0.06] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-purple-200">AI Deep-Cut Curator Gems</span>
            <button onClick={() => setAiGems([])} className="text-xs text-zinc-400 hover:text-white">
              Dismiss
            </button>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {aiGems.map((g) => (
              <Link
                key={`${g.media_type}-${g.tmdb_id}`}
                to={`/${g.media_type}/${g.tmdb_id}`}
                className="rounded-xl border border-white/10 bg-[#11141D] p-2.5 hover:border-purple-400/50"
              >
                <div className="text-xs font-bold text-white line-clamp-1">{g.title}</div>
                <p className="mt-1 text-[11px] text-zinc-400 line-clamp-2">{g.reason}</p>
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Results Grid */}
      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-44 rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : !data || data.results.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-12 text-center text-sm text-zinc-400">
          No matching recommendations found. Rate a few titles or relax filters to broaden the local candidate pool.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {data.results.map((card) => {
            const poster = imageProxyUrl(card.poster_path, "w342");
            const isCompared = compareItems.some(
              (x) => x.tmdb_id === card.tmdb_id && x.media_type === card.media_type
            );

            return (
              <div
                key={`${card.media_type}-${card.tmdb_id}`}
                className={`flex gap-3.5 rounded-2xl border p-3.5 transition ${
                  isCompared ? "border-sky-400/60 bg-sky-400/[0.06]" : "border-white/10 bg-[#11141D]"
                }`}
              >
                <Link
                  to={`/${card.media_type}/${card.tmdb_id}`}
                  className="h-36 w-24 shrink-0 overflow-hidden rounded-xl bg-zinc-900"
                >
                  {poster ? (
                    <img src={poster} alt={card.title} decoding="async" className="h-full w-full object-cover" loading="lazy" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-zinc-600">
                      {card.media_type === "tv" ? <Tv className="h-7 w-7" /> : <Film className="h-7 w-7" />}
                    </div>
                  )}
                </Link>

                <div className="flex flex-1 flex-col justify-between min-w-0">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <Link
                        to={`/${card.media_type}/${card.tmdb_id}`}
                        className="line-clamp-1 text-sm font-bold text-white hover:text-amber-300"
                      >
                        {card.title}
                      </Link>
                      <span className="shrink-0 rounded-lg bg-emerald-500/20 px-2 py-0.5 font-mono-tech text-[11px] font-bold text-emerald-300">
                        {card.match_percent}%
                      </span>
                    </div>

                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-zinc-400">
                      <span className="uppercase font-mono-tech">{card.media_type}</span>
                      {card.year && <span>{card.year}</span>}
                      {card.runtime_minutes && (
                        <span className="flex items-center gap-0.5">
                          <Clock className="h-3 w-3" /> {card.runtime_minutes}m
                        </span>
                      )}
                      {(card.imdb_rating || card.vote_average > 0) && (
                        <span className="flex items-center gap-0.5 text-amber-300">
                          <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                          {(card.imdb_rating ?? card.vote_average).toFixed(1)}
                        </span>
                      )}
                    </div>

                    {/* Explainable Match Reasons */}
                    <div className="mt-2 flex flex-wrap gap-1">
                      {card.match_reasons.map((r, i) => (
                        <span
                          key={i}
                          className="rounded-md border border-amber-400/25 bg-amber-400/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-200"
                        >
                          {r}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="mt-3 flex items-center gap-1.5 pt-1">
                    <button
                      onClick={() => {
                        setCompareItems((prev) => prev.filter((x) => !(x.tmdb_id === card.tmdb_id && x.media_type === card.media_type)));
                        void api.hideTitle({
                          tmdb_id: card.tmdb_id,
                          media_type: card.media_type,
                          title: card.title,
                          poster_path: card.poster_path,
                        }).then(() => {
                          setToast(`Marked "${card.title}" as Less Like This — steering Picks away`);
                          window.setTimeout(() => setToast(null), 2600);
                          loadRecommendations();
                        });
                      }}
                      title={`Less like "${card.title}" — hide and steer Picks away`}
                      aria-label={`Less like ${card.title}`}
                      className="inline-flex shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] p-1.5 text-zinc-400 transition hover:border-rose-400/40 hover:bg-rose-500/15 hover:text-rose-300"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                    </button>
                    <button
                      onClick={() => toggleCompare(card)}
                      className={`shrink-0 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition ${
                        isCompared
                          ? "bg-sky-400 text-zinc-950"
                          : "border border-white/10 text-zinc-400 hover:text-white"
                      }`}
                    >
                      {isCompared ? "Comparing" : "+ Compare"}
                    </button>
                    {!card.in_watchlist && (
                      <button
                        onClick={() => void quickWatchlist(card)}
                        className="ml-auto inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-semibold text-zinc-200 transition hover:border-amber-400/40 hover:text-amber-300"
                      >
                        <BookmarkPlus className="h-3.5 w-3.5 text-amber-400" /> Watchlist
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Quick-Compare Side-by-Side Modal */}
      {compareOpen && compareItems.length >= 2 && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
          onClick={() => setCompareOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="modal-scroll max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-t-3xl sm:rounded-3xl border border-white/10 bg-[#11141D] p-5 sm:p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:pb-6 shadow-2xl"
          >
            <div
              {...compareSwipeDismiss}
              className="flex items-center justify-between border-b border-white/10 pb-3"
            >
              <h2 className="flex items-center gap-2 text-base font-bold text-white">
                <Columns3 className="h-4 w-4 text-sky-400" /> Quick-Compare Picks
              </h2>
              <button onClick={() => setCompareOpen(false)} className="rounded-lg p-1 text-zinc-400 hover:bg-white/10">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-4">
              {compareItems.map((item) => (
                <div key={`${item.media_type}-${item.tmdb_id}`} className="rounded-2xl border border-white/10 bg-[#090A0F] p-4 space-y-2.5">
                  <Link to={`/${item.media_type}/${item.tmdb_id}`} className="block font-bold text-white hover:text-amber-300">
                    {item.title}
                  </Link>
                  <div className="font-mono-tech text-xs text-emerald-300">{item.match_percent}% Local Match</div>
                  <div className="text-xs text-zinc-400">
                    Score: <span className="text-amber-300">{(item.imdb_rating ?? item.vote_average).toFixed(1)}</span>
                    {item.runtime_minutes ? ` · ${item.runtime_minutes}m` : ""}
                  </div>
                  <div className="text-xs text-zinc-300">{item.genres.join(", ") || "—"}</div>
                  <div className="flex flex-wrap gap-1 pt-1">
                    {item.match_reasons.map((r, i) => (
                      <span key={i} className="rounded bg-amber-400/15 px-1.5 py-0.5 text-[10px] text-amber-200">
                        {r}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
