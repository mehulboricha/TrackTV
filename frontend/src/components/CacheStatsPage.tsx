import { useEffect, useState } from "react";
import { Activity, Database, HardDrive, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { api, CacheStatsResponse } from "../api/client";

export function CacheStatsPage() {
  const [stats, setStats] = useState<CacheStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [clearingScope, setClearingScope] = useState<"images" | "all" | null>(null);
  const [clearNotice, setClearNotice] = useState<string | null>(null);

  const refresh = () => {
    setLoading(true);
    api
      .cacheStats()
      .then(setStats)
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    refresh();
  }, []);

  if (loading && !stats) {
    return (
      <div className="mx-auto max-w-6xl space-y-4 px-4 py-8 sm:px-6">
        <div className="h-32 rounded-2xl skeleton-shimmer" />
        <div className="h-64 rounded-2xl skeleton-shimmer" />
      </div>
    );
  }

  if (!stats) return null;

  const tc = stats.tmdb_client;
  const img = stats.image_cache;
  const cacheDbMb = img.cache_db_mb ?? 0;
  const totalUsedMb = img.total_used_mb ?? img.used_mb;
  const imgPct = Math.min(100, Math.round((img.used_mb / Math.max(1, img.max_mb)) * 100));
  const dbPct = Math.min(100 - imgPct, Math.round((cacheDbMb / Math.max(1, img.max_mb)) * 100));

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Activity className="h-6 w-6 text-amber-400" />
            Cache & Rate-Limit Telemetry
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Live overview of TMDB request efficiency, local metadata caching, and WebP artwork storage.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={clearingScope !== null}
            onClick={async () => {
              if (!window.confirm("Clear all cached WebP images? They will be re-fetched at full quality on demand.")) return;
              setClearingScope("images");
              setClearNotice(null);
              try {
                const res = await api.clearServerCache("images");
                setClearNotice(`Cleared ${res.removed_images} cached WebP image(s).`);
                refresh();
              } finally {
                setClearingScope(null);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#11141D] px-3.5 py-2 text-xs font-semibold text-zinc-200 transition hover:border-amber-400/50 hover:text-amber-300 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {clearingScope === "images" ? "Clearing..." : "Clear Images"}
          </button>
          <button
            type="button"
            disabled={clearingScope !== null}
            onClick={async () => {
              if (!window.confirm("Clear all disposable server caches (images + TMDB metadata)? Your library, watch history, and settings are untouched.")) return;
              setClearingScope("all");
              setClearNotice(null);
              try {
                const res = await api.clearServerCache("all");
                setClearNotice(`Cleared ${res.removed_images} image(s) and ${res.cleared_rows} metadata row(s).`);
                refresh();
              } finally {
                setClearingScope(null);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/20 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {clearingScope === "all" ? "Clearing..." : "Clear All Cache"}
          </button>
          <button
            onClick={refresh}
            className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-[#11141D] px-4 py-2 text-xs font-semibold text-zinc-200 transition hover:border-amber-400/50 hover:text-amber-300"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Stats
          </button>
        </div>
      </div>

      {clearNotice && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-200">
          {clearNotice}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard
          label="Cache Hit Ratio"
          value={`${tc.cache_hit_ratio_percent}%`}
          sub={`${tc.db_cache_hits} DB · ${tc.memory_cache_hits} LRU`}
          accent="text-emerald-400"
        />
        <StatCard
          label="Outbound TMDB Calls"
          value={String(tc.outbound_api_calls)}
          sub={`${tc.coalesced_requests} coalesced · ${tc.etag_304_hits} 304s`}
          accent="text-amber-300"
        />
        <StatCard
          label="Circuit Breaker"
          value={tc.circuit_state.toUpperCase()}
          sub={`${tc.rate_limit_rps} req/s cap · ${tc.throttled_429_count} 429s`}
          accent={tc.circuit_state === "closed" ? "text-emerald-400" : "text-red-400"}
        />
        <StatCard
          label="WebP Image Disk Cache"
          value={`${img.used_mb} MB`}
          sub={`${img.cached_files} files / ${img.max_mb} MB cap`}
          accent="text-sky-300"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* TMDB Client Details */}
        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-amber-400" />
            TMDBClient Rate-Limiter & Coalescing
          </div>
          <div className="divide-y divide-white/[0.06] text-sm">
            {[
              ["TMDB Key Configured", tc.tmdb_configured ? "Yes" : "No"],
              ["Token Bucket Cap", `${tc.rate_limit_rps} req/sec`],
              ["Rate-Limiter Waits", `${tc.rate_limit_waits} (${tc.rate_limit_wait_seconds}s total)`],
              ["Singleflight Coalesced", String(tc.coalesced_requests)],
              ["ETag 304 Not Modified Saves", String(tc.etag_304_hits)],
              ["Stale-While-Revalidate Serves", String(tc.db_stale_hits)],
              ["Search 20m LRU Entries", String(tc.search_lru_entries)],
              ["Outbound Image Fetches", String(tc.outbound_image_calls)],
            ].map(([k, v]) => (
              <div key={k} className="flex items-center justify-between py-2.5">
                <span className="text-zinc-400">{k}</span>
                <span className="font-mono-tech font-medium text-zinc-100">{v}</span>
              </div>
            ))}
          </div>
        </div>

        {/* SQLite & WebP Storage */}
        <div className="space-y-6">
          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Database className="h-4 w-4 text-amber-400" />
              SQLite WAL Row Counts
            </div>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              {Object.entries(stats.database_counts).map(([tbl, cnt]) => (
                <div
                  key={tbl}
                  className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2"
                >
                  <span className="font-mono-tech text-zinc-400">{tbl}</span>
                  <span className="font-mono-tech font-bold text-white">{cnt}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
            <div className="flex items-center justify-between text-sm font-semibold text-white">
              <span className="flex items-center gap-2">
                <HardDrive className="h-4 w-4 text-sky-400" />
                Unified Cache Quota (Images + DB)
              </span>
              <span className="font-mono-tech text-xs text-zinc-400">{img.ttl_days}-day max TTL</span>
            </div>
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-white/10">
              <div
                className="h-full bg-amber-400 transition-all"
                style={{ width: `${Math.max(img.used_mb > 0 ? 1 : 0, imgPct)}%` }}
                title={`WebP Images: ${img.used_mb} MB`}
              />
              <div
                className="h-full bg-sky-400 transition-all"
                style={{ width: `${Math.max(cacheDbMb > 0 ? 1 : 0, dbPct)}%` }}
                title={`cache.db: ${cacheDbMb} MB`}
              />
            </div>
            <div className="flex flex-wrap justify-between gap-2 font-mono-tech text-xs text-zinc-400">
              <span>
                {totalUsedMb} MB used ({img.used_mb} MB images · {cacheDbMb} MB DB
                {typeof img.backups_mb === "number" ? ` · ${img.backups_mb} MB backups` : ""})
              </span>
              <span>{img.max_mb} MB max</span>
            </div>
          </div>
        </div>
      </div>

      {tc.daily_telemetry && tc.daily_telemetry.length > 0 && (
        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Daily TMDB Call &amp; 429 Telemetry (UTC)</h2>
            <span className="font-mono-tech text-xs text-zinc-500">Last {tc.daily_telemetry.length} active days</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-2.5">
            {tc.daily_telemetry.map((d) => (
              <div key={d.date} className="rounded-xl border border-white/10 bg-[#090A0F] p-3">
                <div className="font-mono-tech text-[11px] text-zinc-400">{d.date}</div>
                <div className="mt-1 font-mono-tech text-base font-bold text-amber-300">{d.calls} calls</div>
                <div className={`font-mono-tech text-[11px] ${d.throttled_429 > 0 ? "text-rose-400" : "text-zinc-500"}`}>
                  {d.throttled_429} 429s
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function StatCard({
  label,
  value,
  sub,
  accent,
}: {
  label: string;
  value: string;
  sub: string;
  accent: string;
}) {
  return (
    <div className="rounded-2xl border border-white/10 bg-[#11141D] p-4">
      <div className="text-xs font-medium text-zinc-400">{label}</div>
      <div className={`mt-1.5 font-mono-tech text-2xl font-bold ${accent}`}>{value}</div>
      <div className="mt-1 text-[11px] text-zinc-500">{sub}</div>
    </div>
  );
}
