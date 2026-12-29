import { memo, useRef } from "react";
import { Link } from "react-router-dom";
import { BookmarkCheck, Film, Star, Tv } from "lucide-react";
import { api, imageProxyUrl, MediaSummary } from "../api/client";
import { HideButton } from "./HideButton";

export const MediaCard = memo(function MediaCard({ item, onHidden }: { item: MediaSummary; onHidden?: () => void }) {
  const poster = imageProxyUrl(item.poster_path, "w342");
  const prefetchTimer = useRef<number | null>(null);

  const schedulePrefetch = () => {
    if ((navigator as { connection?: { saveData?: boolean } }).connection?.saveData) return;
    if (prefetchTimer.current !== null) return;
    prefetchTimer.current = window.setTimeout(() => {
      prefetchTimer.current = null;
      const country = localStorage.getItem("tracktv_country") || "IN";
      void api.detail(item.media_type, item.tmdb_id, country).catch(() => {});
    }, 120);
  };

  const cancelPrefetch = () => {
    if (prefetchTimer.current !== null) {
      window.clearTimeout(prefetchTimer.current);
      prefetchTimer.current = null;
    }
  };

  return (
    <div
      onMouseEnter={schedulePrefetch}
      onMouseLeave={cancelPrefetch}
      className="group relative flex flex-col overflow-hidden rounded-2xl border border-white/[0.07] bg-[#11141D] transition-transform duration-200 hover:-translate-y-1 hover:border-amber-400/40"
    >
      <Link to={`/${item.media_type}/${item.tmdb_id}`} className="block">
        <div className="relative aspect-[2/3] w-full overflow-hidden bg-zinc-900">
          {poster ? (
            <img
              src={poster}
              alt={item.title}
              width={342}
              height={513}
              loading="lazy"
              decoding="async"
              className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
            />
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center gap-2 text-zinc-600">
              {item.media_type === "tv" ? <Tv className="h-8 w-8" /> : <Film className="h-8 w-8" />}
              <span className="text-xs">No Poster</span>
            </div>
          )}
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#090A0F] via-transparent to-transparent opacity-80" />

          {/* Type & Rating pills */}
          <div className="absolute left-2.5 right-2.5 top-2.5 flex items-start justify-between gap-2">
            <span className="rounded-md bg-black/75 px-2 py-0.5 font-mono-tech text-[10px] font-semibold uppercase tracking-wider text-zinc-200">
              {item.media_type}
            </span>
            {item.vote_average > 0 && (
              <span className={`flex items-center gap-1 rounded-md bg-black/75 px-1.5 py-0.5 font-mono-tech text-[11px] font-semibold text-amber-300 ${onHidden ? "mr-8" : ""}`}>
                <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                {item.vote_average.toFixed(1)}
              </span>
            )}
          </div>

          {item.in_library && (
            <div className="absolute bottom-2.5 left-2.5 flex items-center gap-1 rounded-lg bg-amber-400/90 px-2 py-0.5 text-[11px] font-semibold text-zinc-950 shadow">
              <BookmarkCheck className="h-3 w-3" />
              {item.library_status}
            </div>
          )}
        </div>

        <div className="flex flex-1 flex-col justify-between p-3">
          <div>
            <h3 className="line-clamp-2 text-sm font-semibold leading-snug text-zinc-100 group-hover:text-amber-300 transition">
              {item.title}
            </h3>
            <div className="mt-1 flex items-center gap-2 text-xs text-zinc-400">
              {item.year && <span className="font-mono-tech">{item.year}</span>}
              {item.genres.length > 0 && (
                <span className="truncate text-zinc-500">· {item.genres.slice(0, 2).join(", ")}</span>
              )}
            </div>
          </div>
        </div>
      </Link>
      {onHidden && (
        <div className="absolute right-2.5 top-2.5 z-10">
          <HideButton
            tmdbId={item.tmdb_id}
            mediaType={item.media_type}
            title={item.title}
            posterPath={item.poster_path}
            onHidden={onHidden}
          />
        </div>
      )}
    </div>
  );
});

export function MediaCardSkeleton() {
  return (
    <div className="overflow-hidden rounded-2xl border border-white/[0.06] bg-[#11141D]">
      <div className="aspect-[2/3] w-full skeleton-shimmer" />
      <div className="space-y-2 p-3">
        <div className="h-4 w-4/5 rounded skeleton-shimmer" />
        <div className="h-3 w-1/2 rounded skeleton-shimmer" />
      </div>
    </div>
  );
}
