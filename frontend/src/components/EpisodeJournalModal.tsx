import { FormEvent, useState } from "react";
import { Sparkles, X } from "lucide-react";
import { api, CastMember, EpisodeItem, EpisodeLog, REACTION_TAGS, ReactionTag } from "../api/client";
import { useScrollLock, useSwipeToDismiss, useVisualViewportMaxHeight } from "../hooks/useScrollLock";
import { StarRating } from "./StarRating";

interface EpisodeJournalModalProps {
  tmdbId: number;
  episode: EpisodeItem;
  existingLog: EpisodeLog | undefined;
  cast: CastMember[];
  onClose: () => void;
  onSaved: (log: EpisodeLog) => void;
}

export function EpisodeJournalModal({
  tmdbId,
  episode,
  existingLog,
  cast,
  onClose,
  onSaved,
}: EpisodeJournalModalProps) {
  const [rating, setRating] = useState<number | null>(existingLog?.rating ?? null);
  const [reaction, setReaction] = useState<ReactionTag | null>(existingLog?.reaction_tag ?? null);
  const [character, setCharacter] = useState(existingLog?.favorite_character ?? "");
  const [notes, setNotes] = useState(existingLog?.notes ?? "");
  const [watchedDate, setWatchedDate] = useState<string>(() =>
    existingLog?.watched_at ? existingLog.watched_at.slice(0, 10) : ""
  );
  const [undated, setUndated] = useState<boolean>(Boolean(existingLog && !existingLog.watched_at));
  const [saving, setSaving] = useState(false);

  const characterSuggestions = cast
    .map((c) => c.character?.split("/")[0]?.trim())
    .filter((ch): ch is string => Boolean(ch))
    .slice(0, 6);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await api.updateEpisodeLog({
        tmdb_id: tmdbId,
        season_number: episode.season_number,
        episode_number: episode.episode_number,
        ...(undated
          ? { clear_watched_at: true }
          : watchedDate
            ? { watched_at: `${watchedDate}T12:00:00Z` }
            : {}),
        rating: rating ?? undefined,
        clear_rating: rating === null,
        reaction_tag: reaction ?? undefined,
        clear_reaction: reaction === null,
        favorite_character: character,
        notes,
      });
      onSaved(updated);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  useScrollLock(true);
  const swipeDismiss = useSwipeToDismiss(onClose);
  const vpMaxHeight = useVisualViewportMaxHeight(true);

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <form
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        style={vpMaxHeight ? { maxHeight: `${vpMaxHeight - 16}px` } : undefined}
        className="modal-scroll max-h-[90vh] w-full max-w-lg space-y-5 overflow-y-auto rounded-t-3xl sm:rounded-3xl border border-white/10 bg-[#11141D] p-5 sm:p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:pb-6 shadow-2xl"
      >
        <div
          {...swipeDismiss}
          className="flex items-start justify-between gap-3 border-b border-white/10 pb-3"
        >
          <div>
            <div className="font-mono-tech text-xs text-amber-400">
              S{String(episode.season_number).padStart(2, "0")}E
              {String(episode.episode_number).padStart(2, "0")} · EPISODE JOURNAL
            </div>
            <h2 className="mt-0.5 text-lg font-bold text-white">{episode.name}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-zinc-400 hover:bg-white/10"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-zinc-400">Watched Date</label>
            <input
              type="date"
              disabled={undated}
              value={watchedDate}
              onChange={(e) => setWatchedDate(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-1.5 text-xs text-white disabled:opacity-40"
            />
          </div>
          <label className="flex items-end gap-2 pb-1.5 text-xs text-zinc-300 cursor-pointer">
            <input
              type="checkbox"
              checked={undated}
              onChange={(e) => setUndated(e.target.checked)}
              className="accent-amber-400"
            />
            Watched in the past (undated)
          </label>
        </div>

        <div>
          <label className="mb-2 block text-xs font-medium text-zinc-400">Episode Rating</label>
          <StarRating value={rating} onChange={setRating} />
        </div>

        <div>
          <label className="mb-2 flex items-center gap-1.5 text-xs font-medium text-zinc-400">
            <Sparkles className="h-3.5 w-3.5 text-amber-400" /> Mood Reaction
          </label>
          <div className="flex flex-wrap gap-1.5">
            {REACTION_TAGS.map((tag) => {
              const active = reaction === tag;
              return (
                <button
                  key={tag}
                  type="button"
                  onClick={() => setReaction(active ? null : tag)}
                  className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                    active
                      ? "bg-amber-400 text-zinc-950"
                      : "border border-white/10 bg-white/[0.04] text-zinc-300 hover:border-amber-400/40"
                  }`}
                >
                  {tag}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">
            Favorite Character (MVP of this episode)
          </label>
          <input
            type="text"
            value={character}
            onChange={(e) => setCharacter(e.target.value)}
            placeholder="Pick below or type a character..."
            className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
          />
          {characterSuggestions.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {characterSuggestions.map((ch) => (
                <button
                  key={ch}
                  type="button"
                  onClick={() => setCharacter(ch)}
                  className={`rounded-lg border px-2 py-1 text-[11px] transition ${
                    character === ch
                      ? "border-amber-400 bg-amber-400/15 text-amber-300"
                      : "border-white/10 bg-white/[0.03] text-zinc-400 hover:text-white"
                  }`}
                >
                  {ch}
                </button>
              ))}
            </div>
          )}
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-zinc-400">Private Notes</label>
          <textarea
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Thoughts, favorite lines, theories..."
            className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
          />
        </div>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-white/10 px-4 py-2 text-xs font-medium text-zinc-300"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="rounded-xl bg-amber-400 px-5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-60"
          >
            {saving ? "Saving..." : "Save Journal"}
          </button>
        </div>
      </form>
    </div>
  );
}
