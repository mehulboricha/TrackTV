import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Download, Film, ListPlus, Plus, Trash2, Tv } from "lucide-react";
import { api, CustomList, CustomListDetail, imageProxyUrl, SmartListRule } from "../api/client";

export function ListsPage() {
  const { listId } = useParams<{ listId: string }>();
  const navigate = useNavigate();

  const [lists, setLists] = useState<CustomList[]>([]);
  const [detail, setDetail] = useState<CustomListDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isSmart, setIsSmart] = useState(false);
  const [ruleMediaType, setRuleMediaType] = useState<"all" | "movie" | "tv">("all");
  const [ruleStatus, setRuleStatus] = useState("");
  const [ruleMinRating, setRuleMinRating] = useState("");
  const [ruleMaxRuntime, setRuleMaxRuntime] = useState("");
  const [ruleOnStreaming, setRuleOnStreaming] = useState(false);
  const [ruleAddedDays, setRuleAddedDays] = useState("");

  useEffect(() => {
    setLoading(true);
    if (listId) {
      api
        .getList(Number(listId))
        .then(setDetail)
        .catch(() => setDetail(null))
        .finally(() => setLoading(false));
    } else {
      setDetail(null);
      api
        .lists()
        .then(setLists)
        .catch(() => {})
        .finally(() => setLoading(false));
    }
  }, [listId]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const rule: SmartListRule | null = isSmart
      ? {
          media_type: ruleMediaType,
          statuses: ruleStatus ? [ruleStatus] : [],
          genres: [],
          min_rating: ruleMinRating ? Number(ruleMinRating) : null,
          max_runtime: ruleMaxRuntime ? Number(ruleMaxRuntime) : null,
          added_within_days: ruleAddedDays ? Number(ruleAddedDays) : null,
          on_streaming: ruleOnStreaming,
        }
      : null;
    const created = await api.createList({
      name: name.trim(),
      description: description.trim() || undefined,
      rule,
    });
    setLists((prev) => [created, ...prev]);
    setName("");
    setDescription("");
    setIsSmart(false);
    setShowCreate(false);
  };

  const handleDeleteList = async (id: number) => {
    if (!window.confirm("Delete this custom list?")) return;
    await api.deleteList(id);
    if (listId) {
      navigate("/lists");
    } else {
      setLists((prev) => prev.filter((l) => l.id !== id));
    }
  };

  const handleRemoveItem = async (mediaType: "movie" | "tv", tmdbId: number) => {
    if (!detail) return;
    const updated = await api.removeFromList(detail.id, mediaType, tmdbId);
    setDetail(updated);
  };

  const handleExportList = (format: "json" | "csv") => {
    if (!detail) return;
    const slug = detail.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "") || "list";
    let content: string;
    let mime: string;
    if (format === "json") {
      content = JSON.stringify(
        {
          name: detail.name,
          description: detail.description,
          items: detail.items.map((i) => ({
            tmdb_id: i.tmdb_id,
            media_type: i.media_type,
            title: i.title,
            added_at: i.added_at,
          })),
        },
        null,
        2
      );
      mime = "application/json";
    } else {
      const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
      const rows = ["tmdb_id,media_type,title,added_at"];
      for (const i of detail.items) {
        rows.push([esc(i.tmdb_id), esc(i.media_type), esc(i.title), esc(i.added_at)].join(","));
      }
      content = rows.join("\n");
      mime = "text/csv;charset=utf-8";
    }
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tracktv-${slug}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (listId) {
    return (
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6 pb-16">
        <Link
          to="/lists"
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs text-zinc-300 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> All Lists
        </Link>

        {loading ? (
          <div className="h-48 rounded-2xl skeleton-shimmer" />
        ) : !detail ? (
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-8 text-center text-sm text-zinc-400">
            List not found.
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="text-2xl font-bold text-white">{detail.name}</h1>
                {detail.description && <p className="mt-1 text-sm text-zinc-400">{detail.description}</p>}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {detail.items.length > 0 && (
                  <>
                    <button
                      type="button"
                      onClick={() => handleExportList("csv")}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/40 hover:text-amber-300"
                    >
                      <Download className="h-3.5 w-3.5" /> Export CSV
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExportList("json")}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/40 hover:text-amber-300"
                    >
                      <Download className="h-3.5 w-3.5" /> Export JSON
                    </button>
                    <a
                      href={`/api/lists/${detail.id}/arr-feed`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3 py-1.5 text-xs font-semibold text-sky-300 hover:border-sky-400/40"
                    >
                      *arr JSON Feed
                    </a>
                  </>
                )}
                <button
                  onClick={() => void handleDeleteList(detail.id)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-1.5 text-xs font-semibold text-red-300 hover:bg-red-500/20"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Delete List
                </button>
              </div>
            </div>

            {detail.items.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-12 text-center text-sm text-zinc-400">
                No titles in this list yet. Open any movie or TV show and click <strong>Add to List</strong>.
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
                {detail.items.map((item) => {
                  const poster = imageProxyUrl(item.poster_path, "w342");
                  return (
                    <div
                      key={item.id}
                      className="flex flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#11141D]"
                    >
                      <Link to={`/${item.media_type}/${item.tmdb_id}`} className="relative aspect-[2/3] bg-zinc-900">
                        {poster ? (
                          <img src={poster} alt={item.title} className="h-full w-full object-cover" loading="lazy" />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-zinc-600">
                            {item.media_type === "tv" ? <Tv className="h-8 w-8" /> : <Film className="h-8 w-8" />}
                          </div>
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
                          onClick={() => void handleRemoveItem(item.media_type, item.tmdb_id)}
                          className="shrink-0 rounded p-1 text-zinc-500 hover:bg-red-500/15 hover:text-red-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <ListPlus className="h-6 w-6 text-amber-400" />
            Custom Lists
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Curate personal collections—comfort rewatches, weekend thrillers, or anime essentials.
          </p>
        </div>
        <button
          onClick={() => setShowCreate((s) => !s)}
          className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
        >
          <Plus className="h-4 w-4" />
          New List
        </button>
      </div>

      {showCreate && (
        <form onSubmit={handleCreate} className="space-y-3 rounded-2xl border border-amber-400/30 bg-[#11141D] p-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="List name (e.g. Rainy Day Comforts)"
              className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
            />
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description"
              className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
            />
          </div>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-zinc-300 cursor-pointer">
              <input
                type="checkbox"
                checked={isSmart}
                onChange={(e) => setIsSmart(e.target.checked)}
                className="rounded border-white/20 bg-[#090A0F] accent-amber-400"
              />
              Smart List (auto-updates from library rules)
            </label>
          </div>
          {isSmart && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 rounded-xl border border-white/10 bg-[#090A0F] p-3 text-xs">
              <select
                value={ruleMediaType}
                onChange={(e) => setRuleMediaType(e.target.value as "all" | "movie" | "tv")}
                className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1.5 text-white"
              >
                <option value="all">All Types</option>
                <option value="movie">Movies</option>
                <option value="tv">TV Shows</option>
              </select>
              <select
                value={ruleStatus}
                onChange={(e) => setRuleStatus(e.target.value)}
                className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1.5 text-white"
              >
                <option value="">Any Status</option>
                <option value="Plan to Watch">Plan to Watch</option>
                <option value="Watching">Watching</option>
                <option value="Completed">Completed</option>
                <option value="On Hold">On Hold</option>
              </select>
              <input
                type="number"
                step="0.5"
                min="0"
                max="10"
                value={ruleMinRating}
                onChange={(e) => setRuleMinRating(e.target.value)}
                placeholder="Min TMDB ★"
                className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1.5 text-white"
              />
              <input
                type="number"
                min="10"
                value={ruleMaxRuntime}
                onChange={(e) => setRuleMaxRuntime(e.target.value)}
                placeholder="Max mins"
                className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1.5 text-white"
              />
              <input
                type="number"
                min="1"
                value={ruleAddedDays}
                onChange={(e) => setRuleAddedDays(e.target.value)}
                placeholder="Added ≤ N days"
                className="rounded-lg border border-white/10 bg-[#11141D] px-2 py-1.5 text-white"
              />
              <label className="col-span-2 sm:col-span-5 inline-flex items-center gap-2 text-zinc-300 cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={ruleOnStreaming}
                  onChange={(e) => setRuleOnStreaming(e.target.checked)}
                  className="accent-sky-400"
                />
                Only titles currently available on streaming (flatrate/free)
              </label>
            </div>
          )}
          <div className="flex justify-end">
            <button
              type="submit"
              className="rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              Create List
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-40 rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : lists.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-12 text-center text-sm text-zinc-400">
          No custom lists yet. Click <strong>New List</strong> to create your first collection.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {lists.map((lst) => (
            <div
              key={lst.id}
              className="flex flex-col justify-between rounded-2xl border border-white/10 bg-[#11141D] p-5 transition hover:border-amber-400/40"
            >
              <Link to={`/lists/${lst.id}`} className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-bold text-white hover:text-amber-300">
                    {lst.name}
                    {lst.rule && (
                      <span className="rounded-md bg-sky-500/20 px-1.5 py-0.5 font-mono-tech text-[10px] font-semibold text-sky-300">
                        Smart
                      </span>
                    )}
                  </h2>
                  <span className="font-mono-tech text-xs text-amber-300">{lst.item_count} items</span>
                </div>
                {lst.description && <p className="text-xs text-zinc-400 line-clamp-2">{lst.description}</p>}
                {lst.preview_posters.length > 0 && (
                  <div className="flex gap-2 pt-1">
                    {lst.preview_posters.map((p, idx) => {
                      const src = imageProxyUrl(p, "w185");
                      return src ? (
                        <img key={idx} src={src} alt="" className="h-16 w-11 rounded-lg object-cover" />
                      ) : null;
                    })}
                  </div>
                )}
              </Link>
              <div className="mt-4 flex justify-end border-t border-white/[0.06] pt-3">
                <button
                  onClick={() => void handleDeleteList(lst.id)}
                  className="text-xs text-zinc-500 hover:text-red-300"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
