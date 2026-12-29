import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Command, Compass, Film, Search, Sparkles, Tv, X } from "lucide-react";
import { api, LibraryEntry } from "../api/client";
import { getMemCached } from "../api/cache";
import { useScrollLock, useVisualViewportMaxHeight } from "../hooks/useScrollLock";

interface CommandPaletteModalProps {
  open: boolean;
  onClose: () => void;
  onRefreshApp: () => void;
}

const PAGES = [
  { label: "Discover", path: "/", keywords: "home trending" },
  { label: "Up Next", path: "/up-next", keywords: "queue episodes" },
  { label: "Picks For You", path: "/picks", keywords: "recommendations tonight blend" },
  { label: "Library", path: "/library", keywords: "watchlist watching completed" },
  { label: "Lists & Smart Lists", path: "/lists", keywords: "collections smart" },
  { label: "Release Calendar", path: "/calendar", keywords: "schedule upcoming" },
  { label: "Stats & Wrapped", path: "/stats", keywords: "heatmap analytics" },
  { label: "Import & Backups", path: "/import", keywords: "csv json tvtime" },
  { label: "Media Servers & Sync", path: "/integrations", keywords: "plex jellyfin emby scrobble" },
  { label: "Profile & Certificates", path: "/profile", keywords: "https cert ca" },
];

export function CommandPaletteModal({ open, onClose, onRefreshApp }: CommandPaletteModalProps) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [entries, setEntries] = useState<LibraryEntry[]>(() => getMemCached<LibraryEntry[]>("/api/library") ?? []);
  const inputRef = useRef<HTMLInputElement>(null);
  const vpMaxHeight = useVisualViewportMaxHeight(open);
  useScrollLock(open);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    api.library().then(setEntries).catch(() => {});
    window.setTimeout(() => inputRef.current?.focus(), 30);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const { matchedPages, matchedLibrary } = useMemo(() => {
    const raw = query.trim();
    const tokens = raw.toLowerCase().split(/\s+/).filter(Boolean);
    let statusFilter: string | null = null;
    let typeFilter: string | null = null;
    let minRating = 0;
    const textTokens: string[] = [];

    for (const tok of tokens) {
      if (tok.startsWith("status:")) statusFilter = tok.slice(7).replace(/_/g, " ");
      else if (tok.startsWith("type:")) typeFilter = tok.slice(5);
      else if (tok.startsWith("rating:>=")) minRating = Number(tok.slice(9)) || 0;
      else textTokens.push(tok);
    }

    const text = textTokens.join(" ");
    const pages = PAGES.filter(
      (p) =>
        !statusFilter &&
        !typeFilter &&
        minRating === 0 &&
        (!text || p.label.toLowerCase().includes(text) || p.keywords.includes(text))
    ).slice(0, 5);

    const lib = entries
      .filter((e) => {
        if (statusFilter && e.status.toLowerCase() !== statusFilter) return false;
        if (typeFilter && e.media_type !== typeFilter) return false;
        if (minRating > 0 && (e.rating ?? 0) < minRating) return false;
        if (text && !e.title.toLowerCase().includes(text)) return false;
        return true;
      })
      .slice(0, 8);

    return { matchedPages: pages, matchedLibrary: lib };
  }, [query, entries]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="modal-backdrop fixed inset-0 z-50 flex items-start justify-center bg-black/80 p-3 pt-14 sm:pt-20 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={vpMaxHeight ? { maxHeight: `${vpMaxHeight - 72}px` } : undefined}
        className="flex max-h-[75vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#11141D] shadow-2xl"
      >
        <div className="flex items-center gap-2.5 border-b border-white/10 px-4 py-3">
          <Command className="h-4 w-4 shrink-0 text-amber-400" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to page, library title, or filter (status:watching type:tv rating:>=4)..."
            className="w-full bg-transparent text-sm text-white placeholder-zinc-500 outline-none"
          />
          <button onClick={onClose} className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="modal-scroll overflow-y-auto p-3 space-y-4">
          {matchedPages.length > 0 && (
            <div className="space-y-1">
              <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Navigation</div>
              {matchedPages.map((p) => (
                <button
                  key={p.path}
                  onClick={() => {
                    navigate(p.path);
                    onClose();
                  }}
                  className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-xs font-medium text-zinc-200 hover:bg-white/10 hover:text-amber-300"
                >
                  <span className="flex items-center gap-2">
                    <Compass className="h-3.5 w-3.5 text-amber-400" />
                    {p.label}
                  </span>
                  <span className="font-mono-tech text-[10px] text-zinc-500">{p.path}</span>
                </button>
              ))}
            </div>
          )}

          <div className="space-y-1">
            <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              Library {matchedLibrary.length > 0 ? `(${matchedLibrary.length})` : ""}
            </div>
            {matchedLibrary.length === 0 ? (
              <div className="px-3 py-2 text-xs text-zinc-500">No matching library titles.</div>
            ) : (
              matchedLibrary.map((item) => (
                <button
                  key={`${item.media_type}-${item.tmdb_id}`}
                  onClick={() => {
                    navigate(`/${item.media_type}/${item.tmdb_id}`);
                    onClose();
                  }}
                  className="flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs text-zinc-200 hover:bg-white/10"
                >
                  <span className="flex items-center gap-2 truncate font-medium">
                    {item.media_type === "tv" ? (
                      <Tv className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                    ) : (
                      <Film className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                    )}
                    <span className="truncate">{item.title}</span>
                  </span>
                  <span className="shrink-0 font-mono-tech text-[10px] text-zinc-400">
                    {item.status}
                    {item.rating ? ` · ★${item.rating}` : ""}
                  </span>
                </button>
              ))
            )}
          </div>

          <div className="border-t border-white/10 pt-2 flex flex-wrap gap-2 px-1">
            <button
              onClick={() => {
                onRefreshApp();
                onClose();
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-zinc-300 hover:text-amber-300"
            >
              <Sparkles className="h-3 w-3 text-amber-400" />
              Force Refresh Cache
            </button>
            <button
              onClick={() => {
                navigate("/library?status=Plan+to+Watch");
                onClose();
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-zinc-300 hover:text-amber-300"
            >
              <Search className="h-3 w-3 text-sky-400" />
              Plan to Watch
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
