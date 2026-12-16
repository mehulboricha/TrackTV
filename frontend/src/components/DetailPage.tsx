import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Bookmark,
  Check,
  Clock,
  ExternalLink,
  Flame,
  Layers,
  Play,
  Sparkles,
  Star,
  Trash2,
  Tv,
  User,
  Zap,
} from "lucide-react";
import {
  api,
  imageProxyUrl,
  LibraryStatus,
  MediaDetail,
  MediaType,
  SeasonDetailResponse,
} from "../api/client";
import { MediaCard } from "./MediaCard";
import { PersonModal } from "./PersonModal";

interface DetailPageProps {
  country: string;
  markSignal: number;
}

const STATUS_OPTIONS: LibraryStatus[] = [
  "Watching",
  "Up Next",
  "Plan to Watch",
  "On Hold",
  "Completed",
  "Dropped",
];

export function DetailPage({ country, markSignal }: DetailPageProps) {
  const { mediaType, id } = useParams<{ mediaType: string; id: string }>();
  const validType: MediaType = mediaType === "movie" ? "movie" : "tv";
  const tmdbId = Number(id);

  const [detail, setDetail] = useState<MediaDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingLib, setSavingLib] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [selectedSeason, setSelectedSeason] = useState<number | null>(null);
  const [seasonData, setSeasonData] = useState<SeasonDetailResponse | null>(null);
  const [loadingSeason, setLoadingSeason] = useState(false);

  const [activePersonId, setActivePersonId] = useState<number | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2600);
  }, []);

  useEffect(() => {
    if (!tmdbId || Number.isNaN(tmdbId)) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setSeasonData(null);
    setSelectedSeason(null);

    api
      .detail(validType, tmdbId, country)
      .then((res) => {
        if (!cancelled) {
          setDetail(res);
          const firstRegular = res.seasons.find((s) => s.season_number >= 1) ?? res.seasons[0];
          if (firstRegular && validType === "tv") {
            setSelectedSeason(firstRegular.season_number);
          }
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load details");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [validType, tmdbId, country]);

  useEffect(() => {
    if (validType !== "tv" || selectedSeason === null || !tmdbId) return;
    let cancelled = false;
    setLoadingSeason(true);
    api
      .season(tmdbId, selectedSeason)
      .then((res) => {
        if (!cancelled) setSeasonData(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoadingSeason(false);
      });
    return () => {
      cancelled = true;
    };
  }, [validType, tmdbId, selectedSeason]);

  const handleSetStatus = useCallback(
    async (status: LibraryStatus) => {
      if (!detail || savingLib) return;
      setSavingLib(true);
      try {
        const entry = await api.upsertLibrary({
          tmdb_id: detail.tmdb_id,
          media_type: detail.media_type,
          title: detail.title,
          poster_path: detail.poster_path,
          status,
        });
        setDetail((prev) => (prev ? { ...prev, library_entry: entry } : prev));
        showToast(`Saved as "${status}"`);
      } catch (err) {
        showToast(err instanceof Error ? err.message : "Failed to save library status");
      } finally {
        setSavingLib(false);
      }
    },
    [detail, savingLib, showToast]
  );

  // `m` keyboard shortcut quick-marks Watched/Completed or Watching
  useEffect(() => {
    if (markSignal === 0 || !detail) return;
    const nextStatus: LibraryStatus =
      detail.library_entry?.status === "Completed"
        ? "Watching"
        : detail.media_type === "movie"
          ? "Completed"
          : detail.library_entry?.status === "Watching"
            ? "Completed"
            : "Watching";
    void handleSetStatus(nextStatus);
  }, [markSignal]);

  const handleRemoveLibrary = async () => {
    if (!detail || savingLib) return;
    setSavingLib(true);
    try {
      await api.removeLibrary(detail.media_type, detail.tmdb_id);
      setDetail((prev) => (prev ? { ...prev, library_entry: null } : prev));
      showToast("Removed from library");
    } finally {
      setSavingLib(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 space-y-6">
        <div className="h-72 w-full rounded-3xl skeleton-shimmer" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="h-48 rounded-2xl skeleton-shimmer" />
          <div className="md:col-span-2 h-48 rounded-2xl skeleton-shimmer" />
        </div>
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center">
        <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-6 text-red-200">
          <p className="font-semibold">Unable to load title</p>
          <p className="mt-1 text-sm text-red-300/80">{error || "Not found"}</p>
          <Link
            to="/"
            className="mt-4 inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2 text-sm text-white hover:bg-white/20"
          >
            <ArrowLeft className="h-4 w-4" /> Back to Discover
          </Link>
        </div>
      </div>
    );
  }

  const backdropUrl = imageProxyUrl(detail.backdrop_path, "w1280");
  const posterUrl = imageProxyUrl(detail.poster_path, "w500");
  const accentHex = detail.accent.dominant_hex || "#F59E0B";
  const wp = detail.watch_providers;
  const hasProviders =
    wp.flatrate.length > 0 || wp.free.length > 0 || wp.rent.length > 0 || wp.buy.length > 0;
  const castWithOverlaps = detail.cast.filter((c) => c.shared_titles.length > 0);

  return (
    <div className="relative pb-16">
      {/* Adaptive Backdrop Accent Ambient Glow */}
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-[520px] opacity-30 blur-3xl"
        style={{
          background: `radial-gradient(ellipse at 50% 0%, ${accentHex}, transparent 70%)`,
        }}
      />

      {toast && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2 rounded-xl border border-amber-400/40 bg-[#11141D]/95 px-4 py-2.5 text-sm font-medium text-amber-200 shadow-2xl backdrop-blur">
          <Check className="h-4 w-4 text-amber-400" />
          {toast}
        </div>
      )}

      {/* Hero Backdrop Banner */}
      <div className="relative mx-auto max-w-7xl px-4 pt-6 sm:px-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D]/80 px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-white/25 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Discover
          </Link>

          <div className="flex items-center gap-2 font-mono-tech text-[11px]">
            <span
              className={`rounded-full px-2.5 py-0.5 border ${
                detail.cache_status === "fresh"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : detail.cache_status === "stale_revalidating"
                    ? "border-sky-500/30 bg-sky-500/10 text-sky-300"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-300"
              }`}
            >
              {detail.cache_status === "fresh"
                ? "CACHE HIT · 0 API CALLS"
                : detail.cache_status === "stale_revalidating"
                  ? "STALE SWR · ETAG CHECK"
                  : "FRESHLY FETCHED & CACHED"}
            </span>
          </div>
        </div>

        <div className="relative overflow-hidden rounded-3xl border border-white/10 bg-[#11141D]">
          {backdropUrl && (
            <div className="absolute inset-0">
              <img src={backdropUrl} alt="" className="h-full w-full object-cover opacity-35" />
              <div className="absolute inset-0 bg-gradient-to-t from-[#090A0F] via-[#090A0F]/80 to-[#090A0F]/35" />
              <div className="absolute inset-0 bg-gradient-to-r from-[#090A0F] via-[#090A0F]/75 to-transparent" />
            </div>
          )}

          <div className="relative z-10 flex flex-col md:flex-row gap-7 p-6 sm:p-8 lg:p-10">
            {/* Poster */}
            <div className="mx-auto md:mx-0 w-44 sm:w-52 shrink-0">
              <div className="overflow-hidden rounded-2xl border border-white/15 bg-zinc-900 shadow-2xl">
                {posterUrl ? (
                  <img src={posterUrl} alt={detail.title} className="aspect-[2/3] w-full object-cover" />
                ) : (
                  <div className="flex aspect-[2/3] items-center justify-center text-zinc-500">
                    <Tv className="h-10 w-10" />
                  </div>
                )}
              </div>
            </div>

            {/* Metadata + Controls */}
            <div className="flex-1 space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-md bg-white/10 px-2 py-0.5 font-mono-tech uppercase tracking-wider text-zinc-200">
                  {detail.media_type}
                </span>
                {detail.status && (
                  <span
                    className="rounded-md border px-2 py-0.5 font-medium"
                    style={{ borderColor: `${accentHex}55`, color: accentHex, backgroundColor: `${accentHex}15` }}
                  >
                    {detail.status}
                  </span>
                )}
                {detail.year && <span className="font-mono-tech text-zinc-300">{detail.year}</span>}
                {detail.origin_country.length > 0 && (
                  <span className="font-mono-tech text-zinc-400">· {detail.origin_country.join(", ")}</span>
                )}
              </div>

              <div>
                <h1 className="font-display text-3xl sm:text-5xl tracking-tight text-white">{detail.title}</h1>
                {detail.tagline && <p className="mt-1 text-sm italic text-zinc-400">“{detail.tagline}”</p>}
              </div>

              {/* Ratings + External Links */}
              <div className="flex flex-wrap items-center gap-3">
                {detail.vote_average > 0 && (
                  <div className="flex items-center gap-1.5 rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-1.5 text-sm font-semibold text-amber-300">
                    <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                    <span>{detail.vote_average.toFixed(1)}</span>
                    <span className="text-xs font-normal text-amber-200/70">TMDB</span>
                  </div>
                )}
                {detail.imdb_rating && (
                  <div className="flex items-center gap-1.5 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-3 py-1.5 text-sm font-semibold text-yellow-300">
                    <span>IMDb {detail.imdb_rating.toFixed(1)}</span>
                  </div>
                )}
                {detail.external_ids.imdb_id && (
                  <a
                    href={`https://www.imdb.com/title/${detail.external_ids.imdb_id}/`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-zinc-300 transition hover:bg-white/10"
                  >
                    IMDb <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                <a
                  href={`https://www.themoviedb.org/${detail.media_type}/${detail.tmdb_id}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-zinc-300 transition hover:bg-white/10"
                >
                  TMDB <ExternalLink className="h-3 w-3" />
                </a>
              </div>

              {detail.genres.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {detail.genres.map((g) => (
                    <span
                      key={g}
                      className="rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-xs text-zinc-300"
                    >
                      {g}
                    </span>
                  ))}
                </div>
              )}

              <p className="max-w-3xl text-sm leading-relaxed text-zinc-300">{detail.overview}</p>

              {/* Library Status Bar + Shortcut Hint */}
              <div className="pt-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="mr-1 flex items-center gap-1 text-xs font-medium text-zinc-400">
                    <Bookmark className="h-3.5 w-3.5 text-amber-400" /> Library (<kbd className="font-mono-tech text-amber-300">m</kbd>):
                  </span>
                  {STATUS_OPTIONS.map((st) => {
                    const active = detail.library_entry?.status === st;
                    return (
                      <button
                        key={st}
                        disabled={savingLib}
                        onClick={() => void handleSetStatus(st)}
                        className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                          active
                            ? "bg-amber-400 text-zinc-950 shadow-lg shadow-amber-500/20"
                            : "border border-white/10 bg-white/[0.04] text-zinc-300 hover:border-amber-400/40 hover:text-white"
                        }`}
                      >
                        {st}
                      </button>
                    );
                  })}
                  {detail.library_entry && (
                    <button
                      disabled={savingLib}
                      onClick={() => void handleRemoveLibrary()}
                      className="rounded-xl border border-red-500/30 bg-red-500/10 p-1.5 text-red-300 transition hover:bg-red-500/20"
                      title="Remove from library"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="mx-auto mt-8 max-w-7xl space-y-10 px-4 sm:px-6">
        {/* Binge Calculator + Regional OTT Watch Providers */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Binge-Time Calculator */}
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Clock className="h-4 w-4 text-amber-400" />
                {detail.media_type === "tv" ? "Binge-Time Calculator" : "Runtime Insight"}
              </div>
              {detail.binge_metrics.weekend_feasible && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                  <Zap className="h-3 w-3" /> Weekend Ready
                </span>
              )}
            </div>
            <div className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                <div className="text-[11px] uppercase tracking-wider text-zinc-400">Total Watch Time</div>
                <div className="mt-1 font-mono-tech text-xl font-bold text-amber-300">
                  {detail.binge_metrics.hours_label}
                </div>
              </div>
              <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                <div className="text-[11px] uppercase tracking-wider text-zinc-400">
                  {detail.media_type === "tv" ? "Episodes · Avg" : "Pace @ 2h/night"}
                </div>
                <div className="mt-1 font-mono-tech text-xl font-bold text-white">
                  {detail.media_type === "tv"
                    ? `${detail.binge_metrics.total_episodes} × ${detail.binge_metrics.average_runtime_min}m`
                    : `${detail.binge_metrics.days_at_2h_per_day}d`}
                </div>
              </div>
            </div>
            {detail.media_type === "tv" && detail.binge_metrics.total_minutes > 0 && (
              <p className="mt-3 text-xs text-zinc-400">
                At 2 hours per night, you can finish the full run in{" "}
                <span className="font-semibold text-zinc-200">
                  ~{Math.max(1, Math.ceil(detail.binge_metrics.days_at_2h_per_day))} days
                </span>
                .
              </p>
            )}
          </div>

          {/* Regional OTT Streaming Badges */}
          <div className="lg:col-span-2 rounded-2xl border border-white/10 bg-[#11141D] p-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Play className="h-4 w-4 text-amber-400" />
                Where to Watch ({wp.country_code})
              </div>
              {wp.link && (
                <a
                  href={wp.link}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-amber-300 hover:underline"
                >
                  JustWatch / TMDB <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>

            {!hasProviders ? (
              <div className="mt-4 rounded-xl border border-dashed border-white/10 p-4 text-sm text-zinc-400">
                No streaming, rent, or buy listings reported for <span className="font-mono-tech">{wp.country_code}</span>.
                Try switching region in the top bar.
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {[
                  { label: "Stream", items: wp.flatrate },
                  { label: "Free", items: wp.free },
                  { label: "Rent", items: wp.rent },
                  { label: "Buy", items: wp.buy },
                ]
                  .filter((grp) => grp.items.length > 0)
                  .map((grp) => (
                    <div key={grp.label} className="flex flex-wrap items-center gap-2.5">
                      <span className="w-14 shrink-0 text-xs font-medium uppercase tracking-wider text-zinc-400">
                        {grp.label}
                      </span>
                      <div className="flex flex-wrap gap-2">
                        {grp.items.map((p) => {
                          const logo = imageProxyUrl(p.logo_path, "w185");
                          return (
                            <div
                              key={`${grp.label}-${p.provider_id}`}
                              className="flex items-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs text-zinc-200"
                            >
                              {logo && (
                                <img
                                  src={logo}
                                  alt={p.provider_name}
                                  className="h-5 w-5 rounded-md object-cover"
                                  loading="lazy"
                                />
                              )}
                              <span>{p.provider_name}</span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </div>

        {/* Cast Cross-Reference Highlight Banner if overlaps exist */}
        {castWithOverlaps.length > 0 && (
          <div className="rounded-2xl border border-amber-400/30 bg-gradient-to-r from-amber-500/[0.1] to-transparent p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-amber-300">
              <Sparkles className="h-4 w-4" />
              Where Have I Seen Them? ({castWithOverlaps.length} library connections)
            </div>
            <div className="mt-3 flex flex-wrap gap-2.5">
              {castWithOverlaps.map((member) => (
                <button
                  key={`xref-${member.id}`}
                  onClick={() => setActivePersonId(member.id)}
                  className="flex items-center gap-2 rounded-xl border border-amber-400/25 bg-[#11141D] px-3 py-2 text-left text-xs transition hover:border-amber-400/60"
                >
                  <span className="font-semibold text-white">{member.name}</span>
                  <span className="text-zinc-400">→</span>
                  <span className="text-amber-300">
                    {member.shared_titles.map((s) => `${s.title} (${s.status})`).join(", ")}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Top Cast Grid */}
        {detail.cast.length > 0 && (
          <section>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Cast & Cross-Reference</h2>
              <span className="text-xs text-zinc-400">Click any person to inspect full filmography</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
              {detail.cast.slice(0, 12).map((c) => {
                const avatar = imageProxyUrl(c.profile_path, "w185");
                const hasShared = c.shared_titles.length > 0;
                return (
                  <button
                    key={c.id}
                    onClick={() => setActivePersonId(c.id)}
                    className={`group flex flex-col overflow-hidden rounded-2xl border text-left transition hover:-translate-y-0.5 ${
                      hasShared
                        ? "border-amber-400/50 bg-amber-500/[0.06]"
                        : "border-white/[0.07] bg-[#11141D] hover:border-white/20"
                    }`}
                  >
                    <div className="relative aspect-[3/4] w-full overflow-hidden bg-zinc-900">
                      {avatar ? (
                        <img
                          src={avatar}
                          alt={c.name}
                          loading="lazy"
                          className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-zinc-600">
                          <User className="h-8 w-8" />
                        </div>
                      )}
                      {hasShared && (
                        <div className="absolute bottom-2 left-2 right-2 rounded-lg bg-amber-400/95 px-2 py-0.5 text-[10px] font-bold text-zinc-950 truncate">
                          Also in {c.shared_titles[0].title}
                        </div>
                      )}
                    </div>
                    <div className="p-2.5">
                      <div className="truncate text-xs font-semibold text-white group-hover:text-amber-300">
                        {c.name}
                      </div>
                      {c.character && <div className="truncate text-[11px] text-zinc-400">{c.character}</div>}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        )}

        {/* Seasons & Episodes Explorer (TV) */}
        {detail.media_type === "tv" && detail.seasons.length > 0 && (
          <section className="rounded-2xl border border-white/10 bg-[#11141D] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-amber-400" />
                <h2 className="text-lg font-semibold text-white">Seasons & Episodes</h2>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {detail.seasons.map((s) => (
                  <button
                    key={s.season_number}
                    onClick={() => setSelectedSeason(s.season_number)}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${
                      selectedSeason === s.season_number
                        ? "bg-amber-400 text-zinc-950"
                        : "border border-white/10 bg-white/[0.04] text-zinc-300 hover:bg-white/10"
                    }`}
                  >
                    {s.season_number === 0 ? "Specials" : `S${s.season_number}`} ({s.episode_count})
                  </button>
                ))}
              </div>
            </div>

            {loadingSeason ? (
              <div className="mt-4 space-y-3">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="h-20 rounded-xl skeleton-shimmer" />
                ))}
              </div>
            ) : seasonData ? (
              <div className="mt-4 space-y-3">
                {seasonData.episodes.map((ep) => {
                  const still = imageProxyUrl(ep.still_path, "w300");
                  return (
                    <div
                      key={ep.id}
                      className="flex flex-col sm:flex-row gap-4 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3"
                    >
                      <div className="h-24 w-40 shrink-0 overflow-hidden rounded-lg bg-zinc-900">
                        {still ? (
                          <img src={still} alt={ep.name} loading="lazy" className="h-full w-full object-cover" />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-xs text-zinc-600">
                            E{ep.episode_number}
                          </div>
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="text-sm font-semibold text-white">
                            <span className="font-mono-tech text-amber-400 mr-2">
                              S{String(ep.season_number).padStart(2, "0")}E{String(ep.episode_number).padStart(2, "0")}
                            </span>
                            {ep.name}
                          </h3>
                          <div className="flex items-center gap-2 font-mono-tech text-[11px] text-zinc-400">
                            {ep.air_date && <span>{ep.air_date}</span>}
                            {ep.runtime && <span>· {ep.runtime}m</span>}
                          </div>
                        </div>
                        {ep.overview && (
                          <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-zinc-400">{ep.overview}</p>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : null}
          </section>
        )}

        {/* Similar & Recommended */}
        {detail.recommendations.length > 0 && (
          <section>
            <div className="mb-4 flex items-center gap-2">
              <Flame className="h-4 w-4 text-amber-400" />
              <h2 className="text-lg font-semibold text-white">You Might Also Like</h2>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
              {detail.recommendations.slice(0, 6).map((rec) => (
                <MediaCard key={`${rec.media_type}-${rec.tmdb_id}`} item={rec} />
              ))}
            </div>
          </section>
        )}
      </div>

      <PersonModal personId={activePersonId} onClose={() => setActivePersonId(null)} />
    </div>
  );
}
