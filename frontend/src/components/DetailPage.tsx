import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useScrollLock, useSwipeToDismiss } from "../hooks/useScrollLock";
import { subscribeCacheUpdated } from "../api/cache";
import {
  ArrowLeft,
  Bookmark,
  BookOpen,
  Check,
  CheckCheck,
  ChevronDown,
  Clock,
  ExternalLink,
  Eye,
  EyeOff,
  Flame,
  Layers,
  ListPlus,
  Play,
  RotateCcw,
  Search,
  Server,
  Sparkles,
  Star,
  Trash2,
  Tv,
  User,
  X,
  Zap,
} from "lucide-react";
import {
  api,
  CustomList,
  EpisodeItem,
  EpisodeLog,
  imageProxyUrl,
  LibraryStatus,
  MediaDetail,
  MediaType,
  MovieCollectionResponse,
  REACTION_TAGS,
  ReactionTag,
  RewatchCycle,
  SeasonDetailResponse,
  ShowProgressResponse,
  UserProfile,
} from "../api/client";
import { EpisodeJournalModal } from "./EpisodeJournalModal";
import { MediaCard } from "./MediaCard";
import { PersonModal } from "./PersonModal";
import { StarRating } from "./StarRating";

interface DetailPageProps {
  country: string;
  markSignal: number;
  user: UserProfile;
  onUserUpdated: (u: UserProfile) => void;
}

type PriorWatchPrompt =
  | {
      kind: "episode";
      ep: EpisodeItem;
      priorSeasons: number[];
      priorEpisodesCount: number;
    }
  | {
      kind: "season";
      seasonNumber: number;
      priorSeasons: number[];
    };

const STATUS_OPTIONS: LibraryStatus[] = [
  "Watching",
  "Plan to Watch",
  "On Hold",
  "Completed",
  "Dropped",
];

