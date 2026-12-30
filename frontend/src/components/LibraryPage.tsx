import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Bookmark, Dices, Film, RotateCcw, Trash2, Tv } from "lucide-react";
import { api, HiddenTitle, imageProxyUrl, LibraryEntry } from "../api/client";
import { getMemCached, subscribeCacheUpdated } from "../api/cache";
import { WatchlistWheelModal } from "./WatchlistWheelModal";

const FILTERS = ["All", "Watching", "Plan to Watch", "On Hold", "Completed", "Dropped", "Less Like This"];

function parseLibraryFilter(raw: string | null): string {
  return raw && FILTERS.includes(raw) ? raw : "All";
}

export function LibraryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const filter = parseLibraryFilter(searchParams.get("status"));
  const [entries, setEntries] = useState<LibraryEntry[]>(() => getMemCached<LibraryEntry[]>("/api/library") ?? []);
  const [lessLikeThis, setLessLikeThis] = useState<HiddenTitle[]>([]);
  const [arrivalsMap, setArrivalsMap] = useState<Record<string, string[]>>({});
  const [loading, setLoading] = useState(() => getMemCached<LibraryEntry[]>("/api/library") === null);
  const [wheelOpen, setWheelOpen] = useState(false);

  const setFilter = (next: string) => {
    const nextParams = new URLSearchParams(searchParams);
    if (next === "All") {
      nextParams.delete("status");
    } else {
      nextParams.set("status", next);
    }
    setSearchParams(nextParams);
  };

  const load = () => {
    if (entries.length === 0) setLoading(true);
    Promise.all([
      api.library().catch(() => [] as LibraryEntry[]),
      api.hiddenTitles().catch(() => [] as HiddenTitle[]),
    ])
      .then(([lib, hidden]) => {
        setEntries(lib);
        setLessLikeThis(hidden);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    api
      .streamingArrivals()
      .then((rows) => {
        const m: Record<string, string[]> = {};
        for (const r of rows) m[`${r.media_type}:${r.tmdb_id}`] = r.providers;
        setArrivalsMap(m);
      })
      .catch(() => {});
    return subscribeCacheUpdated("/api/library", (url, data) => {
      if (url === "/api/library" && Array.isArray(data)) {
        setEntries(data as LibraryEntry[]);
        setLoading(false);
      }
    });
  }, []);

  const filtered = filter === "All" ? entries : entries.filter((e) => e.status === filter);
  const watchlistEntries = entries.filter((e) => e.status === "Plan to Watch");

  const handleRemove = async (e: LibraryEntry) => {
    await api.removeLibrary(e.media_type, e.tmdb_id);
    setEntries((prev) => prev.filter((item) => item.id !== e.id));
  };

  const handleUndoLessLikeThis = async (item: HiddenTitle) => {
    await api.unhideTitle(item.media_type, item.tmdb_id);
    setLessLikeThis((prev) =>
      prev.filter((x) => !(x.media_type === item.media_type && x.tmdb_id === item.tmdb_id))
    );
  };

  return (
    <div className="mx-auto max-w-7xl space-y-5 sm:space-y-6 px-3.5 py-4 sm:px-6 sm:py-8 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Bookmark className="h-6 w-6 text-amber-400" />
            Library
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Your shows, movies, and personal watchlist.
          </p>
        </div>

        {watchlistEntries.length > 0 && (
          <button
            onClick={() => setWheelOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-amber-300"
          >
            <Dices className="h-4 w-4" />
            Spin the Wheel ({watchlistEntries.length})
          </button>
        )}
      </div>

      <div className="flex flex-nowrap sm:flex-wrap gap-1.5 overflow-x-auto pb-1 touch-pan-x">
        {FILTERS.map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={`shrink-0 rounded-xl px-3 py-1.5 text-xs font-semibold transition active:scale-95 ${
              filter === f
                ? "bg-amber-400 text-zinc-950"
                : "border border-white/10 bg-[#11141D] text-zinc-300 hover:text-white"
            }`}
          >
            {f}
            {f === "All"
              ? ` (${entries.length})`
              : f === "Less Like This"
                ? ` (${lessLikeThis.length})`
                : ` (${entries.filter((e) => e.status === f).length})`}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, idx) => (
            <div key={idx} className="aspect-[2/3] rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : filter === "Less Like This" ? (
        lessLikeThis.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-12 text-center text-sm text-zinc-400">
            No titles marked as <strong>Less Like This</strong> yet.
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
            {lessLikeThis.map((item) => {
              const poster = imageProxyUrl(item.poster_path, "w500");
              return (
                <div
                  key={`${item.media_type}-${item.tmdb_id}`}
                  className="group relative flex flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#11141D]"
                >
                  <Link to={`/${item.media_type}/${item.tmdb_id}`} className="relative aspect-[2/3] bg-zinc-900">
                    {poster ? (
                      <img src={poster} alt={item.title} decoding="async" className="h-full w-full object-cover" loading="lazy" />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-zinc-600">
                        {item.media_type === "tv" ? <Tv className="h-8 w-8" /> : <Film className="h-8 w-8" />}
                      </div>
                    )}
                    <span className="absolute left-2 top-2 rounded-md bg-rose-500/90 px-2 py-0.5 text-[10px] font-bold text-white">
                      Less Like This
                    </span>
                  </Link>
                  <div className="flex items-center justify-between gap-2 p-3">
                    <Link
                      to={`/${item.media_type}/${item.tmdb_id}`}
                      className="truncate text-sm font-semibold text-white hover:text-amber-300"
                    >
                      {item.title}
                    </Link>
                    <button
                      onClick={() => void handleUndoLessLikeThis(item)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-white/10 px-2 py-1 text-[10px] font-semibold text-zinc-300 transition hover:border-emerald-400/40 hover:text-emerald-300"
                      title={`Undo Less Like This for ${item.title}`}
                    >
                      <RotateCcw className="h-3 w-3" /> Undo
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-12 text-center text-sm text-zinc-400">
          No titles in this status yet. Open any movie or show and press{" "}
          <kbd className="font-mono-tech rounded border border-white/15 px-1.5 py-0.5 text-amber-300">m</kbd> to add it.
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
          {filtered.map((item) => {
            const poster = imageProxyUrl(item.poster_path, "w500");
            return (
              <div
                key={item.id}
                className="group relative flex flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#11141D]"
              >
                <Link to={`/${item.media_type}/${item.tmdb_id}`} className="relative aspect-[2/3] bg-zinc-900">
                  {poster ? (
                    <img src={poster} alt={item.title} decoding="async" className="h-full w-full object-cover" loading="lazy" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-zinc-600">
                      {item.media_type === "tv" ? <Tv className="h-8 w-8" /> : <Film className="h-8 w-8" />}
                    </div>
                  )}
                  <span className="absolute left-2 top-2 rounded-md bg-amber-400/90 px-2 py-0.5 text-[10px] font-bold text-zinc-950">
                    {item.status}
                  </span>
                  {item.status === "Plan to Watch" && arrivalsMap[`${item.media_type}:${item.tmdb_id}`] && (
                    <span
                      title={`Streaming on ${arrivalsMap[`${item.media_type}:${item.tmdb_id}`].join(", ")}`}
                      className="absolute right-2 top-2 rounded-md bg-emerald-500/90 px-1.5 py-0.5 text-[10px] font-bold text-zinc-950"
                    >
                      Streaming
                    </span>
                  )}
                </Link>
                <div className="flex items-center justify-between gap-2 p-3">
                  <Link
                    to={`/${item.media_type}/${item.tmdb_id}`}
                    className="truncate text-sm font-semibold text-white hover:text-amber-300"
                  >
                    {item.title}
                  </Link>
                  <button
                    onClick={() => void handleRemove(item)}
                    className="shrink-0 rounded p-1 text-zinc-500 transition hover:bg-red-500/15 hover:text-red-300"
                    aria-label={`Remove ${item.title}`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <WatchlistWheelModal open={wheelOpen} items={watchlistEntries} onClose={() => setWheelOpen(false)} />
    </div>
  );
}
