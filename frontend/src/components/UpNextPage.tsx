import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Clock, Dices, Eye, EyeOff, Play, RotateCcw, Sparkles, Tv } from "lucide-react";
import { api, imageProxyUrl, UpNextItem, UserProfile } from "../api/client";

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
  const [items, setItems] = useState<UpNextItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [peeked, setPeeked] = useState<Record<number, boolean>>({});
  const [pickedId, setPickedId] = useState<number | null>(null);

  const loadQueue = () => {
    setLoading(true);
    api
      .upNext()
      .then((res) => setItems(res.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const toggleSpoilerShield = async () => {
    const updated = await api.updateMe({ spoiler_shield: !user.spoiler_shield });
    onUserUpdated(updated);
  };

  const handleMarkWatched = async (item: UpNextItem) => {
    const key = `${item.tmdb_id}-${item.next_season}-${item.next_episode}`;
    setBusyKey(key);
    try {
      await api.watchEpisode({
        tmdb_id: item.tmdb_id,
        season_number: item.next_season,
        episode_number: item.next_episode,
      });
      const refreshed = await api.upNext();
      setItems(refreshed.items);
    } finally {
      setBusyKey(null);
    }
  };

  const spinPick = () => {
    if (items.length === 0) return;
    const choice = items[Math.floor(Math.random() * items.length)];
    setPickedId(choice.tmdb_id);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Play className="h-6 w-6 text-amber-400" />
            Smart Up Next Queue
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Your next unwatched episode per active series — one tap marks it watched and advances automatically.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {items.length > 1 && (
            <button
              onClick={spinPick}
              className="inline-flex items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-400/10 px-3.5 py-2 text-xs font-semibold text-amber-300 transition hover:bg-amber-400/20"
            >
              <Dices className="h-4 w-4" />
              Surprise Me Tonight
            </button>
          )}
          <button
            onClick={() => void toggleSpoilerShield()}
            className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
              user.spoiler_shield
                ? "border-sky-400/40 bg-sky-400/15 text-sky-200"
                : "border-white/10 bg-[#11141D] text-zinc-300 hover:text-white"
            }`}
          >
            {user.spoiler_shield ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            Spoiler Shield: {user.spoiler_shield ? "ON" : "OFF"}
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
            Add a TV show to <span className="text-amber-300">Watching</span> or{" "}
            <span className="text-amber-300">Up Next</span> to track episodes here.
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
          {items.map((item) => {
            const poster = imageProxyUrl(item.poster_path, "w185");
            const still = imageProxyUrl(item.next_episode_still, "w500");
            const shieldActive = user.spoiler_shield && !peeked[item.tmdb_id];
            const key = `${item.tmdb_id}-${item.next_season}-${item.next_episode}`;
            const isPicked = pickedId === item.tmdb_id;

            return (
              <div
                key={item.tmdb_id}
                className={`flex flex-col md:flex-row gap-4 overflow-hidden rounded-2xl border p-4 transition ${
                  isPicked
                    ? "border-amber-400 bg-amber-400/[0.08] shadow-[0_0_30px_-10px_rgba(245,158,11,0.45)]"
                    : "border-white/10 bg-[#11141D]"
                }`}
              >
                {/* Show Poster + Still preview */}
                <Link to={`/tv/${item.tmdb_id}`} className="flex gap-3 shrink-0">
                  <div className="h-28 w-20 overflow-hidden rounded-xl bg-zinc-900">
                    {poster ? (
                      <img src={poster} alt={item.title} className="h-full w-full object-cover" />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-zinc-600">
                        <Tv className="h-6 w-6" />
                      </div>
                    )}
                  </div>
                  {still && (
                    <div className="relative hidden sm:block h-28 w-48 overflow-hidden rounded-xl bg-zinc-900">
                      <img
                        src={still}
                        alt=""
                        className={`h-full w-full object-cover transition duration-300 ${
                          shieldActive ? "blur-md scale-110 opacity-60" : ""
                        }`}
                      />
                      {shieldActive && (
                        <span className="absolute inset-0 flex items-center justify-center text-[11px] font-semibold text-zinc-200 bg-black/35">
                          Spoiler Shielded
                        </span>
                      )}
                    </div>
                  )}
                </Link>

                {/* Episode Info & Progress */}
                <div className="flex flex-1 flex-col justify-between min-w-0">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/tv/${item.tmdb_id}`}
                        className="text-lg font-bold text-white hover:text-amber-300 transition"
                      >
                        {item.title}
                      </Link>
                      <span className="rounded-md bg-amber-400/20 px-2 py-0.5 font-mono-tech text-xs font-bold text-amber-300">
                        S{String(item.next_season).padStart(2, "0")}E
                        {String(item.next_episode).padStart(2, "0")}
                      </span>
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

                    <div
                      className={`mt-1 text-sm font-medium text-zinc-200 transition ${
                        shieldActive ? "blur-[5px] select-none" : ""
                      }`}
                    >
                      {item.next_episode_name}
                    </div>
                    {item.next_episode_overview && (
                      <p
                        className={`mt-1 line-clamp-2 text-xs text-zinc-400 transition ${
                          shieldActive ? "blur-[5px] select-none" : ""
                        }`}
                      >
                        {item.next_episode_overview}
                      </p>
                    )}
                  </div>

                  {/* Progress bar */}
                  <div className="mt-3 space-y-1.5">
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

                {/* Actions */}
                <div className="flex md:flex-col items-center md:items-end justify-between gap-2 shrink-0">
                  {user.spoiler_shield && (
                    <button
                      type="button"
                      onClick={() => setPeeked((p) => ({ ...p, [item.tmdb_id]: !p[item.tmdb_id] }))}
                      className="rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-zinc-400 hover:text-white"
                    >
                      {shieldActive ? "Reveal Info" : "Hide Info"}
                    </button>
                  )}
                  <button
                    disabled={busyKey === key}
                    onClick={() => void handleMarkWatched(item)}
                    className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-bold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-60"
                  >
                    <Check className="h-4 w-4" />
                    {busyKey === key ? "Marking..." : "Mark Watched"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
