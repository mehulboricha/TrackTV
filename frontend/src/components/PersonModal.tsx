import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BookmarkCheck, Sparkles, User, X } from "lucide-react";
import { api, imageProxyUrl, PersonDetail } from "../api/client";
import { useScrollLock, useSwipeToDismiss } from "../hooks/useScrollLock";

interface PersonModalProps {
  personId: number | null;
  onClose: () => void;
}

export function PersonModal({ personId, onClose }: PersonModalProps) {
  const [person, setPerson] = useState<PersonDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!personId) {
      setPerson(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .person(personId)
      .then((res) => {
        if (!cancelled) setPerson(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load person");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [personId]);

  useScrollLock(Boolean(personId));
  const swipeDismiss = useSwipeToDismiss(onClose);

  if (!personId) return null;

  const avatar = imageProxyUrl(person?.profile_path, "w342");

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="modal-backdrop fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/80 p-0 sm:p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] sm:max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-t-3xl sm:rounded-3xl border border-white/10 bg-[#11141D] pb-[env(safe-area-inset-bottom)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div
          {...swipeDismiss}
          className="flex items-center justify-between border-b border-white/10 px-6 py-4"
        >
          <div className="flex items-center gap-2 text-sm font-medium text-amber-300">
            <Sparkles className="h-4 w-4" />
            Cast & Crew Cross-Reference
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
            aria-label="Close modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="modal-scroll overflow-y-auto p-6">
          {loading && (
            <div className="space-y-4">
              <div className="flex gap-4">
                <div className="h-28 w-20 rounded-xl skeleton-shimmer" />
                <div className="flex-1 space-y-2">
                  <div className="h-6 w-48 rounded skeleton-shimmer" />
                  <div className="h-4 w-full rounded skeleton-shimmer" />
                  <div className="h-4 w-3/4 rounded skeleton-shimmer" />
                </div>
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">{error}</div>
          )}

          {person && !loading && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row gap-5">
                <div className="h-32 w-24 shrink-0 overflow-hidden rounded-2xl bg-zinc-800">
                  {avatar ? (
                    <img src={avatar} alt={person.name} className="h-full w-full object-cover" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-zinc-500">
                      <User className="h-8 w-8" />
                    </div>
                  )}
                </div>
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-2xl font-bold text-white">{person.name}</h2>
                    {person.library_overlap_count > 0 && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-400/20 px-2.5 py-0.5 text-xs font-semibold text-amber-300 ring-1 ring-amber-400/30">
                        <BookmarkCheck className="h-3.5 w-3.5" />
                        In {person.library_overlap_count} of your library titles
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-zinc-400">
                    {[person.known_for_department, person.birthday, person.place_of_birth].filter(Boolean).join(" · ")}
                  </div>
                  {person.biography && (
                    <p className="line-clamp-4 text-sm leading-relaxed text-zinc-300">{person.biography}</p>
                  )}
                </div>
              </div>

              <div>
                <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-zinc-400">
                  Filmography & Library Matches
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {person.credits.map((credit) => {
                    const thumb = imageProxyUrl(credit.poster_path, "w185");
                    return (
                      <Link
                        key={`${credit.media_type}-${credit.tmdb_id}`}
                        to={`/${credit.media_type}/${credit.tmdb_id}`}
                        onClick={onClose}
                        className={`flex items-center gap-3 rounded-xl border p-2.5 transition ${
                          credit.in_library
                            ? "border-amber-400/40 bg-amber-400/[0.08] hover:bg-amber-400/15"
                            : "border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.06]"
                        }`}
                      >
                        <div className="h-14 w-10 shrink-0 overflow-hidden rounded-lg bg-zinc-800">
                          {thumb && <img src={thumb} alt={credit.title} className="h-full w-full object-cover" />}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-sm font-semibold text-white">{credit.title}</span>
                          </div>
                          <div className="truncate text-xs text-zinc-400">
                            {credit.character_or_job || credit.media_type.toUpperCase()}
                            {credit.release_date ? ` · ${credit.release_date.slice(0, 4)}` : ""}
                          </div>
                          {credit.in_library && (
                            <span className="mt-1 inline-flex items-center gap-1 rounded bg-amber-400/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                              <BookmarkCheck className="h-3 w-3" /> {credit.library_status}
                            </span>
                          )}
                        </div>
                      </Link>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
