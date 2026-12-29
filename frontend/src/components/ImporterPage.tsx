import { FormEvent, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  FileArchive,
  Loader2,
  Upload,
  XCircle,
} from "lucide-react";
import { api, ImportFormat, ImportJob, UserProfile } from "../api/client";

const FORMAT_OPTIONS: { id: ImportFormat; label: string; hint: string }[] = [
  { id: "auto", label: "Auto-Detect Format", hint: "Detects TV Time, IMDb, Letterboxd, Trakt, Simkl, MAL, or TrackTV JSON" },
  { id: "tvtime_gdpr", label: "TV Time GDPR Export (.zip / .csv / .json)", hint: "Matches tvdb_id + episode watch timestamps" },
  { id: "imdb_csv", label: "IMDb Ratings / Watchlist (.csv)", hint: "Uses Const (tt...) IDs & converts 1–10 ratings to half-stars" },
  { id: "letterboxd", label: "Letterboxd Export (.zip / .csv)", hint: "Imports watched.csv, diary.csv, ratings, watchlist & lists" },
  { id: "trakt_json", label: "Trakt Raw Export (.zip / .json)", hint: "Imports watched movies, shows, episode logs & ratings" },
  { id: "simkl", label: "Simkl Backup (.json)", hint: "Imports movies, TV shows & anime with TMDB/IMDb/TVDB IDs" },
  { id: "mal_xml", label: "MyAnimeList Export (.xml / .xml.gz)", hint: "Imports anime statuses, watched episode counts & scores" },
  { id: "tracktv_json", label: "TrackTV JSON Backup (.json)", hint: "Restores a TrackTV portable JSON export" },
];

