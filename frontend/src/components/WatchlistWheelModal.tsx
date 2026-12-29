import { useState } from "react";
import { Link } from "react-router-dom";
import { Dices, Film, Sparkles, Tv, X } from "lucide-react";
import { imageProxyUrl, LibraryEntry } from "../api/client";
import { useScrollLock, useSwipeToDismiss } from "../hooks/useScrollLock";

interface WatchlistWheelModalProps {
  open: boolean;
  items: LibraryEntry[];
  onClose: () => void;
}

export function WatchlistWheelModal({ open, items, onClose }: WatchlistWheelModalProps) {
  const [spinning, setSpinning] = useState(false);
  const [winner, setWinner] = useState<LibraryEntry | null>(items[0] ?? null);

  useScrollLock(open);
  const swipeDismiss = useSwipeToDismiss(onClose);

  if (!open) return null;

  const spin = () => {
    if (items.length === 0 || spinning) return;
    setSpinning(true);
    let ticks = 0;
    const timer = window.setInterval(() => {
      ticks += 1;
      setWinner(items[Math.floor(Math.random() * items.length)]);
      if (ticks >= 14) {
        window.clearInterval(timer);
        setSpinning(false);
      }
    }, 85);
  };

  const poster = imageProxyUrl(winner?.poster_path, "w342");

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-t-3xl sm:rounded-3xl border border-amber-400/35 bg-[#11141D] p-5 sm:p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:pb-6 text-center shadow-2xl space-y-5"
      >
        <div
          {...swipeDismiss}
          className="flex items-center justify-between border-b border-white/10 pb-3"
        >
          <div className="flex items-center gap-2 text-sm font-bold text-amber-300">
            <Dices className="h-4 w-4" /> Spin the Watchlist Wheel
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-zinc-400 hover:bg-white/10">
            <X className="h-4 w-4" />
          </button>
        </div>

        {winner && (
          <div className="flex flex-col items-center gap-3">
            <div
              className={`h-56 w-36 overflow-hidden rounded-2xl border border-amber-400/40 bg-zinc-900 shadow-xl transition-transform ${
                spinning ? "scale-95 opacity-80" : "scale-100"
              }`}
            >
              {poster ? (
                <img src={poster} alt={winner.title} className="h-full w-full object-cover" />
              ) : (
                <div className="flex h-full w-full items-center justify-center text-zinc-600">
                  {winner.media_type === "tv" ? <Tv className="h-10 w-10" /> : <Film className="h-10 w-10" />}
                </div>
              )}
            </div>
            <h3 className="text-lg font-bold text-white">{winner.title}</h3>
            <span className="rounded bg-white/10 px-2 py-0.5 font-mono-tech text-[10px] uppercase text-zinc-300">
              {winner.media_type} · {winner.status}
            </span>
          </div>
        )}

        <div className="flex items-center justify-center gap-3 pt-1">
          <button
            onClick={spin}
            disabled={spinning || items.length === 0}
            className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-5 py-2.5 text-xs font-bold text-zinc-950 hover:bg-amber-300 disabled:opacity-60"
          >
            <Sparkles className={`h-4 w-4 ${spinning ? "animate-spin" : ""}`} />
            {spinning ? "Spinning..." : "Spin Again"}
          </button>
          {winner && !spinning && (
            <Link
              to={`/${winner.media_type}/${winner.tmdb_id}`}
              onClick={onClose}
              className="rounded-xl border border-white/15 bg-white/5 px-4 py-2.5 text-xs font-semibold text-white hover:bg-white/15"
            >
              Open Title →
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}
