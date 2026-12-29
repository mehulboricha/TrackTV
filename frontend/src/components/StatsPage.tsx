import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BarChart3, Flame, Sparkles } from "lucide-react";
import { api, StatsBreakdownItem, StatsOverviewResponse } from "../api/client";

const YEAR_OPTIONS = [
  { label: "All Time", value: undefined },
  { label: "2026", value: 2026 },
  { label: "2025", value: 2025 },
  { label: "2024", value: 2024 },
];

export function StatsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawYear = Number(searchParams.get("year"));
  const year = YEAR_OPTIONS.some((o) => o.value === rawYear) ? rawYear : undefined;
  const [stats, setStats] = useState<StatsOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const setYear = (next: number | undefined) => {
    const nextParams = new URLSearchParams(searchParams);
    if (next === undefined) {
      nextParams.delete("year");
    } else {
      nextParams.set("year", String(next));
    }
    setSearchParams(nextParams);
  };

  useEffect(() => {
    setLoading(true);
    api
      .statsOverview(year)
      .then(setStats)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [year]);

  if (loading && !stats) {
    return (
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6">
        <div className="h-48 rounded-3xl skeleton-shimmer" />
        <div className="h-64 rounded-2xl skeleton-shimmer" />
      </div>
    );
  }

  if (!stats) return null;
  const w = stats.wrapped;

  return (
    <div className="mx-auto max-w-6xl space-y-6 sm:space-y-8 px-3.5 py-4 sm:px-6 sm:py-8 pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <BarChart3 className="h-6 w-6 text-amber-400" />
            Stats & Yearly Wrapped
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Watch time, activity heatmap, binge velocity, and genre/decade/country analytics.
          </p>
        </div>
        <div className="flex gap-1 rounded-xl border border-white/10 bg-[#11141D] p-1">
          {YEAR_OPTIONS.map((opt) => (
            <button
              key={opt.label}
              onClick={() => setYear(opt.value)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                year === opt.value ? "bg-amber-400 text-zinc-950" : "text-zinc-400 hover:text-white"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Yearly Wrapped Highlight Card */}
      <section className="relative overflow-hidden rounded-3xl border border-amber-400/35 bg-gradient-to-br from-amber-500/15 via-[#11141D] to-sky-500/10 p-7 sm:p-9">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-amber-300">
          <Sparkles className="h-4 w-4" />
          TrackTV {w.year_label} Wrapped
        </div>

        <div className="mt-5 grid grid-cols-2 sm:grid-cols-4 gap-6">
          <div>
            <div className="text-xs text-zinc-400">Total Watch Time</div>
            <div className="mt-1 font-mono-tech text-3xl font-bold text-amber-300">{w.total_hours}h</div>
          </div>
          <div>
            <div className="text-xs text-zinc-400">Episodes Watched</div>
            <div className="mt-1 font-mono-tech text-3xl font-bold text-white">{w.total_episodes}</div>
          </div>
          <div>
            <div className="text-xs text-zinc-400">Movies Completed</div>
            <div className="mt-1 font-mono-tech text-3xl font-bold text-white">{w.total_movies}</div>
          </div>
          <div>
            <div className="text-xs text-zinc-400">Longest Streak</div>
            <div className="mt-1 font-mono-tech text-3xl font-bold text-emerald-300">{w.longest_streak_days}d</div>
          </div>
        </div>

        <div className="mt-6 grid grid-cols-2 sm:grid-cols-4 gap-3 border-t border-white/10 pt-5 text-xs">
          <div className="rounded-xl bg-black/25 p-3">
            <div className="text-zinc-400">Top Binged Show</div>
            <div className="mt-1 font-semibold text-white truncate">
              {w.top_binged_show ? `${w.top_binged_show} (${w.top_binged_episodes} eps)` : "—"}
            </div>
          </div>
          <div className="rounded-xl bg-black/25 p-3">
            <div className="text-zinc-400">Top Genre & Mood</div>
            <div className="mt-1 font-semibold text-white truncate">
              {[w.top_genre, w.top_reaction].filter(Boolean).join(" · ") || "—"}
            </div>
          </div>
          <div className="rounded-xl bg-black/25 p-3">
            <div className="text-zinc-400">Binge Velocity</div>
            <div className="mt-1 font-mono-tech font-semibold text-amber-300">
              {w.binge_velocity_eps_per_week} eps/week
            </div>
          </div>
          <div className="rounded-xl bg-black/25 p-3">
            <div className="text-zinc-400">Completion vs. Drop</div>
            <div className="mt-1 font-mono-tech font-semibold text-white">
              <span className="text-emerald-300">{w.completion_rate_percent}%</span> /{" "}
              <span className="text-rose-300">{w.drop_rate_percent}%</span>
            </div>
          </div>
        </div>
      </section>

      {/* Activity Heatmap */}
      <section className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Flame className="h-4 w-4 text-amber-400" />
            Watch Activity Heatmap
          </h2>
          <span className="text-xs text-zinc-400">{stats.heatmap.length} days</span>
        </div>
        <div className="overflow-x-auto pb-1">
          <div className="grid grid-flow-col grid-rows-7 gap-1 w-max">
            {stats.heatmap.map((d) => {
              const cls =
                d.count === 0
                  ? "bg-white/[0.05]"
                  : d.count === 1
                    ? "bg-amber-500/35"
                    : d.count <= 3
                      ? "bg-amber-400/65"
                      : "bg-amber-400";
              return (
                <div
                  key={d.date}
                  title={`${d.date}: ${d.count} watched`}
                  className={`h-3 w-3 rounded-[3px] ${cls}`}
                />
              );
            })}
          </div>
        </div>
      </section>

      {/* Breakdown Grids */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        <BreakdownCard title="Top Genres" items={stats.genres} />
        <BreakdownCard title="Release Decades" items={stats.decades} />
        <BreakdownCard title="Origin Countries" items={stats.countries} />
        <BreakdownCard title="Mood Reactions" items={stats.reactions} />
        <BreakdownCard title="Rating Distribution" items={stats.ratings} />
        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white">Library Statuses</h3>
          {Object.keys(stats.status_counts).length === 0 ? (
            <p className="text-xs text-zinc-500">No library entries yet.</p>
          ) : (
            <div className="space-y-2">
              {Object.entries(stats.status_counts).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between text-xs">
                  <span className="text-zinc-300">{k}</span>
                  <span className="font-mono-tech font-bold text-amber-300">{v}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function BreakdownCard({ title, items }: { title: string; items: StatsBreakdownItem[] }) {
  const max = Math.max(1, ...items.map((i) => i.count));
  return (
    <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
      <h3 className="text-sm font-semibold text-white">{title}</h3>
      {items.length === 0 ? (
        <p className="text-xs text-zinc-500">No data recorded yet.</p>
      ) : (
        <div className="space-y-2.5">
          {items.slice(0, 6).map((item) => (
            <div key={item.label} className="space-y-1">
              <div className="flex justify-between text-xs">
                <span className="text-zinc-300 truncate">{item.label}</span>
                <span className="font-mono-tech text-zinc-400">{item.count}</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                <div
                  className="h-full rounded-full bg-amber-400"
                  style={{ width: `${Math.round((item.count / max) * 100)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
