import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { EyeOff, Film, Loader2, RotateCcw, Search, Star, Tv, X } from "lucide-react";
import { api, HiddenTitle, imageProxyUrl } from "../api/client";

export function HiddenPage() {
  const [items, setItems] = useState<HiddenTitle[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    api
      .hiddenTitles()
      .then(setItems)
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const unhide = async (item: HiddenTitle) => {
    const key = `${item.media_type}-${item.tmdb_id}`;
    setBusyKey(key);
    try {
      await api.unhideTitle(item.media_type, item.tmdb_id);
      setItems((prev) => prev.filter((x) => !(x.media_type === item.media_type && x.tmdb_id === item.tmdb_id)));
    } finally {
      setBusyKey(null);
    }
  };

  const filtered = items.filter((item) => item.title.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <EyeOff className="h-6 w-6 text-rose-400" />
            Hidden Titles
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Titles you’ve dismissed from Discover and Picks. Unhide any of them whenever you change your mind.
          </p>
        </div>
        <Link
          to="/picks"
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3.5 py-2 text-xs font-semibold text-zinc-200 hover:border-amber-400/40"
        >
          Back to Picks
        </Link>
      </div>

      {items.length > 0 && (
        <div className="relative max-w-sm">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search hidden titles..."
            className="h-10 w-full rounded-xl border border-white/10 bg-[#11141D] pl-9 pr-3 text-sm text-white placeholder-zinc-500 focus:border-amber-400/50 focus:outline-none"
          />
          {query && (
            <button
              onClick={() => setQuery("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="aspect-[2/3] rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-white/15 bg-[#11141D]/60 p-12 text-center">
          <EyeOff className="mx-auto h-8 w-8 text-zinc-500" />
          <p className="mt-3 text-base font-semibold text-white">
            {items.length === 0 ? "Nothing hidden yet" : "No hidden titles match your search"}
          </p>
          <p className="mt-1 text-sm text-zinc-400">
            Use the <strong className="text-amber-300">Hide</strong> button on any Discover card or Pick to add it here.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {filtered.map((item) => {
            const poster = imageProxyUrl(item.poster_path, "w342");
            const key = `${item.media_type}-${item.tmdb_id}`;
            return (
              <div key={key} className="group relative overflow-hidden rounded-2xl border border-white/10 bg-[#11141D]">
                <Link to={`/${item.media_type}/${item.tmdb_id}`} className="block aspect-[2/3] bg-zinc-900">
                  {poster ? (
                    <img src={poster} alt={item.title} loading="lazy" decoding="async" className="h-full w-full object-cover" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-zinc-600">
                      {item.media_type === "tv" ? <Tv className="h-8 w-8" /> : <Film className="h-8 w-8" />}
                    </div>
                  )}
                </Link>
                <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#090A0F] via-[#090A0F]/70 to-transparent" />
                <div className="absolute left-2 right-2 top-2 flex items-center justify-between gap-1.5">
                  <span className="rounded-md bg-black/75 px-1.5 py-0.5 font-mono-tech text-[10px] uppercase text-zinc-200">
                    {item.media_type}
                  </span>
                  <span className="rounded-md bg-rose-500/90 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
                    Hidden
                  </span>
                </div>
                <div className="absolute inset-x-0 bottom-0 p-3">
                  <Link
                    to={`/${item.media_type}/${item.tmdb_id}`}
                    className="line-clamp-2 block text-sm font-bold leading-tight text-white drop-shadow-[0_1px_4px_rgba(0,0,0,0.9)] hover:text-amber-300"
                  >
                    {item.title}
                  </Link>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-zinc-300">
                    <span>{item.year || "—"}</span>
                    {item.vote_average > 0 && (
                      <span className="flex items-center gap-1 font-mono-tech text-amber-300">
                        <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                        {item.vote_average.toFixed(1)}
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => void unhide(item)}
                    disabled={busyKey === key}
                    className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-400 px-3 py-2 text-xs font-bold text-zinc-950 shadow-[0_6px_18px_-6px_rgba(52,211,153,0.8)] transition hover:bg-emerald-300 disabled:opacity-60"
                  >
                    {busyKey === key ? <Loader2 className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />}
                    Unhide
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