export function ImporterPage({ user }: { user: UserProfile }) {
  const [format, setFormat] = useState<ImportFormat>("auto");
  const [file, setFile] = useState<File | null>(null);
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [uploading, setUploading] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof api.previewImport>> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadJobs = () => {
    api.importJobs().then(setJobs).catch(() => {});
  };

  useEffect(() => {
    loadJobs();
  }, []);

  // Poll live progress while any job is queued/running
  useEffect(() => {
    const hasActive = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (!hasActive) return;
    const timer = window.setInterval(loadJobs, 1200);
    return () => window.clearInterval(timer);
  }, [jobs]);

  const handlePreview = async () => {
    if (!file) return;
    setError(null);
    setPreviewing(true);
    try {
      const res = await api.previewImport(file, format);
      setPreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    } finally {
      setPreviewing(false);
    }
  };

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const job = await api.uploadImport(file, format);
      setJobs((prev) => [job, ...prev]);
      setFile(null);
      setPreview(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Upload className="h-6 w-6 text-amber-400" />
            Import & Portable Backups
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Import your watch history from TV Time, IMDb, Letterboxd, Trakt, Simkl, or MyAnimeList.
          </p>
        </div>
      </div>

      {/* Portable Backups */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="flex items-center justify-between gap-4 rounded-2xl border border-white/10 bg-[#11141D] p-5">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <FileArchive className="h-4 w-4 text-amber-400" />
              Portable JSON Backup
            </div>
            <p className="mt-1 text-xs text-zinc-400">
              Exports your watchlist, episode history, ratings, and custom lists as a portable file.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <a
              href="/api/backup/export.json"
              className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              <Download className="h-4 w-4" />
              Export JSON
            </a>
            <a
              href="/api/imports/export/tvtime.csv"
              className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#090A0F] px-3 py-2 text-xs font-semibold text-zinc-200 hover:border-amber-400/50 hover:text-amber-300"
            >
              <Download className="h-4 w-4" />
              TV Time CSV
            </a>
          </div>
        </div>

        {user.role === "admin" && (
          <div className="flex items-center justify-between gap-4 rounded-2xl border border-white/10 bg-[#11141D] p-5">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Database className="h-4 w-4 text-sky-400" />
                Full SQLite WAL Snapshot (Admin)
              </div>
              <p className="mt-1 text-xs text-zinc-400">
                Creates an atomic snapshot of your entire TrackTV database.
              </p>
            </div>
            <a
              href="/api/admin/backup/sqlite"
              className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-sky-400/40 bg-sky-400/15 px-4 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-400/25"
            >
              <Download className="h-4 w-4" />
              Download DB
            </a>
          </div>
        )}
      </div>

      {/* Upload Form */}
      <form onSubmit={handleUpload} className="rounded-2xl border border-white/10 bg-[#11141D] p-6 space-y-5">
        <h2 className="text-base font-semibold text-white">Start a Throttled Background Import</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-zinc-400">Source App / Format</label>
            <select
              value={format}
              onChange={(e) => setFormat(e.target.value as ImportFormat)}
              className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2.5 text-sm text-white"
            >
              {FORMAT_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
            <p className="mt-1.5 text-xs text-zinc-500">
              {FORMAT_OPTIONS.find((o) => o.id === format)?.hint}
            </p>
          </div>

          <div>
            <label className="block text-xs font-medium text-zinc-400">Export File (.zip, .csv, .json, .xml, .xml.gz)</label>
            <input
              type="file"
              accept=".zip,.csv,.json,.xml,.gz"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setPreview(null);
              }}
              className="mt-1.5 block w-full rounded-xl border border-dashed border-white/20 bg-[#090A0F] px-3 py-2 text-xs text-zinc-300 file:mr-3 file:rounded-lg file:border-0 file:bg-amber-400 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-zinc-950"
            />
          </div>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {error}
          </div>
        )}

        {preview && (
          <div className="rounded-xl border border-white/10 bg-[#090A0F] p-4 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-amber-300">
                Preview: {preview.total_items} items ({preview.detected_format})
              </span>
              <span className="text-zinc-400">
                {preview.already_in_library} already in library · {Math.max(0, preview.total_items - preview.already_in_library)} new
              </span>
            </div>
            <div className="max-h-40 overflow-y-auto space-y-1 text-xs">
              {preview.sample.map((s, idx) => (
                <div key={`${s.title}-${idx}`} className="flex items-center justify-between gap-2 border-b border-white/5 py-1 text-zinc-300">
                  <span className="truncate font-medium">
                    {s.title} {s.year ? `(${s.year})` : ""}
                  </span>
                  <span className="shrink-0 font-mono-tech text-[11px] text-zinc-400">
                    {s.media_type.toUpperCase()} · {s.status}
                    {s.episode_count > 0 ? ` · ${s.episode_count} eps` : ""}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button
            type="button"
            disabled={!file || previewing || uploading}
            onClick={handlePreview}
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#090A0F] px-4 py-2.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/50 hover:text-amber-300 disabled:opacity-50"
          >
            {previewing && <Loader2 className="h-4 w-4 animate-spin" />}
            Preview File
          </button>
          <button
            type="submit"
            disabled={!file || uploading}
            className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-5 py-2.5 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-50"
          >
            {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            {uploading ? "Parsing & Queuing..." : "Queue Import Job"}
          </button>
        </div>
      </form>

      {/* Import Jobs List */}
      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-white">Import Queue History</h2>
        {jobs.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-8 text-center text-sm text-zinc-400">
            No import jobs yet.
          </div>
        ) : (
          jobs.map((job) => {
            const pct = job.total_items > 0 ? Math.round((job.processed_items / job.total_items) * 100) : 100;
            return (
              <div key={job.id} className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    {job.status === "completed" ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    ) : job.status === "failed" || job.status === "cancelled" ? (
                      <XCircle className="h-4 w-4 text-red-400" />
                    ) : (
                      <Loader2 className="h-4 w-4 animate-spin text-amber-400" />
                    )}
                    <span className="font-semibold text-white">{job.filename}</span>
                    <span className="rounded bg-white/10 px-2 py-0.5 font-mono-tech text-[10px] uppercase text-zinc-300">
                      {job.source_format}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 font-mono-tech text-xs text-zinc-400">
                    <span>
                      {job.processed_items}/{job.total_items} ({pct}%)
                    </span>
                    {(job.status === "queued" || job.status === "running") && (
                      <button
                        onClick={() => void api.cancelImportJob(job.id).then(loadJobs)}
                        className="rounded-lg border border-red-500/30 px-2.5 py-1 text-[11px] text-red-300 hover:bg-red-500/15"
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </div>

                <div className="h-2 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-amber-400 transition-all"
                    style={{ width: `${Math.max(2, pct)}%` }}
                  />
                </div>

                <div className="flex flex-wrap gap-4 text-xs text-zinc-400">
                  <span className="text-emerald-300">{job.imported_items} imported</span>
                  <span>{job.skipped_items} updated/skipped</span>
                  {job.failed_items > 0 && <span className="text-amber-300">{job.failed_items} unmatched</span>}
                </div>

                {job.errors.length > 0 && (
                  <details className="text-xs text-zinc-400">
                    <summary className="cursor-pointer text-amber-300 hover:underline">
                      View {job.errors.length} warnings/unmatched items
                    </summary>
                    <ul className="mt-2 max-h-32 overflow-y-auto space-y-1 rounded-xl bg-black/30 p-3 font-mono-tech text-[11px]">
                      {job.errors.map((err, i) => (
                        <li key={i}>{err}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            );
          })
        )}
      </section>
    </div>
  );
}
