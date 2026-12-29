import { useState } from "react";
import { Loader2, ThumbsDown } from "lucide-react";
import { api, MediaType } from "../api/client";

interface HideButtonProps {
  tmdbId: number;
  mediaType: MediaType;
  title: string;
  posterPath?: string | null;
  onHidden: () => void;
  className?: string;
}

export function HideButton({
  tmdbId,
  mediaType,
  title,
  posterPath,
  onHidden,
  className = "",
}: HideButtonProps) {
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  if (confirming) {
    return (
      <div
        onClick={(e) => e.preventDefault()}
        className={`flex items-center gap-1.5 rounded-lg bg-[#11141D]/95 p-1 shadow-xl ring-1 ring-rose-400/40 ${className}`}
      >
        <button
          type="button"
          disabled={busy}
          onClick={async (e) => {
            e.preventDefault();
            e.stopPropagation();
            setBusy(true);
            try {
              await api.hideTitle({ tmdb_id: tmdbId, media_type: mediaType, title, poster_path: posterPath });
              onHidden();
            } finally {
              setBusy(false);
            }
          }}
          className="inline-flex items-center gap-1 rounded-md bg-rose-500/90 px-2 py-1 text-[10px] font-bold text-white hover:bg-rose-400"
        >
          {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <ThumbsDown className="h-3 w-3" />}
          Less Like This
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            setConfirming(false);
          }}
          className="rounded-md px-1.5 py-1 text-[10px] font-semibold text-zinc-300 hover:text-white"
        >
          Cancel
        </button>
      </div>
    );
  }

  return (
    <button
      type="button"
      title={`Less like "${title}" — hide and steer Picks away`}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        setConfirming(true);
      }}
      className={`inline-flex items-center justify-center rounded-lg bg-black/70 p-1.5 text-zinc-300 transition hover:bg-rose-500/80 hover:text-white ${className}`}
    >
      <ThumbsDown className="h-3.5 w-3.5" />
    </button>
  );
}
