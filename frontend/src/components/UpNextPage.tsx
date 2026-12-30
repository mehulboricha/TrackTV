import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, ChevronDown, Clock, Dices, Eye, EyeOff, Play, RotateCcw, Sparkles, Tv, X } from "lucide-react";
import { api, imageProxyUrl, UpNextItem, UserProfile, WaitingForSeasonItem } from "../api/client";
import { getMemCached, subscribeCacheUpdated, triggerHaptic, updateAppBadge } from "../api/cache";
import { useScrollLock, useSwipeToDismiss } from "../hooks/useScrollLock";

interface UpNextPageProps {
  user: UserProfile;
  onUserUpdated: (u: UserProfile) => void;
}

function formatRemaining(mins: number): string {
  if (mins <= 0) return "0m left";
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h > 0 ? `${h}h ${m}m left` : `${m}m left`;
}

export function UpNextPage({ user, onUserUpdated }: UpNextPageProps) {
  const navigate = useNavigate();
  const [items, setItems] = useState<UpNextItem[]>(() => getMemCached<{ items: UpNextItem[]; waiting_for_season?: WaitingForSeasonItem[] }>("/api/tracking/up-next")?.items ?? []);
  const [waitingForSeason, setWaitingForSeason] = useState<WaitingForSeasonItem[]>(() => getMemCached<{ items: UpNextItem[]; waiting_for_season?: WaitingForSeasonItem[] }>("/api/tracking/up-next")?.waiting_for_season ?? []);
  const [waitingOpen, setWaitingOpen] = useState(false);
  const [loading, setLoading] = useState(() => getMemCached("/api/tracking/up-next") === null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [peeked, setPeeked] = useState<Record<number, boolean>>({});
  const [pickedId, setPickedId] = useState<number | null>(null);
  const [focusedIndex, setFocusedIndex] = useState<number>(-1);
  const [spotlightOpen, setSpotlightOpen] = useState(false);
  const [undoState, setUndoState] = useState<{ item: UpNextItem; label: string } | null>(null);

  useScrollLock(spotlightOpen);
  const spotlightSwipeDismiss = useSwipeToDismiss(() => setSpotlightOpen(false));

  const pickedItem = items.find((item) => item.tmdb_id === pickedId) ?? null;

  const loadQueue = () => {
    if (items.length === 0) setLoading(true);
    api
      .upNext()
      .then((res) => {
        setItems(res.items);
        setWaitingForSeason(res.waiting_for_season || []);
        updateAppBadge(res.items.filter((i) => !i.is_upcoming).length);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadQueue();
    return subscribeCacheUpdated("/api/tracking/up-next", (_url, data) => {
      const res = data as { items: UpNextItem[]; waiting_for_season?: WaitingForSeasonItem[] };
      if (res?.items) {
        setItems(res.items);
        setWaitingForSeason(res.waiting_for_season || []);
        updateAppBadge(res.items.filter((i) => !i.is_upcoming).length);
        setLoading(false);
      }
    });
  }, []);

  // Keyboard navigation (j/k to move focus, Enter to open, m to mark watched)
  useEffect(() => {
    if (spotlightOpen || items.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "j") {
        e.preventDefault();
        setFocusedIndex((idx) => {
          const next = Math.min(items.length - 1, idx + 1);
          document.getElementById(`upnext-card-${items[next]?.tmdb_id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
          return next;
        });
      } else if (e.key === "k") {
        e.preventDefault();
        setFocusedIndex((idx) => {
          const next = Math.max(0, idx <= 0 ? 0 : idx - 1);
          document.getElementById(`upnext-card-${items[next]?.tmdb_id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
          return next;
        });
      } else if (e.key === "Enter" && focusedIndex >= 0 && items[focusedIndex]) {
        const cur = items[focusedIndex];
        navigate(`/tv/${cur.tmdb_id}?season=${cur.next_season}&episode=${cur.next_episode}`);
      } else if (e.key === "m" && focusedIndex >= 0 && items[focusedIndex]) {
        const cur = items[focusedIndex];
        if (!cur.is_upcoming) void handleMarkWatched(cur);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [items, focusedIndex, spotlightOpen, navigate]);

  const toggleSpoilerShield = async () => {
    const updated = await api.updateMe({ spoiler_shield: !user.spoiler_shield });
    onUserUpdated(updated);
  };

  const handleMarkWatched = async (item: UpNextItem) => {
    const key = `${item.tmdb_id}-${item.next_season}-${item.next_episode}`;
    const snapshot = items;
    setBusyKey(key);
    triggerHaptic(10);
    // Optimistic UI update (<16ms visual feedback)
    setItems((current) =>
      current.map((x) =>
        x.tmdb_id === item.tmdb_id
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
      await api.watchEpisode({
        tmdb_id: item.tmdb_id,
        season_number: item.next_season,
        episode_number: item.next_episode,
      });
      const refreshed = await api.upNext();
      setWaitingForSeason(refreshed.waiting_for_season || []);
      updateAppBadge(refreshed.items.filter((i) => !i.is_upcoming).length);
      // Keep the card where it is: swap in the show's next episode (or the announced
      // episode once all aired ones are done) at the same index instead of reordering.
      setItems((current) => {
        const index = current.findIndex((x) => x.tmdb_id === item.tmdb_id);
        const nextForShow = refreshed.items.find((x) => x.tmdb_id === item.tmdb_id);
        if (index === -1) return refreshed.items;
        const updated = [...current];
        if (nextForShow) {
          updated[index] = nextForShow;
        } else {
          updated.splice(index, 1);
        }
        return updated;
      });
      const epTag = `S${String(item.next_season).padStart(2, "0")}E${String(item.next_episode).padStart(2, "0")}`;
      setUndoState({ item, label: `${item.title} ${epTag}` });
    } catch {
      setItems(snapshot);
    } finally {
      setBusyKey(null);
    }
  };

  useEffect(() => {
    if (!undoState) return;
    const t = window.setTimeout(() => setUndoState(null), 5500);
    return () => window.clearTimeout(t);
  }, [undoState]);

  const handleUndoWatched = async () => {
    if (!undoState) return;
    const target = undoState.item;
    setUndoState(null);
    triggerHaptic(8);
    try {
      await api.unwatchEpisode(target.tmdb_id, target.next_season, target.next_episode);
      const refreshed = await api.upNext();
      setItems(refreshed.items);
      setWaitingForSeason(refreshed.waiting_for_season || []);
      updateAppBadge(refreshed.items.filter((i) => !i.is_upcoming).length);
    } catch {
      // ignore undo error
    }
  };

  const spinPick = () => {
    if (items.length === 0) return;
    const pool = items.length > 1 && pickedId !== null ? items.filter((i) => i.tmdb_id !== pickedId) : items;
    const choice = pool[Math.floor(Math.random() * pool.length)];
    setPickedId(choice.tmdb_id);
    setSpotlightOpen(true);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-4 sm:space-y-6 px-3.5 py-4 sm:px-6 sm:py-8 pb-20 sm:pb-16">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 sm:gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-xl sm:text-2xl font-bold text-white">
            <Play className="h-5 w-5 sm:h-6 sm:w-6 text-amber-400" />
            Up Next
          </h1>
          <p className="mt-0.5 sm:mt-1 text-xs sm:text-sm text-zinc-400">
            Pick up right where you left off across your active series.
          </p>
        </div>

        <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2">
          {items.length > 1 && (
            <button
              onClick={spinPick}
              className="inline-flex items-center justify-center gap-1.5 sm:gap-2 rounded-xl border border-amber-400/35 bg-amber-400/10 px-3 py-2 text-xs font-semibold text-amber-300 transition hover:bg-amber-400/20 active:scale-[0.98]"
            >
              <Dices className="h-4 w-4 shrink-0" />
              <span className="truncate">Surprise Me</span>
            </button>
          )}
          <button
            onClick={() => void toggleSpoilerShield()}
            className={`inline-flex items-center justify-center gap-1.5 sm:gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition active:scale-[0.98] ${
              items.length <= 1 ? "col-span-2 sm:col-span-1" : ""
            } ${
              user.spoiler_shield
                ? "border-sky-400/40 bg-sky-400/15 text-sky-200"
                : "border-white/10 bg-[#11141D] text-zinc-300 hover:text-white"
            }`}
          >
            {user.spoiler_shield ? <EyeOff className="h-4 w-4 shrink-0" /> : <Eye className="h-4 w-4 shrink-0" />}
            <span className="truncate">Shield: {user.spoiler_shield ? "ON" : "OFF"}</span>
          </button>
        </div>
      </div>

      {loading ? (
        <div className="space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-36 rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-white/15 bg-[#11141D]/60 p-12 text-center">
          <Sparkles className="mx-auto h-8 w-8 text-amber-400/70" />
          <p className="mt-3 text-base font-semibold text-white">You’re all caught up!</p>
          <p className="mt-1 text-sm text-zinc-400">
            Add a TV show to <span className="text-amber-300">Watching</span> (or mark any episode watched) to track
            episodes here.
          </p>
          <Link
            to="/"
            className="mt-4 inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
          >
            Discover Series
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {items.map((item, idx) => {
            const poster = imageProxyUrl(item.poster_path, "w342");
            // Announced episodes often have no still yet; use the show backdrop so the
            // preview keeps the same size/layout as aired cards.
            const still = imageProxyUrl(item.next_episode_still, "w780") || imageProxyUrl(item.backdrop_path, "w780");
            const shieldActive = user.spoiler_shield && !peeked[item.tmdb_id];
            const key = `${item.tmdb_id}-${item.next_season}-${item.next_episode}`;
            const isPicked = pickedId === item.tmdb_id;
            const isFocused = focusedIndex === idx;
            const epUrl = `/tv/${item.tmdb_id}?season=${item.next_season}&episode=${item.next_episode}`;

            return (
              <div
                key={item.tmdb_id}
                id={`upnext-card-${item.tmdb_id}`}
                onClick={() => setFocusedIndex(idx)}
                className={`rounded-2xl border p-3.5 sm:p-4 transition ${
                  isPicked
                    ? "border-amber-400 bg-amber-400/[0.08] shadow-[0_0_30px_-10px_rgba(245,158,11,0.45)]"
                    : isFocused
                      ? "border-amber-400/70 bg-[#141824] ring-1 ring-amber-400/40"
                      : "border-white/10 bg-[#11141D]"
                }`}
              >
                <div className="flex items-start gap-3.5 sm:gap-4">
                  {/* Show Poster + Still preview */}
                  <Link to={epUrl} className="flex gap-3 shrink-0">
                    <div className="h-[114px] w-[76px] sm:h-28 sm:w-20 overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/10">
                      {poster ? (
                        <img src={poster} alt={item.title} className="h-full w-full object-cover" />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-zinc-600">
                          <Tv className="h-6 w-6" />
                        </div>
                      )}
                    </div>
                    <div className="relative hidden md:block h-28 w-48 overflow-hidden rounded-xl bg-zinc-900 ring-1 ring-white/10">
                      {still ? (
                        <img
                          src={still}
                          alt=""
                          className={`h-full w-full object-cover transition duration-300 ${
                            shieldActive ? "blur-md scale-110 opacity-60" : ""
                          }`}
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-zinc-700">
                          <Tv className="h-7 w-7" />
                        </div>
                      )}
                      {shieldActive && (
                        <span className="absolute inset-0 flex items-center justify-center text-[11px] font-semibold text-zinc-200 bg-black/35">
                          Spoiler Shielded
                        </span>
                      )}
                    </div>
                  </Link>

                  {/* Episode Info & Desktop Progress */}
                  <div className="flex flex-1 flex-col justify-between min-w-0">
                    <div>
                      <div className="mb-1 flex flex-wrap items-center gap-1.5">
                        <span className="rounded-md bg-amber-400/20 px-2 py-0.5 font-mono-tech text-[11px] font-bold text-amber-300">
                          S{String(item.next_season).padStart(2, "0")}E
                          {String(item.next_episode).padStart(2, "0")}
                        </span>
                        {item.next_episode_runtime && (
                          <span className="font-mono-tech text-[11px] text-zinc-400">
                            · {item.next_episode_runtime}m
                          </span>
                        )}
                        {item.is_upcoming && (
                          <span className="inline-flex items-center gap-1 rounded-md bg-sky-400/15 px-2 py-0.5 text-[11px] font-semibold text-sky-300">
                            <Clock className="h-3 w-3" /> Upcoming
                          </span>
                        )}
                        {item.rewatch_number > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-md bg-sky-400/15 px-2 py-0.5 text-[11px] font-semibold text-sky-300">
                            <RotateCcw className="h-3 w-3" /> Rewatch #{item.rewatch_number}
                          </span>
                        )}
                        {isPicked && (
                          <span className="rounded-md bg-amber-400 px-2 py-0.5 text-[10px] font-bold uppercase text-zinc-950">
                            Tonight’s Pick
                          </span>
                        )}
                      </div>

                      <Link
                        to={epUrl}
                        className="block text-base sm:text-lg font-bold leading-snug text-white hover:text-amber-300 transition line-clamp-1 sm:line-clamp-none"
                      >
                        {item.title}
                      </Link>

                      <div
                        className={`mt-0.5 text-xs sm:text-sm font-medium text-zinc-200 line-clamp-1 transition ${
                          shieldActive ? "blur-[5px] select-none" : ""
                        }`}
                      >
                        {item.next_episode_name}
                      </div>
                      {item.next_episode_overview && (
                        <p
                          className={`mt-1 line-clamp-2 text-xs leading-relaxed text-zinc-400 transition ${
                            shieldActive ? "blur-[5px] select-none" : ""
                          }`}
                        >
                          {item.next_episode_overview}
                        </p>
                      )}
                      {item.is_upcoming && item.next_episode_air_date && (
                        <p className="mt-1.5 inline-flex items-center gap-1.5 rounded-lg bg-sky-400/10 px-2.5 py-1 text-[11px] font-semibold text-sky-200">
                          <Clock className="h-3 w-3" />
                          Airs {new Date(`${item.next_episode_air_date}T00:00:00`).toLocaleDateString(undefined, {
                            day: "numeric", month: "short", year: "numeric",
                          })}
                          {item.days_until_air !== null && ` · ${item.days_until_air} day${item.days_until_air === 1 ? "" : "s"} left`}
                        </p>
                      )}
                    </div>

                    {/* Desktop Progress bar */}
                    <div className="hidden md:block mt-3 space-y-1.5">
                      <div className="flex items-center justify-between font-mono-tech text-[11px] text-zinc-400">
                        <span>
                          {item.watched_count}/{item.total_episodes} episodes ({item.progress_percent}%)
                        </span>
                        <span className="flex items-center gap-1">
                          <Clock className="h-3 w-3" /> {formatRemaining(item.remaining_minutes)}
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full rounded-full bg-amber-400 transition-all"
                          style={{ width: `${Math.max(3, item.progress_percent)}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  {/* Desktop Actions */}
                  <div className="hidden md:flex flex-col items-end justify-between gap-2 self-stretch shrink-0">
                    {user.spoiler_shield ? (
                      <button
                        type="button"
                        onClick={() => setPeeked((p) => ({ ...p, [item.tmdb_id]: !p[item.tmdb_id] }))}
                        className="rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-zinc-400 hover:text-white"
                      >
                        {shieldActive ? "Reveal Info" : "Hide Info"}
                      </button>
                    ) : (
                      <span />
                    )}
                    {item.is_upcoming ? (
                      <span className="rounded-xl border border-sky-400/25 bg-sky-400/10 px-4 py-2.5 text-center text-[11px] font-semibold text-sky-200">
                        Not Aired Yet
                      </span>
                    ) : (
                      <button
                        disabled={busyKey === key}
                        onClick={() => void handleMarkWatched(item)}
                        className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-bold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-60"
                      >
                        <Check className="h-4 w-4" />
                        {busyKey === key ? "Marking..." : "Mark Watched"}
                      </button>
                    )}
                  </div>
                </div>

                {/* Mobile Progress + Full-width Touch Actions */}
                <div className="md:hidden mt-3 space-y-2.5 border-t border-white/[0.06] pt-2.5">
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between font-mono-tech text-[11px] text-zinc-400">
                      <span>
                        {item.watched_count}/{item.total_episodes} episodes ({item.progress_percent}%)
                      </span>
                      <span className="flex items-center gap-1">
                        <Clock className="h-3 w-3" /> {formatRemaining(item.remaining_minutes)}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                      <div
                        className="h-full rounded-full bg-amber-400 transition-all"
                        style={{ width: `${Math.max(3, item.progress_percent)}%` }}
                      />
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {user.spoiler_shield && (
                      <button
                        type="button"
                        onClick={() => setPeeked((p) => ({ ...p, [item.tmdb_id]: !p[item.tmdb_id] }))}
                        className="rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2.5 text-xs font-medium text-zinc-300 hover:text-white active:scale-[0.98]"
                      >
                        {shieldActive ? "Reveal" : "Hide"}
                      </button>
                    )}
                    {item.is_upcoming ? (
                      <span className="flex-1 rounded-xl border border-sky-400/25 bg-sky-400/10 px-4 py-2.5 text-center text-xs font-semibold text-sky-200">
                        Not Aired Yet
                      </span>
                    ) : (
                      <button
                        disabled={busyKey === key}
                        onClick={() => void handleMarkWatched(item)}
                        className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-bold text-zinc-950 transition hover:bg-amber-300 active:scale-[0.98] disabled:opacity-60"
                      >
                        <Check className="h-4 w-4" />
                        {busyKey === key ? "Marking..." : "Mark Watched"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Caught Up · Waiting for New Season Drawer */}
      {waitingForSeason.length > 0 && (
        <div className="rounded-2xl border border-white/10 bg-[#11141D]">
          <button
            type="button"
            onClick={() => setWaitingOpen((v) => !v)}
            className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-semibold text-zinc-300 hover:text-white"
          >
            <span className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-sky-400" />
              Caught Up · Waiting for New Season ({waitingForSeason.length})
            </span>
            <ChevronDown className={`h-4 w-4 transition-transform ${waitingOpen ? "rotate-180" : ""}`} />
          </button>
          {waitingOpen && (
            <div className="grid grid-cols-3 gap-2.5 border-t border-white/10 p-3 sm:grid-cols-4 md:grid-cols-6 sm:gap-3 sm:p-4">
              {waitingForSeason.map((w) => {
                const p = imageProxyUrl(w.poster_path, "w342");
                return (
                  <Link
                    key={w.tmdb_id}
                    to={`/tv/${w.tmdb_id}`}
                    className="group overflow-hidden rounded-xl border border-white/10 bg-[#090A0F] p-2 hover:border-amber-400/40"
                  >
                    <div className="aspect-[2/3] overflow-hidden rounded-lg bg-zinc-900">
                      {p ? (
                        <img src={p} alt={w.title} loading="lazy" decoding="async" className="h-full w-full object-cover" />
                      ) : (
                        <div className="flex h-full items-center justify-center text-zinc-600">
                          <Tv className="h-6 w-6" />
                        </div>
                      )}
                    </div>
                    <div className="mt-1.5 line-clamp-1 text-xs font-semibold text-zinc-200 group-hover:text-amber-300">
                      {w.title}
                    </div>
                    {w.next_air_date && (
                      <div className="mt-0.5 font-mono-tech text-[10px] text-sky-300">
                        Next: {w.next_air_date}
                      </div>
                    )}
                    <div className="font-mono-tech text-[10px] text-sky-300">
                      {w.watched_count}/{w.total_episodes} · {w.status}
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Surprise Me Tonight Cinema Spotlight Modal */}
      {spotlightOpen && pickedItem && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
          onClick={() => setSpotlightOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="modal-scroll relative max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-t-3xl sm:rounded-3xl border border-amber-400/50 bg-[#11141D] pb-[env(safe-area-inset-bottom)] shadow-[0_25px_70px_-10px_rgba(245,158,11,0.45)]"
          >
            {/* Hero Episode Still / Show Backdrop */}
            <div
              {...spotlightSwipeDismiss}
              className="relative h-52 sm:h-60 w-full overflow-hidden bg-zinc-900"
            >
              {(imageProxyUrl(pickedItem.next_episode_still, "w1280") ||
                imageProxyUrl(pickedItem.backdrop_path, "w1280")) && (
                <img
                  src={
                    (imageProxyUrl(pickedItem.next_episode_still, "w1280") ||
                      imageProxyUrl(pickedItem.backdrop_path, "w1280"))!
                  }
                  alt=""
                  className={`h-full w-full object-cover transition duration-500 ${
                    user.spoiler_shield && !peeked[pickedItem.tmdb_id] ? "blur-lg scale-110 opacity-60" : ""
                  }`}
                />
              )}
              <div className="absolute inset-0 bg-gradient-to-t from-[#11141D] via-[#11141D]/55 to-black/30" />

              <div className="absolute left-5 right-5 top-4 flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-400 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-zinc-950 shadow">
                  <Dices className="h-3.5 w-3.5" /> Surprise Pick Tonight
                </span>
                <button
                  type="button"
                  onClick={() => setSpotlightOpen(false)}
                  className="rounded-xl bg-black/60 p-1.5 text-zinc-200 hover:bg-black/80"
                  aria-label="Close spotlight"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="absolute bottom-4 left-5 right-5 flex items-end justify-between gap-3">
                <div>
                  <span className="rounded-md bg-amber-400/20 px-2 py-0.5 font-mono-tech text-xs font-bold text-amber-300 ring-1 ring-amber-400/35">
                    S{String(pickedItem.next_season).padStart(2, "0")}E
                    {String(pickedItem.next_episode).padStart(2, "0")}
                  </span>
                  <h2 className="mt-1.5 font-display text-3xl text-white drop-shadow">{pickedItem.title}</h2>
                </div>
                {pickedItem.next_episode_runtime && (
                  <span className="shrink-0 inline-flex items-center gap-1 rounded-lg bg-black/65 px-2.5 py-1 font-mono-tech text-xs text-zinc-200">
                    <Clock className="h-3.5 w-3.5 text-amber-400" /> {pickedItem.next_episode_runtime}m
                  </span>
                )}
              </div>
            </div>

            {/* Body & Instant Actions */}
            <div className="space-y-4 p-6">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div
                    className={`text-base font-semibold text-white transition ${
                      user.spoiler_shield && !peeked[pickedItem.tmdb_id] ? "blur-[5px] select-none" : ""
                    }`}
                  >
                    {pickedItem.next_episode_name}
                  </div>
                  {user.spoiler_shield && (
                    <button
                      type="button"
                      onClick={() =>
                        setPeeked((p) => ({ ...p, [pickedItem.tmdb_id]: !p[pickedItem.tmdb_id] }))
                      }
                      className="shrink-0 rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-zinc-400 hover:text-white"
                    >
                      {peeked[pickedItem.tmdb_id] ? "Hide" : "Reveal"}
                    </button>
                  )}
                </div>
                {pickedItem.next_episode_overview && (
                  <p
                    className={`mt-1.5 line-clamp-3 text-xs leading-relaxed text-zinc-400 transition ${
                      user.spoiler_shield && !peeked[pickedItem.tmdb_id] ? "blur-[5px] select-none" : ""
                    }`}
                  >
                    {pickedItem.next_episode_overview}
                  </p>
                )}
              </div>

              <div className="space-y-1.5">
                <div className="flex justify-between font-mono-tech text-[11px] text-zinc-400">
                  <span>
                    {pickedItem.watched_count}/{pickedItem.total_episodes} episodes ({pickedItem.progress_percent}%)
                  </span>
                  <span>{formatRemaining(pickedItem.remaining_minutes)}</span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-amber-400 transition-all"
                    style={{ width: `${Math.max(3, pickedItem.progress_percent)}%` }}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-1">
                {!pickedItem.is_upcoming && (
                  <button
                    type="button"
                    disabled={
                      busyKey === `${pickedItem.tmdb_id}-${pickedItem.next_season}-${pickedItem.next_episode}`
                    }
                    onClick={async () => {
                      await handleMarkWatched(pickedItem);
                      setSpotlightOpen(false);
                    }}
                    className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-bold text-zinc-950 transition hover:bg-amber-300"
                  >
                    <Check className="h-4 w-4" /> Mark Watched
                  </button>
                )}
                {pickedItem.is_upcoming && pickedItem.next_episode_air_date && (
                  <span className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl border border-sky-400/30 bg-sky-400/10 px-4 py-2.5 text-xs font-semibold text-sky-200">
                    <Clock className="h-4 w-4" /> Airs{" "}
                    {new Date(`${pickedItem.next_episode_air_date}T00:00:00`).toLocaleDateString(undefined, {
                      day: "numeric", month: "short", year: "numeric",
                    })}
                    {pickedItem.days_until_air !== null && ` · ${pickedItem.days_until_air}d left`}
                  </span>
                )}
                <button
                  type="button"
                  onClick={spinPick}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/35 bg-amber-400/10 px-4 py-2.5 text-xs font-semibold text-amber-300 transition hover:bg-amber-400/20"
                >
                  <Dices className="h-4 w-4" /> Roll Again
                </button>
                <Link
                  to={`/tv/${pickedItem.tmdb_id}?season=${pickedItem.next_season}&episode=${pickedItem.next_episode}`}
                  onClick={() => setSpotlightOpen(false)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-4 py-2.5 text-xs font-semibold text-zinc-200 hover:border-white/30"
                >
                  Open Series
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}
      {undoState && (
        <div className="fixed bottom-20 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-2xl border border-amber-400/35 bg-[#11141D]/95 px-4 py-2.5 text-xs text-white shadow-2xl sm:bottom-6">
          <span className="max-w-[210px] truncate text-zinc-200">
            Marked <strong className="text-white">{undoState.label}</strong> watched
          </span>
          <button
            type="button"
            onClick={() => void handleUndoWatched()}
            className="inline-flex items-center gap-1 rounded-lg bg-amber-400 px-2.5 py-1 text-[11px] font-bold text-zinc-950 hover:bg-amber-300"
          >
            <RotateCcw className="h-3 w-3" />
            Undo
          </button>
          <button
            type="button"
            onClick={() => setUndoState(null)}
            aria-label="Dismiss undo"
            className="text-zinc-500 hover:text-zinc-200"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