export function DetailPage({ country, markSignal, user, onUserUpdated }: DetailPageProps) {
  const { mediaType, id } = useParams<{ mediaType: string; id: string }>();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const validType: MediaType = mediaType === "movie" ? "movie" : "tv";
  const tmdbId = Number(id);

  const [detail, setDetail] = useState<MediaDetail | null>(null);
  const [collection, setCollection] = useState<MovieCollectionResponse | null>(null);
  const [progress, setProgress] = useState<ShowProgressResponse | null>(null);
  const [movieCycles, setMovieCycles] = useState<RewatchCycle[]>([]);
  const [lists, setLists] = useState<CustomList[]>([]);
  const [notesDraft, setNotesDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingLib, setSavingLib] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [selectedSeason, setSelectedSeason] = useState<number | null>(null);
  const userPickedSeasonRef = useRef(false);
  const scrolledTargetRef = useRef<string | null>(null);
  const [highlightedEp, setHighlightedEp] = useState<string | null>(null);
  const [seasonData, setSeasonData] = useState<SeasonDetailResponse | null>(null);
  const [loadingSeason, setLoadingSeason] = useState(false);
  const [peekedEpisodes, setPeekedEpisodes] = useState<Record<string, boolean>>({});

  const [journalEp, setJournalEp] = useState<EpisodeItem | null>(null);
  const [activePersonId, setActivePersonId] = useState<number | null>(null);
  const [priorWatchPrompt, setPriorWatchPrompt] = useState<PriorWatchPrompt | null>(null);
  const [applyingPriorWatch, setApplyingPriorWatch] = useState(false);
  const [trailerKey, setTrailerKey] = useState<string | null>(null);
  const [xrefOpen, setXrefOpen] = useState(false);
  const [creditsFilter, setCreditsFilter] = useState<"all" | "cast" | "crew">("all");
  const [allCreditsOpen, setAllCreditsOpen] = useState(false);

  useScrollLock(allCreditsOpen || Boolean(priorWatchPrompt) || Boolean(trailerKey));
  const creditsSwipeDismiss = useSwipeToDismiss(() => setAllCreditsOpen(false));
  const [creditsSearch, setCreditsSearch] = useState("");
  const [nudgeOpen, setNudgeOpen] = useState(false);
  const [nudgeProfiles, setNudgeProfiles] = useState<Array<{ id: number; display_name: string }>>([]);
  const [nudgeRecipient, setNudgeRecipient] = useState<number>(0);
  const [nudgeMystery, setNudgeMystery] = useState(false);
  const [nudgeNote, setNudgeNote] = useState("");
  const [arrStatus, setArrStatus] = useState<{ configured: boolean; provider: string | null }>({
    configured: false,
    provider: null,
  });
  const [requestingArr, setRequestingArr] = useState(false);

  useEffect(() => {
    api.arrStatus().then((s) => setArrStatus({ configured: s.configured, provider: s.provider })).catch(() => {});
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2600);
  }, []);

  const refreshTracking = useCallback(async () => {
    if (!tmdbId || Number.isNaN(tmdbId)) return;
    if (validType === "tv") {
      const p = await api.showProgress(tmdbId).catch(() => null);
      if (p) setProgress(p);
    } else {
      const c = await api.rewatchCycles("movie", tmdbId).catch(() => []);
      setMovieCycles(c);
    }
  }, [tmdbId, validType]);

  useEffect(() => {
    if (!tmdbId || Number.isNaN(tmdbId)) return;
    let cancelled = false;
    userPickedSeasonRef.current = false;
    setLoading(true);
    setError(null);
    setSeasonData(null);
    setSelectedSeason(null);
    setProgress(null);
    setCollection(null);
    setXrefOpen(false);
    setCreditsFilter("all");
    setAllCreditsOpen(false);
    setCreditsSearch("");

    const progressPromise =
      validType === "tv" ? api.showProgress(tmdbId).catch(() => null) : Promise.resolve(null);

    Promise.all([api.detail(validType, tmdbId, country), progressPromise])
      .then(([res, prog]) => {
        if (cancelled) return;
        setDetail(res);
        setNotesDraft(res.library_entry?.notes || "");
        if (prog) setProgress(prog);

        if (validType === "tv") {
          const regular = res.seasons
            .filter((s) => s.season_number >= 1 && s.episode_count > 0)
            .sort((a, b) => a.season_number - b.season_number);
          const urlSeasonRaw = searchParams.get("season");
          const urlSeasonNum = urlSeasonRaw !== null ? Number(urlSeasonRaw) : NaN;
          const urlSeasonValid =
            !Number.isNaN(urlSeasonNum) && res.seasons.some((s) => s.season_number === urlSeasonNum);

          let targetSeason = urlSeasonValid
            ? urlSeasonNum
            : regular[0]?.season_number ?? res.seasons[0]?.season_number ?? null;

          if (!urlSeasonValid && prog && regular.length > 0 && prog.watched_regular_count > 0) {
            const firstIncomplete = regular.find((s) => {
              const sp = prog.season_progress.find((x) => x.season_number === s.season_number);
              return (sp?.watched_count ?? 0) < s.episode_count;
            });
            targetSeason = (firstIncomplete ?? regular[regular.length - 1]).season_number;
          }
          if (!userPickedSeasonRef.current && targetSeason !== null) {
            setSelectedSeason(targetSeason);
          }
        } else {
          api.rewatchCycles("movie", tmdbId).then((c) => !cancelled && setMovieCycles(c)).catch(() => {});
          api.movieCollection(tmdbId).then((c) => !cancelled && setCollection(c)).catch(() => {});
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load details");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    api.lists().then((l) => !cancelled && setLists(l)).catch(() => {});

    const unsubDetail = subscribeCacheUpdated(`/api/media/${validType}/${tmdbId}`, (_url, data) => {
      if (!cancelled && data && typeof data === "object") {
        setDetail(data as MediaDetail);
      }
    });
    const unsubProgress =
      validType === "tv"
        ? subscribeCacheUpdated(`/api/tracking/shows/${tmdbId}/progress`, (_url, data) => {
            if (!cancelled && data && typeof data === "object") {
              setProgress(data as ShowProgressResponse);
            }
          })
        : () => {};

    return () => {
      cancelled = true;
      unsubDetail();
      unsubProgress();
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

  useEffect(() => {
    if (validType !== "tv" || loadingSeason || !seasonData || !tmdbId) return;
    const epParam = searchParams.get("episode");
    const targetEp = epParam !== null ? Number(epParam) : NaN;
    if (Number.isNaN(targetEp)) return;
    const seasonParam = searchParams.get("season");
    if (seasonParam !== null && Number(seasonParam) !== seasonData.season_number) return;

    const targetKey = `${tmdbId}-${seasonData.season_number}-${targetEp}`;
    if (scrolledTargetRef.current === targetKey) return;

    const el = document.getElementById(`ep-${seasonData.season_number}-${targetEp}`);
    if (!el) return;
    scrolledTargetRef.current = targetKey;
    setHighlightedEp(`${seasonData.season_number}-${targetEp}`);
    requestAnimationFrame(() => {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    const timer = window.setTimeout(() => setHighlightedEp(null), 3200);
    return () => window.clearTimeout(timer);
  }, [validType, tmdbId, loadingSeason, seasonData, searchParams]);

  useEffect(() => {
    if (!allCreditsOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAllCreditsOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [allCreditsOpen]);

  const upsertTitleMeta = useCallback(
    async (patch: {
      status?: LibraryStatus;
      include_specials?: boolean;
      rating?: number;
      clear_rating?: boolean;
      reaction_tag?: ReactionTag;
      clear_reaction?: boolean;
      notes?: string;
    }) => {
      if (!detail || savingLib) return;
      setSavingLib(true);
      try {
        const entry = await api.upsertLibrary({
          tmdb_id: detail.tmdb_id,
          media_type: detail.media_type,
          title: detail.title,
          poster_path: detail.poster_path,
          ...patch,
        });
        setDetail((prev) => (prev ? { ...prev, library_entry: entry } : prev));
        if (patch.status) showToast(`Saved as "${patch.status}"`);
        else showToast("Saved");
      } catch (err) {
        showToast(err instanceof Error ? err.message : "Save failed");
      } finally {
        setSavingLib(false);
      }
    },
    [detail, savingLib, showToast]
  );

  const isTvEndedOrCanceled =
    detail?.media_type === "tv" && (detail.status === "Ended" || detail.status === "Canceled");
  const allRegularSeasonsWatched = Boolean(
    progress &&
      progress.total_regular_episodes > 0 &&
      progress.season_progress.every((sp) => sp.watched_count >= sp.episode_count)
  );
  const canMarkTvCompleted = isTvEndedOrCanceled && allRegularSeasonsWatched;

  const markSignalRef = useRef({ detail, canMarkTvCompleted, upsertTitleMeta });
  markSignalRef.current = { detail, canMarkTvCompleted, upsertTitleMeta };

  useEffect(() => {
    const cur = markSignalRef.current;
    if (markSignal === 0 || !cur.detail) return;
    let nextStatus: LibraryStatus;
    if (cur.detail.media_type === "movie") {
      nextStatus = cur.detail.library_entry?.status === "Completed" ? "Watching" : "Completed";
    } else if (cur.detail.library_entry?.status === "Completed") {
      nextStatus = "Watching";
    } else if (cur.detail.library_entry?.status === "Watching" && cur.canMarkTvCompleted) {
      nextStatus = "Completed";
    } else if (cur.detail.library_entry?.status === "Watching") {
      nextStatus = "Plan to Watch";
    } else {
      nextStatus = "Watching";
    }
    void cur.upsertTitleMeta({ status: nextStatus });
  }, [markSignal]);

  const handleRemoveLibrary = async () => {
    if (!detail || savingLib) return;
    setSavingLib(true);
    try {
      await api.removeLibrary(detail.media_type, detail.tmdb_id);
      setDetail((prev) => (prev ? { ...prev, library_entry: null } : prev));
      setNotesDraft("");
      showToast("Removed from library");
    } finally {
      setSavingLib(false);
    }
  };

  const getPriorUnwatchedSeasons = (targetSeason: number): number[] => {
    if (!detail || targetSeason <= 1) return [];
    const incomplete: number[] = [];
    for (const s of detail.seasons) {
      if (s.season_number < 1 || s.season_number >= targetSeason || s.episode_count <= 0) {
        continue;
      }
      const sp = progress?.season_progress.find((item) => item.season_number === s.season_number);
      const watchedCount = sp?.watched_count ?? 0;
      if (watchedCount < s.episode_count) {
        incomplete.push(s.season_number);
      }
    }
    return incomplete.sort((a, b) => a - b);
  };

  const watchSingleEpisode = async (ep: EpisodeItem) => {
    if (!detail) return;
    const nextProgress = await api.watchEpisode({
      tmdb_id: detail.tmdb_id,
      season_number: ep.season_number,
      episode_number: ep.episode_number,
    });
    setProgress(nextProgress);
    const updatedDetail = await api.detail(validType, tmdbId, country);
    setDetail(updatedDetail);
  };

  const markSingleSeason = async (seasonNumber: number, watched: boolean) => {
    if (!detail) return;
    const nextProgress = await api.markSeason(detail.tmdb_id, seasonNumber, watched);
    setProgress(nextProgress);
    const updatedDetail = await api.detail(validType, tmdbId, country);
    setDetail(updatedDetail);
    showToast(watched ? `Marked Season ${seasonNumber} watched` : `Cleared Season ${seasonNumber}`);
  };

  const toggleEpisode = async (ep: EpisodeItem, watched: boolean) => {
    if (!detail) return;
    if (watched) {
      const nextProgress = await api.unwatchEpisode(detail.tmdb_id, ep.season_number, ep.episode_number);
      setProgress(nextProgress);
      const updatedDetail = await api.detail(validType, tmdbId, country);
      setDetail(updatedDetail);
      return;
    }

    if (ep.season_number >= 1) {
      const watchedKeys = new Set(
        (progress?.watched_episodes ?? []).map((l) => `${l.season_number}-${l.episode_number}`)
      );
      const priorSeasons = getPriorUnwatchedSeasons(ep.season_number);
      const priorEpisodesCount = (seasonData?.episodes ?? []).filter(
        (prev) =>
          prev.season_number === ep.season_number &&
          prev.episode_number >= 1 &&
          prev.episode_number < ep.episode_number &&
          !watchedKeys.has(`${prev.season_number}-${prev.episode_number}`)
      ).length;

      if (priorSeasons.length > 0 || priorEpisodesCount > 0) {
        setPriorWatchPrompt({
          kind: "episode",
          ep,
          priorSeasons,
          priorEpisodesCount,
        });
        return;
      }
    }

    await watchSingleEpisode(ep);
  };

  const handleMarkSeason = async (watched: boolean) => {
    if (!detail || selectedSeason === null) return;
    if (watched && selectedSeason >= 1) {
      const priorSeasons = getPriorUnwatchedSeasons(selectedSeason);
      if (priorSeasons.length > 0) {
        setPriorWatchPrompt({
          kind: "season",
          seasonNumber: selectedSeason,
          priorSeasons,
        });
        return;
      }
    }
    await markSingleSeason(selectedSeason, watched);
  };

  const handleConfirmPriorWatch = async (markAllEarlier: boolean) => {
    if (!detail || !priorWatchPrompt || applyingPriorWatch) return;
    setApplyingPriorWatch(true);
    try {
      if (priorWatchPrompt.kind === "episode") {
        const { ep } = priorWatchPrompt;
        if (markAllEarlier) {
          const nextProgress = await api.markUpToHere(detail.tmdb_id, ep.season_number, ep.episode_number);
          setProgress(nextProgress);
          const updatedDetail = await api.detail(validType, tmdbId, country);
          setDetail(updatedDetail);
          showToast(
            `Marked all regular episodes up to S${String(ep.season_number).padStart(2, "0")}E${String(
              ep.episode_number
            ).padStart(2, "0")}`
          );
        } else {
          await watchSingleEpisode(ep);
        }
      } else {
        const { seasonNumber } = priorWatchPrompt;
        if (markAllEarlier) {
          const nextProgress = await api.markUpToHere(detail.tmdb_id, seasonNumber);
          setProgress(nextProgress);
          const updatedDetail = await api.detail(validType, tmdbId, country);
          setDetail(updatedDetail);
          showToast(`Marked Seasons 1–${seasonNumber} watched`);
        } else {
          await markSingleSeason(seasonNumber, true);
        }
      }
      setPriorWatchPrompt(null);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Update failed");
    } finally {
      setApplyingPriorWatch(false);
    }
  };

  const handleMarkUpToHere = async (ep: EpisodeItem) => {
    if (!detail) return;
    const nextProgress = await api.markUpToHere(detail.tmdb_id, ep.season_number, ep.episode_number);
    setProgress(nextProgress);
    const updatedDetail = await api.detail(validType, tmdbId, country);
    setDetail(updatedDetail);
    showToast(`Marked watched up to S${ep.season_number}E${ep.episode_number}`);
  };

  const handleStartRewatch = async () => {
    if (!detail) return;
    const cycles = await api.startRewatch(detail.media_type, detail.tmdb_id);
    if (validType === "tv") {
      await refreshTracking();
    } else {
      setMovieCycles(cycles);
    }
    const updatedDetail = await api.detail(validType, tmdbId, country);
    setDetail(updatedDetail);
    showToast("Started new rewatch cycle");
  };

  const handleCompleteCycle = async () => {
    if (!detail) return;
    const cycles = await api.completeRewatch(detail.media_type, detail.tmdb_id, {
      rating: detail.library_entry?.rating ?? undefined,
    });
    if (validType === "tv") {
      await refreshTracking();
    } else {
      setMovieCycles(cycles);
    }
    const updatedDetail = await api.detail(validType, tmdbId, country);
    setDetail(updatedDetail);
    showToast("Watch cycle marked completed");
  };

  const handleAddToList = async (listId: number) => {
    if (!detail || !listId) return;
    await api.addToList(listId, detail.media_type, detail.tmdb_id);
    const target = lists.find((l) => l.id === listId);
    showToast(`Added to "${target?.name ?? "List"}"`);
  };

  const toggleSpoilerShield = async () => {
    const updated = await api.updateMe({ spoiler_shield: !user.spoiler_shield });
    onUserUpdated(updated);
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

  const backdropUrl = imageProxyUrl(detail.backdrop_path, "original");
  const posterUrl = imageProxyUrl(detail.poster_path, "w780");
  const accentHex = detail.accent.dominant_hex || "#F59E0B";
  const wp = detail.watch_providers;
  const hasProviders =
    wp.flatrate.length > 0 || wp.free.length > 0 || wp.rent.length > 0 || wp.buy.length > 0;
  const activeCast = detail.media_type === "tv" && seasonData?.cast?.length ? seasonData.cast : detail.cast;
  const activeCrew = detail.media_type === "tv" && seasonData?.crew?.length ? seasonData.crew : detail.crew;
  const seasonCastLabel =
    detail.media_type === "tv" && seasonData?.cast?.length
      ? seasonData.season_number === 0
        ? "Specials"
        : `Season ${seasonData.season_number}`
      : null;
  const castWithOverlaps = activeCast.filter((c) => c.shared_titles.length > 0);

  const watchedMap = new Map<string, EpisodeLog>();
  for (const log of progress?.watched_episodes ?? []) {
    watchedMap.set(`${log.season_number}-${log.episode_number}`, log);
  }
  const activeCycles = validType === "tv" ? (progress?.rewatch_cycles ?? []) : movieCycles;
  const seasonProgressEntry = progress?.season_progress.find((sp) => sp.season_number === selectedSeason);
  const seasonAllWatched =
    Boolean(seasonProgressEntry) &&
    seasonProgressEntry!.episode_count > 0 &&
    seasonProgressEntry!.watched_count >= seasonProgressEntry!.episode_count;

  return (
    <div className="relative pb-16">
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-[440px] opacity-25"
        style={{ background: `radial-gradient(ellipse at 50% 0%, ${accentHex}, transparent 70%)` }}
      />

      {toast && (
        <div className="fixed bottom-24 left-4 right-4 sm:left-auto sm:right-6 sm:bottom-6 z-50 flex items-center gap-2 rounded-xl border border-amber-400/40 bg-[#11141D] px-4 py-2.5 text-sm font-medium text-amber-200 shadow-2xl">
          <Check className="h-4 w-4 text-amber-400" />
          {toast}
        </div>
      )}

      {/* Hero Backdrop Banner */}
      <div className="relative mx-auto max-w-7xl px-3.5 pt-4 sm:px-6 sm:pt-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => (window.history.length > 1 ? navigate(-1) : navigate("/"))}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D]/90 px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-white/25 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back
          </button>

          {user.role === "admin" && user.debug_mode && (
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
          )}
        </div>

        <div className="relative overflow-hidden rounded-3xl border border-white/10 bg-[#11141D]">
          {backdropUrl && (
            <div className="absolute inset-0">
              <img src={backdropUrl} alt="" className="h-full w-full object-cover opacity-35" />
              <div className="absolute inset-0 bg-gradient-to-t from-[#090A0F] via-[#090A0F]/80 to-[#090A0F]/35" />
              <div className="absolute inset-0 bg-gradient-to-r from-[#090A0F] via-[#090A0F]/75 to-transparent" />
            </div>
          )}

          <div className="relative z-10 flex flex-col md:flex-row gap-5 md:gap-7 p-4 sm:p-8 lg:p-10">
            <div className="mx-auto md:mx-0 w-36 sm:w-48 shrink-0">
              <div className="overflow-hidden rounded-2xl border border-white/15 bg-zinc-900 shadow-2xl">
                {posterUrl ? (
                  <img
                    src={posterUrl}
                    alt={detail.title}
                    decoding="async"
                    className="aspect-[2/3] w-full object-cover"
                  />
                ) : (
                  <div className="flex aspect-[2/3] items-center justify-center text-zinc-500">
                    <Tv className="h-10 w-10" />
                  </div>
                )}
              </div>
            </div>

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
                {progress && progress.total_regular_episodes > 0 && (
                  <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 font-mono-tech text-emerald-300">
                    {progress.watched_regular_count}/{progress.total_regular_episodes} eps watched
                  </span>
                )}
                {detail.in_media_server.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-md border border-sky-400/40 bg-sky-400/15 px-2 py-0.5 font-mono-tech uppercase text-sky-200">
                    <Server className="h-3 w-3" /> In My {detail.in_media_server.join(" / ")}
                  </span>
                )}
              </div>

              <div>
                <h1 className="font-display text-3xl sm:text-5xl tracking-tight text-white">{detail.title}</h1>
                {detail.tagline && <p className="mt-1 text-sm italic text-zinc-400">“{detail.tagline}”</p>}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <a
                  href={`https://www.themoviedb.org/${detail.media_type}/${detail.tmdb_id}`}
                  target="_blank"
                  rel="noreferrer"
                  title="Open on TMDB in new tab"
                  className="group inline-flex items-center gap-1.5 rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-1.5 text-sm font-semibold text-amber-300 transition hover:border-amber-400/60 hover:bg-amber-400/20"
                >
                  <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                  <span>{detail.vote_average > 0 ? detail.vote_average.toFixed(1) : "—"}</span>
                  <span className="text-xs font-normal text-amber-200/80">TMDB</span>
                  <ExternalLink className="h-3 w-3 opacity-60 transition group-hover:opacity-100" />
                </a>

                {(detail.imdb_rating || detail.external_ids.imdb_id) &&
                  (detail.external_ids.imdb_id ? (
                    <a
                      href={`https://www.imdb.com/title/${detail.external_ids.imdb_id}/`}
                      target="_blank"
                      rel="noreferrer"
                      title="Open on IMDb in new tab"
                      className="group inline-flex items-center gap-1.5 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-3 py-1.5 text-sm font-semibold text-yellow-300 transition hover:border-yellow-400/60 hover:bg-yellow-500/20"
                    >
                      <span>{detail.imdb_rating ? `IMDb ${detail.imdb_rating.toFixed(1)}` : "IMDb"}</span>
                      <ExternalLink className="h-3 w-3 opacity-60 transition group-hover:opacity-100" />
                    </a>
                  ) : (
                    <div className="flex items-center gap-1.5 rounded-xl border border-yellow-500/30 bg-yellow-500/10 px-3 py-1.5 text-sm font-semibold text-yellow-300">
                      <span>IMDb {detail.imdb_rating!.toFixed(1)}</span>
                    </div>
                  ))}

                {detail.trailers && detail.trailers.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setTrailerKey(detail.trailers![0].key)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-400/35 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25"
                  >
                    <Play className="h-3.5 w-3.5 fill-rose-300 text-rose-300" />
                    Watch Trailer
                  </button>
                )}

                {arrStatus.configured && (
                  <button
                    type="button"
                    disabled={requestingArr}
                    onClick={async () => {
                      setRequestingArr(true);
                      try {
                        await api.requestMediaViaArr(detail.media_type, detail.tmdb_id, detail.title);
                        showToast(`Requested via ${arrStatus.provider}`);
                      } catch (err) {
                        showToast(err instanceof Error ? err.message : "Request failed");
                      } finally {
                        setRequestingArr(false);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-sky-400/35 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/25 disabled:opacity-60"
                  >
                    <Zap className="h-3.5 w-3.5" />
                    {requestingArr ? "Requesting..." : `Request (${arrStatus.provider})`}
                  </button>
                )}

                {lists.length > 0 && (
                  <div className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-2.5 py-1 text-xs">
                    <ListPlus className="h-3.5 w-3.5 text-amber-400" />
                    <select
                      defaultValue=""
                      onChange={(e) => {
                        const val = Number(e.target.value);
                        if (val) void handleAddToList(val);
                        e.target.value = "";
                      }}
                      className="bg-transparent text-zinc-200 focus:outline-none cursor-pointer"
                    >
                      <option value="" className="bg-[#11141D]">
                        Add to List...
                      </option>
                      {lists.map((l) => (
                        <option key={l.id} value={l.id} className="bg-[#11141D]">
                          {l.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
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

              {/* Library Status + Half-Star Rating + Reaction */}
              <div className="space-y-3 pt-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="mr-1 flex items-center gap-1 text-xs font-medium text-zinc-400">
                    <Bookmark className="h-3.5 w-3.5 text-amber-400" /> Library (<kbd className="font-mono-tech text-amber-300">m</kbd>):
                  </span>
                  {STATUS_OPTIONS.map((st) => {
                    const active = detail.library_entry?.status === st;
                    const tvCompleteBlocked =
                      detail.media_type === "tv" && st === "Completed" && !canMarkTvCompleted;
                    const disabledReason = !tvCompleteBlocked
                      ? undefined
                      : !isTvEndedOrCanceled
                        ? `Series is ${detail.status || "ongoing"} — only Ended or Canceled series can be marked Completed`
                        : "Mark all regular seasons as watched (excluding Specials) before marking Completed";
                    return (
                      <button
                        key={st}
                        disabled={savingLib || tvCompleteBlocked}
                        title={disabledReason}
                        onClick={() => void upsertTitleMeta({ status: st })}
                        className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                          active
                            ? "bg-amber-400 text-zinc-950 shadow-lg shadow-amber-500/20"
                            : tvCompleteBlocked
                              ? "cursor-not-allowed border border-white/5 bg-white/[0.02] text-zinc-600"
                              : "border border-white/10 bg-white/[0.04] text-zinc-300 hover:border-amber-400/40 hover:text-white"
                        }`}
                      >
                        {st}
                      </button>
                    );
                  })}
                  {detail.media_type === "tv" && detail.library_entry && (
                    <label className="ml-2 flex items-center gap-1.5 text-xs text-zinc-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={Boolean(detail.library_entry.include_specials)}
                        onChange={(e) => void upsertTitleMeta({ include_specials: e.target.checked })}
                        className="accent-amber-400"
                      />
                      Include Specials (S00)
                    </label>
                  )}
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

                {/* Personal Half-Star Rating & Reaction Tags */}
                <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-white/[0.07] bg-black/30 px-4 py-3">
                  <StarRating
                    value={detail.library_entry?.rating ?? null}
                    onChange={(next) =>
                      void upsertTitleMeta(
                        next === null ? { clear_rating: true } : { rating: next }
                      )
                    }
                  />
                  <div className="flex flex-wrap items-center gap-1.5">
                    {REACTION_TAGS.map((tag) => {
                      const active = detail.library_entry?.reaction_tag === tag;
                      return (
                        <button
                          key={tag}
                          onClick={() =>
                            void upsertTitleMeta(
                              active ? { clear_reaction: true } : { reaction_tag: tag }
                            )
                          }
                          className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                            active
                              ? "bg-amber-400 text-zinc-950"
                              : "border border-white/10 bg-white/[0.03] text-zinc-400 hover:text-white"
                          }`}
                        >
                          {tag}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="mx-auto mt-8 max-w-7xl space-y-10 px-4 sm:px-6">
        {/* Binge Calculator + OTT + Rewatch & Notes */}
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
          </div>

          {/* Regional OTT Streaming Badges */}
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5">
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
                  TMDB <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>

            {!hasProviders ? (
              <div className="mt-4 rounded-xl border border-dashed border-white/10 p-4 text-xs text-zinc-400">
                No streaming/rent/buy listings reported for <span className="font-mono-tech">{wp.country_code}</span>.
              </div>
            ) : (
              <div className="mt-4 space-y-2.5">
                {[
                  { label: "Stream", items: wp.flatrate },
                  { label: "Free", items: wp.free },
                  { label: "Rent", items: wp.rent },
                  { label: "Buy", items: wp.buy },
                ]
                  .filter((grp) => grp.items.length > 0)
                  .map((grp) => (
                    <div key={grp.label} className="flex flex-wrap items-center gap-2">
                      <span className="w-12 shrink-0 text-[11px] font-medium uppercase tracking-wider text-zinc-400">
                        {grp.label}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {grp.items.map((p) => {
                          const logo = imageProxyUrl(p.logo_path, "w185");
                          return (
                            <div
                              key={`${grp.label}-${p.provider_id}`}
                              className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-xs text-zinc-200"
                            >
                              {logo && (
                                <img src={logo} alt={p.provider_name} className="h-4 w-4 rounded object-cover" />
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

          {/* Rewatch Engine & Private Notes */}
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <RotateCcw className="h-4 w-4 text-amber-400" />
                Rewatch Engine & Notes
              </div>
              <div className="flex gap-1.5">
                {detail.media_type === "movie" && (
                  <button
                    onClick={() => void handleCompleteCycle()}
                    className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/20"
                  >
                    Log Watch
                  </button>
                )}
                <button
                  onClick={() => void handleStartRewatch()}
                  className="rounded-lg border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-[11px] font-semibold text-amber-300 hover:bg-amber-400/20"
                >
                  + Rewatch
                </button>
              </div>
            </div>

            {activeCycles.length > 0 && (
              <div className="max-h-24 overflow-y-auto space-y-1.5 pr-1">
                {activeCycles.map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between rounded-lg border border-white/[0.06] bg-white/[0.02] px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="font-semibold text-zinc-200">
                      {c.cycle_number === 0 ? "Initial Watch" : `Rewatch #${c.cycle_number}`}
                    </span>
                    <span className="font-mono-tech text-zinc-400">
                      {c.completed_at
                        ? `Finished ${new Date(c.completed_at).toLocaleDateString()}`
                        : `Started ${new Date(c.started_at).toLocaleDateString()}`}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              <textarea
                rows={2}
                value={notesDraft}
                onChange={(e) => setNotesDraft(e.target.value)}
                placeholder="Private review or notes..."
                className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white focus:border-amber-400/60 focus:outline-none"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setNudgeOpen((o) => !o);
                    if (nudgeProfiles.length === 0) {
                      api
                        .profiles()
                        .then((ps) => {
                          const others = ps.filter((p) => p.id !== user.id);
                          setNudgeProfiles(others);
                          if (others[0]) setNudgeRecipient(others[0].id);
                        })
                        .catch(() => {});
                    }
                  }}
                  className="rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-[11px] font-semibold text-zinc-300 hover:border-amber-400/40 hover:text-amber-300"
                >
                  Recommend to Housemate
                </button>
                <button
                  onClick={() => void upsertTitleMeta({ notes: notesDraft })}
                  className="rounded-lg bg-white/10 px-3 py-1 text-[11px] font-semibold text-zinc-200 hover:bg-white/20"
                >
                  Save Note
                </button>
              </div>
              {nudgeOpen && (
                <div className="mt-2 space-y-2 rounded-xl border border-amber-400/25 bg-[#090A0F] p-3 text-xs">
                  {nudgeProfiles.length === 0 ? (
                    <span className="text-zinc-500">No other active household profiles found.</span>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={nudgeRecipient}
                          onChange={(e) => setNudgeRecipient(Number(e.target.value))}
                          className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1 text-white"
                        >
                          {nudgeProfiles.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.display_name}
                            </option>
                          ))}
                        </select>
                        <label className="inline-flex items-center gap-1.5 text-zinc-300 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={nudgeMystery}
                            onChange={(e) => setNudgeMystery(e.target.checked)}
                            className="accent-amber-400"
                          />
                          Mystery sender
                        </label>
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={nudgeNote}
                          onChange={(e) => setNudgeNote(e.target.value)}
                          placeholder="Optional note (e.g. Watch tonight!)"
                          className="w-full rounded-lg border border-white/10 bg-[#11141D] px-2.5 py-1 text-white"
                        />
                        <button
                          type="button"
                          onClick={async () => {
                            if (!nudgeRecipient || !detail) return;
                            await api.createHouseholdNudge({
                              recipient_id: nudgeRecipient,
                              tmdb_id: detail.tmdb_id,
                              media_type: detail.media_type,
                              title: detail.title,
                              poster_path: detail.poster_path,
                              is_mystery: nudgeMystery,
                              note: nudgeNote.trim() || undefined,
                            });
                            setNudgeOpen(false);
                            setNudgeNote("");
                            setToast("Sent to household member!");
                          }}
                          className="shrink-0 rounded-lg bg-amber-400 px-3 py-1 font-semibold text-zinc-950 hover:bg-amber-300"
                        >
                          Send
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Cast Cross-Reference Highlight Banner (Collapsed by default) */}
        {castWithOverlaps.length > 0 && (
          <div className="rounded-2xl border border-amber-400/30 bg-gradient-to-r from-amber-500/[0.08] to-transparent">
            <button
              type="button"
              onClick={() => setXrefOpen((o) => !o)}
              className="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left"
            >
              <span className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                <Sparkles className="h-4 w-4 shrink-0" />
                Where Have I Seen Them? ({castWithOverlaps.length} library connection{castWithOverlaps.length === 1 ? "" : "s"})
              </span>
              <ChevronDown
                className={`h-4 w-4 shrink-0 text-amber-300 transition-transform ${xrefOpen ? "rotate-180" : ""}`}
              />
            </button>
            {xrefOpen && (
              <div className="flex flex-wrap gap-2.5 border-t border-amber-400/15 px-5 pb-4 pt-3">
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
            )}
          </div>
        )}

        {/* Cast & Crew Single Horizontal Scrollable Row */}
        {(activeCast.length > 0 || activeCrew.length > 0) && (() => {
          const allCredits = [
            ...activeCast.map((c) => ({
              key: `cast-${c.id}-${c.order}`,
              id: c.id,
              name: c.name,
              role: c.character || "Cast",
              profile_path: c.profile_path,
              shared_titles: c.shared_titles,
              kind: "cast" as const,
            })),
            ...activeCrew.map((c, idx) => ({
              key: `crew-${c.id}-${c.job}-${idx}`,
              id: c.id,
              name: c.name,
              role: c.job || c.department || "Crew",
              profile_path: c.profile_path,
              shared_titles: c.shared_titles,
              kind: "crew" as const,
            })),
          ];
          const filteredCredits =
            creditsFilter === "all"
              ? allCredits
              : allCredits.filter((x) => x.kind === creditsFilter);
          const modalCredits = creditsSearch.trim()
            ? filteredCredits.filter(
                (x) =>
                  x.name.toLowerCase().includes(creditsSearch.trim().toLowerCase()) ||
                  x.role.toLowerCase().includes(creditsSearch.trim().toLowerCase())
              )
            : filteredCredits;

          return (
            <section>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex items-center gap-3">
                  <h2 className="text-lg font-semibold text-white">
                    Cast &amp; Crew
                    {seasonCastLabel && (
                      <span className="ml-2 text-xs font-medium text-amber-300/80">· {seasonCastLabel}</span>
                    )}
                  </h2>
                  <div className="flex items-center gap-1 rounded-xl border border-white/10 bg-[#11141D] p-1 text-xs">
                    {[
                      { id: "all", label: `All (${allCredits.length})` },
                      { id: "cast", label: `Cast (${activeCast.length})` },
                      { id: "crew", label: `Crew (${activeCrew.length})` },
                    ].map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setCreditsFilter(tab.id as "all" | "cast" | "crew")}
                        className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                          creditsFilter === tab.id
                            ? "bg-amber-400 text-zinc-950"
                            : "text-zinc-400 hover:text-white"
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setCreditsSearch("");
                    setAllCreditsOpen(true);
                  }}
                  className="rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs font-semibold text-amber-300 transition hover:border-amber-400/40"
                >
                  View All ({filteredCredits.length})
                </button>
              </div>

              <div className="flex gap-3.5 overflow-x-auto pb-2 snap-x touch-pan-x">
                {filteredCredits.slice(0, 30).map((c) => {
                  const avatar = imageProxyUrl(c.profile_path, "w342");
                  const hasShared = c.shared_titles.length > 0;
                  return (
                    <button
                      key={c.key}
                      onClick={() => setActivePersonId(c.id)}
                      className={`group w-32 sm:w-36 shrink-0 snap-start flex flex-col overflow-hidden rounded-2xl border text-left transition hover:-translate-y-0.5 ${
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
                            decoding="async"
                            className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                          />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-zinc-600">
                            <User className="h-8 w-8" />
                          </div>
                        )}
                        <span className="absolute right-1.5 top-1.5 rounded bg-black/70 px-1.5 py-0.5 font-mono-tech text-[9px] uppercase text-zinc-300">
                          {c.kind}
                        </span>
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
                        <div className="truncate text-[11px] text-zinc-400">{c.role}</div>
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* View All Cast & Crew Modal */}
              {allCreditsOpen && (
                <div
                  role="dialog"
                  aria-modal="true"
                  className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
                  onClick={() => setAllCreditsOpen(false)}
                >
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="flex max-h-[90vh] sm:max-h-[85vh] w-full max-w-4xl flex-col overflow-hidden rounded-t-3xl sm:rounded-3xl border border-white/10 bg-[#11141D] pb-[env(safe-area-inset-bottom)] shadow-2xl"
                  >
                    <div
                      {...creditsSwipeDismiss}
                      className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 p-5"
                    >
                      <div className="flex flex-wrap items-center gap-3">
                        <div>
                          <h3 className="text-lg font-bold text-white">
                            Full Cast &amp; Crew · {detail.title}
                            {seasonCastLabel ? ` (${seasonCastLabel})` : ""}
                          </h3>
                          <p className="text-xs text-zinc-400">
                            {modalCredits.length} people shown
                          </p>
                        </div>
                        <div className="flex items-center gap-1 rounded-xl border border-white/10 bg-[#090A0F] p-1 text-xs">
                          {[
                            { id: "all", label: `All (${allCredits.length})` },
                            { id: "cast", label: `Cast (${activeCast.length})` },
                            { id: "crew", label: `Crew (${activeCrew.length})` },
                          ].map((tab) => (
                            <button
                              key={`modal-tab-${tab.id}`}
                              type="button"
                              onClick={() => setCreditsFilter(tab.id as "all" | "cast" | "crew")}
                              className={`rounded-lg px-2 py-1 font-semibold transition ${
                                creditsFilter === tab.id
                                  ? "bg-amber-400 text-zinc-950"
                                  : "text-zinc-400 hover:text-white"
                              }`}
                            >
                              {tab.label}
                            </button>
                          ))}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="relative">
                          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                          <input
                            type="text"
                            value={creditsSearch}
                            onChange={(e) => setCreditsSearch(e.target.value)}
                            placeholder="Filter name or role..."
                            className="rounded-xl border border-white/10 bg-[#090A0F] py-1.5 pl-8 pr-3 text-xs text-white focus:border-amber-400/60 focus:outline-none"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => setAllCreditsOpen(false)}
                          className="rounded-xl border border-white/10 p-1.5 text-zinc-400 hover:text-white"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                    <div className="modal-scroll min-h-0 flex-1 overflow-y-auto p-5">
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
                        {modalCredits.map((c) => {
                          const avatar = imageProxyUrl(c.profile_path, "w342");
                          const hasShared = c.shared_titles.length > 0;
                          return (
                            <button
                              key={`modal-${c.key}`}
                              onClick={() => {
                                setAllCreditsOpen(false);
                                setActivePersonId(c.id);
                              }}
                              className={`group flex flex-col overflow-hidden rounded-2xl border text-left transition ${
                                hasShared
                                  ? "border-amber-400/50 bg-amber-500/[0.06]"
                                  : "border-white/[0.07] bg-[#090A0F] hover:border-white/25"
                              }`}
                            >
                              <div className="relative aspect-[3/4] w-full overflow-hidden bg-zinc-900">
                                {avatar ? (
                                  <img
                                    src={avatar}
                                    alt={c.name}
                                    loading="lazy"
                                    decoding="async"
                                    className="h-full w-full object-cover"
                                  />
                                ) : (
                                  <div className="flex h-full w-full items-center justify-center text-zinc-600">
                                    <User className="h-7 w-7" />
                                  </div>
                                )}
                                <span className="absolute right-1.5 top-1.5 rounded bg-black/70 px-1.5 py-0.5 font-mono-tech text-[9px] uppercase text-zinc-300">
                                  {c.kind}
                                </span>
                              </div>
                              <div className="p-2.5">
                                <div className="truncate text-xs font-semibold text-white group-hover:text-amber-300">
                                  {c.name}
                                </div>
                                <div className="truncate text-[11px] text-zinc-400">{c.role}</div>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </section>
          );
        })()}

        {/* Seasons & Episodes Explorer with Watch Controls & Spoiler Shield */}
        {detail.media_type === "tv" && detail.seasons.length > 0 && (
          <section className="rounded-2xl border border-white/10 bg-[#11141D] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-2">
                  <Layers className="h-4 w-4 text-amber-400" />
                  <h2 className="text-lg font-semibold text-white">Seasons & Episodes</h2>
                </div>
                {progress && progress.current_rewatch > 0 && (
                  <span className="rounded-md bg-sky-400/15 px-2 py-0.5 text-xs font-semibold text-sky-300">
                    Rewatch #{progress.current_rewatch}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {(() => {
                  const regularSeasons = detail.seasons
                    .filter((s) => s.season_number >= 1 && s.episode_count > 0)
                    .sort((a, b) => a.season_number - b.season_number);
                  const nextSeasonObj = regularSeasons.find((s) => {
                    const sp = progress?.season_progress.find((x) => x.season_number === s.season_number);
                    return (sp?.watched_count ?? 0) < s.episode_count;
                  });
                  if (!nextSeasonObj) return null;
                  const targetS = nextSeasonObj.season_number;
                  const nextEpObj =
                    seasonData?.season_number === targetS
                      ? seasonData.episodes.find((ep) => !watchedMap.has(`${ep.season_number}-${ep.episode_number}`))
                      : undefined;
                  const label = nextEpObj
                    ? `Next: S${String(targetS).padStart(2, "0")}E${String(nextEpObj.episode_number).padStart(2, "0")} ↓`
                    : `Next: S${String(targetS).padStart(2, "0")} ↓`;
                  return (
                    <button
                      type="button"
                      onClick={() => {
                        if (seasonData?.season_number === targetS && nextEpObj) {
                          const key = `${targetS}-${nextEpObj.episode_number}`;
                          const el = document.getElementById(`ep-${key}`);
                          if (el) {
                            setHighlightedEp(key);
                            el.scrollIntoView({ behavior: "smooth", block: "center" });
                            window.setTimeout(() => setHighlightedEp(null), 2600);
                          }
                        } else {
                          userPickedSeasonRef.current = true;
                          setSelectedSeason(targetS);
                          const nextParams = new URLSearchParams(searchParams);
                          nextParams.set("season", String(targetS));
                          nextParams.delete("episode");
                          setSearchParams(nextParams, { replace: true });
                        }
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-400/35 bg-amber-400/10 px-2.5 py-1 text-xs font-semibold text-amber-300 hover:bg-amber-400/20"
                    >
                      {label}
                    </button>
                  );
                })()}
                <button
                  onClick={() => void toggleSpoilerShield()}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium ${
                    user.spoiler_shield
                      ? "border-sky-400/40 bg-sky-400/15 text-sky-200"
                      : "border-white/10 text-zinc-400"
                  }`}
                >
                  {user.spoiler_shield ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                  Spoiler Shield
                </button>
                {selectedSeason !== null && (
                  <button
                    onClick={() => void handleMarkSeason(!seasonAllWatched)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition ${
                      seasonAllWatched
                        ? "border border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                        : "bg-amber-400 text-zinc-950 hover:bg-amber-300"
                    }`}
                  >
                    <CheckCheck className="h-3.5 w-3.5" />
                    {seasonAllWatched ? "Season Watched (Unmark)" : "Mark Season Watched"}
                  </button>
                )}
              </div>
            </div>

            <div className="mt-3 flex flex-wrap gap-1.5">
              {detail.seasons.map((s) => {
                const sp = progress?.season_progress.find((x) => x.season_number === s.season_number);
                return (
                  <button
                    key={s.season_number}
                    onClick={() => {
                      userPickedSeasonRef.current = true;
                      setSelectedSeason(s.season_number);
                      const nextParams = new URLSearchParams(searchParams);
                      nextParams.set("season", String(s.season_number));
                      setSearchParams(nextParams, { replace: true });
                    }}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${
                      selectedSeason === s.season_number
                        ? "bg-amber-400 text-zinc-950"
                        : "border border-white/10 bg-white/[0.04] text-zinc-300 hover:bg-white/10"
                    }`}
                  >
                    {s.season_number === 0 ? "Specials" : `S${s.season_number}`} (
                    {sp ? `${sp.watched_count}/${s.episode_count}` : s.episode_count})
                  </button>
                );
              })}
            </div>

            {loadingSeason ? (
              <div className="mt-4 space-y-3">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="h-20 rounded-xl skeleton-shimmer" />
                ))}
              </div>
            ) : seasonData ? (
              <div className="mt-4 space-y-3">
                {(() => {
                  const rated = seasonData.episodes.filter((e) => e.vote_average > 0);
                  if (rated.length < 2) return null;
                  const maxV = Math.max(...rated.map((e) => e.vote_average), 10);
                  const minV = Math.min(...rated.map((e) => e.vote_average), 0);
                  const span = Math.max(1, maxV - minV);
                  const peak = rated.reduce((a, b) => (b.vote_average > a.vote_average ? b : a));
                  return (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-[11px]">
                      <span className="text-zinc-400">
                        Season Quality Curve · Peak:{" "}
                        <span className="font-semibold text-amber-300">
                          E{peak.episode_number} (★{peak.vote_average.toFixed(1)})
                        </span>
                      </span>
                      <div className="flex items-end gap-1 h-6">
                        {seasonData.episodes.map((ep) => {
                          const h = ep.vote_average > 0 ? Math.max(20, Math.round(((ep.vote_average - minV) / span) * 100)) : 15;
                          return (
                            <div
                              key={`spark-${ep.id}`}
                              title={`E${ep.episode_number}: ${ep.vote_average > 0 ? ep.vote_average.toFixed(1) : "NR"}`}
                              style={{ height: `${h}%` }}
                              className={`w-1.5 rounded-t ${ep.id === peak.id ? "bg-amber-400" : "bg-sky-400/70"}`}
                            />
                          );
                        })}
                      </div>
                    </div>
                  );
                })()}
                {seasonData.episodes.map((ep) => {
                  const still = imageProxyUrl(ep.still_path, "w780");
                  const log = watchedMap.get(`${ep.season_number}-${ep.episode_number}`);
                  const isWatched = Boolean(log);
                  const epKey = `${ep.season_number}-${ep.episode_number}`;
                  const shielded = !isWatched && user.spoiler_shield && !peekedEpisodes[epKey];
                  const isTargetHighlighted = highlightedEp === epKey;

                  return (
                    <div
                      key={ep.id}
                      id={`ep-${ep.season_number}-${ep.episode_number}`}
                      className={`flex flex-col sm:flex-row gap-4 rounded-xl border p-3 transition ${
                        isTargetHighlighted
                          ? "border-amber-400 bg-amber-400/[0.08] ring-2 ring-amber-400/50 shadow-[0_0_24px_-8px_rgba(245,158,11,0.5)]"
                          : isWatched
                            ? "border-emerald-500/25 bg-emerald-500/[0.04]"
                            : "border-white/[0.06] bg-white/[0.02]"
                      }`}
                    >
                      <div className="relative aspect-video w-full sm:aspect-auto sm:h-24 sm:w-40 shrink-0 overflow-hidden rounded-lg bg-zinc-900">
                        {still ? (
                          <img
                            src={still}
                            alt=""
                            loading="lazy"
                            decoding="async"
                            className={`h-full w-full object-cover transition ${
                              shielded ? "blur-md scale-110 opacity-55" : ""
                            }`}
                          />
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
                            <span className={shielded ? "blur-[4px] select-none" : ""}>{ep.name}</span>
                          </h3>
                          <div className="flex items-center gap-2 font-mono-tech text-[11px] text-zinc-400">
                            {ep.air_date && <span>{ep.air_date}</span>}
                            {ep.runtime && <span>· {ep.runtime}m</span>}
                          </div>
                        </div>

                        {ep.overview && (
                          <p
                            className={`mt-1.5 line-clamp-2 text-xs leading-relaxed text-zinc-400 ${
                              shielded ? "blur-[4px] select-none" : ""
                            }`}
                          >
                            {ep.overview}
                          </p>
                        )}

                        {log && (log.rating || log.reaction_tag || log.favorite_character) && (
                          <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] font-semibold">
                            {log.rating && (
                              <span className="rounded bg-amber-400/20 px-2 py-0.5 text-amber-300">
                                {log.rating.toFixed(1)}★
                              </span>
                            )}
                            {log.reaction_tag && (
                              <span className="rounded bg-sky-400/20 px-2 py-0.5 text-sky-300">
                                {log.reaction_tag}
                              </span>
                            )}
                            {log.favorite_character && (
                              <span className="rounded bg-purple-400/20 px-2 py-0.5 text-purple-200">
                                MVP: {log.favorite_character}
                              </span>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Episode Action Buttons */}
                      <div className="flex sm:flex-col items-center sm:items-end justify-between gap-1.5 shrink-0">
                        <button
                          onClick={() => void toggleEpisode(ep, isWatched)}
                          className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                            isWatched
                              ? "bg-emerald-400 text-zinc-950 hover:bg-emerald-300"
                              : "border border-white/15 bg-white/5 text-zinc-200 hover:border-amber-400/50"
                          }`}
                        >
                          <Check className="h-3.5 w-3.5" />
                          {isWatched ? "Watched" : "Mark"}
                        </button>

                        <div className="flex items-center gap-1">
                          {!isWatched && user.spoiler_shield && (
                            <button
                              onClick={() =>
                                setPeekedEpisodes((p) => ({ ...p, [epKey]: !p[epKey] }))
                              }
                              className="rounded-md px-2 py-1 text-[10px] text-zinc-400 hover:bg-white/10"
                            >
                              {shielded ? "Peek" : "Hide"}
                            </button>
                          )}
                          {ep.season_number >= 1 && (
                            <button
                              onClick={() => void handleMarkUpToHere(ep)}
                              className="rounded-md border border-white/10 px-2 py-1 text-[10px] text-zinc-300 hover:border-amber-400/40 hover:text-amber-300"
                              title="Mark all episodes from S01E01 up to this episode watched"
                            >
                              Up To Here
                            </button>
                          )}
                          <button
                            onClick={() => setJournalEp(ep)}
                            className="inline-flex items-center gap-1 rounded-md border border-white/10 px-2 py-1 text-[10px] text-zinc-300 hover:border-amber-400/40 hover:text-amber-300"
                            title="Rate, tag mood, favorite character & notes"
                          >
                            <BookOpen className="h-3 w-3" /> Journal
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : null}
          </section>
        )}

        {/* Franchise Watch-Order Timeline (Movies in Collections) */}
        {collection && collection.parts.length > 1 && (
          <section className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">
                Franchise Watch Order · {collection.name}
              </h2>
              <span className="font-mono-tech text-xs text-zinc-400">{collection.parts.length} films</span>
            </div>
            <div className="flex gap-3 overflow-x-auto pb-2">
              {collection.parts.map((part, idx) => {
                const pImg = imageProxyUrl(part.poster_path, "w342");
                const isCurrent = part.tmdb_id === detail.tmdb_id;
                return (
                  <Link
                    key={part.tmdb_id}
                    to={`/movie/${part.tmdb_id}`}
                    className={`w-32 shrink-0 rounded-xl border p-2 transition ${
                      isCurrent
                        ? "border-amber-400 bg-amber-400/10"
                        : "border-white/10 bg-white/[0.02] hover:border-white/25"
                    }`}
                  >
                    <div className="relative aspect-[2/3] overflow-hidden rounded-lg bg-zinc-900">
                      {pImg && <img src={pImg} alt={part.title} className="h-full w-full object-cover" loading="lazy" />}
                      <span className="absolute left-1.5 top-1.5 rounded bg-black/75 px-1.5 py-0.5 font-mono-tech text-[10px] text-white">
                        #{idx + 1}
                      </span>
                      {part.in_library && (
                        <span className="absolute bottom-1.5 left-1.5 rounded bg-emerald-400 px-1.5 py-0.5 text-[9px] font-bold text-zinc-950">
                          {part.library_status}
                        </span>
                      )}
                    </div>
                    <div className="mt-1.5 truncate text-xs font-semibold text-white">{part.title}</div>
                    {part.release_date && (
                      <div className="font-mono-tech text-[10px] text-zinc-400">{part.release_date.slice(0, 4)}</div>
                    )}
                  </Link>
                );
              })}
            </div>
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
      {priorWatchPrompt && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/75 p-0 sm:p-4 backdrop-blur-sm"
          onClick={() => !applyingPriorWatch && setPriorWatchPrompt(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-t-3xl sm:rounded-2xl border border-white/12 bg-[#11141D] p-5 sm:p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:pb-6 shadow-2xl space-y-4"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5 text-amber-400">
                <CheckCheck className="h-5 w-5 shrink-0" />
                <h3 className="text-base font-bold text-white">
                  {priorWatchPrompt.kind === "episode"
                    ? "Mark earlier episodes & seasons as watched?"
                    : "Mark earlier seasons as watched?"}
                </h3>
              </div>
              <button
                type="button"
                disabled={applyingPriorWatch}
                onClick={() => setPriorWatchPrompt(null)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                aria-label="Close confirmation"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {priorWatchPrompt.kind === "episode" ? (
              <p className="text-sm leading-relaxed text-zinc-300">
                You are marking{" "}
                <span className="font-mono-tech font-semibold text-amber-300">
                  S{String(priorWatchPrompt.ep.season_number).padStart(2, "0")}E
                  {String(priorWatchPrompt.ep.episode_number).padStart(2, "0")}
                </span>{" "}
                as watched, and earlier{" "}
                {priorWatchPrompt.priorSeasons.length > 0 && priorWatchPrompt.priorEpisodesCount > 0
                  ? `seasons (${priorWatchPrompt.priorSeasons.map((s) => `S${s}`).join(", ")}) and ${priorWatchPrompt.priorEpisodesCount} earlier episode(s) in Season ${priorWatchPrompt.ep.season_number}`
                  : priorWatchPrompt.priorSeasons.length > 0
                    ? `seasons (${priorWatchPrompt.priorSeasons.map((s) => `S${s}`).join(", ")})`
                    : `${priorWatchPrompt.priorEpisodesCount} earlier episode(s) in Season ${priorWatchPrompt.ep.season_number}`}{" "}
                are not watched yet.{" "}
                <span className="text-xs text-zinc-400">(Specials & bonus episodes are excluded.)</span>
              </p>
            ) : (
              <p className="text-sm leading-relaxed text-zinc-300">
                You are marking{" "}
                <span className="font-semibold text-amber-300">Season {priorWatchPrompt.seasonNumber}</span> as
                watched, and earlier seasons (
                {priorWatchPrompt.priorSeasons.map((s) => `S${s}`).join(", ")}) still have unwatched episodes.{" "}
                <span className="text-xs text-zinc-400">(Specials & bonus episodes are excluded.)</span>
              </p>
            )}

            <div className="flex flex-col gap-2 pt-1">
              <button
                type="button"
                disabled={applyingPriorWatch}
                onClick={() => void handleConfirmPriorWatch(true)}
                className="w-full rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-bold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-50"
              >
                {applyingPriorWatch
                  ? "Updating..."
                  : priorWatchPrompt.kind === "episode"
                    ? `Yes, mark earlier episodes & seasons up to S${String(
                        priorWatchPrompt.ep.season_number
                      ).padStart(2, "0")}E${String(priorWatchPrompt.ep.episode_number).padStart(2, "0")}`
                    : `Yes, mark Seasons 1–${priorWatchPrompt.seasonNumber} as watched`}
              </button>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={applyingPriorWatch}
                  onClick={() => void handleConfirmPriorWatch(false)}
                  className="rounded-xl border border-white/12 bg-white/[0.04] px-3 py-2 text-xs font-semibold text-zinc-200 transition hover:border-amber-400/40 hover:text-white disabled:opacity-50"
                >
                  {priorWatchPrompt.kind === "episode"
                    ? `Only S${String(priorWatchPrompt.ep.season_number).padStart(2, "0")}E${String(
                        priorWatchPrompt.ep.episode_number
                      ).padStart(2, "0")}`
                    : `Only Season ${priorWatchPrompt.seasonNumber}`}
                </button>
                <button
                  type="button"
                  disabled={applyingPriorWatch}
                  onClick={() => setPriorWatchPrompt(null)}
                  className="rounded-xl border border-white/10 px-3 py-2 text-xs font-medium text-zinc-400 transition hover:bg-white/[0.05] hover:text-white disabled:opacity-50"
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
      {detail.household_members && detail.household_members.length > 0 && (
        <section className="mx-auto mt-8 max-w-7xl px-4 sm:px-6">
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Also in Household
            </h3>
            <div className="mt-3 flex flex-wrap gap-3">
              {detail.household_members.map((m) => (
                <div
                  key={m.user_id}
                  className="flex items-center gap-2.5 rounded-xl border border-white/[0.07] bg-[#090A0F] px-3 py-2 text-xs"
                >
                  <div
                    className="flex h-7 w-7 items-center justify-center rounded-full text-[11px] font-bold text-zinc-950"
                    style={{ backgroundColor: m.avatar_color }}
                  >
                    {m.display_name.slice(0, 2).toUpperCase()}
                  </div>
                  <div>
                    <div className="font-semibold text-zinc-200">{m.display_name}</div>
                    <div className="text-[11px] text-zinc-400">
                      {m.status}
                      {m.rating ? ` · ★ ${m.rating.toFixed(1)}` : ""}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
      {trailerKey && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4"
          onClick={() => setTrailerKey(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-4xl overflow-hidden rounded-2xl border border-white/15 bg-black shadow-2xl"
          >
            <button
              type="button"
              onClick={() => setTrailerKey(null)}
              className="absolute right-3 top-3 z-10 rounded-full bg-black/70 p-2 text-zinc-200 hover:bg-black hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
            <div className="aspect-video w-full">
              <iframe
                src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(trailerKey)}?autoplay=1`}
                title="Trailer"
                allow="autoplay; encrypted-media; picture-in-picture"
                allowFullScreen
                className="h-full w-full"
              />
            </div>
          </div>
        </div>
      )}
      {journalEp && (
        <EpisodeJournalModal
          tmdbId={detail.tmdb_id}
          episode={journalEp}
          existingLog={watchedMap.get(`${journalEp.season_number}-${journalEp.episode_number}`)}
          cast={activeCast}
          onClose={() => setJournalEp(null)}
          onSaved={() => void refreshTracking()}
        />
      )}
    </div>
  );
}
