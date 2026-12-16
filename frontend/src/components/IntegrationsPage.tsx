import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Copy, Plus, Radio, Server, Trash2 } from "lucide-react";
import { api, MediaServerToken, ScrobbleEvent, ServerType } from "../api/client";

export function IntegrationsPage() {
  const [tokens, setTokens] = useState<MediaServerToken[]>([]);
  const [events, setEvents] = useState<ScrobbleEvent[]>([]);
  const [serverType, setServerType] = useState<ServerType>("jellyfin");
  const [name, setName] = useState("");
  const [copiedId, setCopiedId] = useState<number | null>(null);

  const load = () => {
    api.integrationTokens().then(setTokens).catch(() => {});
    api.scrobbleEvents().then(setEvents).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const created = await api.createIntegrationToken(serverType, name.trim() || `${serverType} server`);
    setTokens((prev) => [created, ...prev]);
    setName("");
  };

  const copyWebhook = async (tok: MediaServerToken) => {
    const url = `${window.location.origin}${tok.webhook_path}`;
    await navigator.clipboard.writeText(url);
    setCopiedId(tok.id);
    window.setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6 pb-16">
      <div>
        <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
          <Server className="h-6 w-6 text-amber-400" />
          Media Server Scrobble Webhooks
        </h1>
        <p className="mt-1 text-sm text-zinc-400">
          Connect Jellyfin, Plex, or Emby to auto-mark episodes and movies watched and unlock{" "}
          <span className="text-amber-300">In My Media Server</span> badges.
        </p>
      </div>

      {/* Create Webhook Token */}
      <form onSubmit={handleCreate} className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
        <h2 className="text-base font-semibold text-white">Generate Server Webhook URL</h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <select
            value={serverType}
            onChange={(e) => setServerType(e.target.value as ServerType)}
            className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
          >
            <option value="jellyfin">Jellyfin (Webhook Plugin)</option>
            <option value="plex">Plex Media Server (Webhooks)</option>
            <option value="emby">Emby Server (Webhooks)</option>
          </select>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Server label (e.g. Pi 4 Jellyfin)"
            className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
          >
            <Plus className="h-4 w-4" /> Create Webhook Token
          </button>
        </div>
      </form>

      {/* Token List */}
      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-white">Active Webhook Endpoints</h2>
        {tokens.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-8 text-center text-sm text-zinc-400">
            No media server tokens created yet.
          </div>
        ) : (
          tokens.map((tok) => {
            const fullUrl = `${window.location.origin}${tok.webhook_path}`;
            return (
              <div
                key={tok.id}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#11141D] p-4"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-white">{tok.name}</span>
                    <span className="rounded bg-amber-400/20 px-2 py-0.5 font-mono-tech text-[10px] font-bold uppercase text-amber-300">
                      {tok.server_type}
                    </span>
                  </div>
                  <div className="truncate font-mono-tech text-xs text-zinc-400">{fullUrl}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={() => void copyWebhook(tok)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:border-amber-400/40"
                  >
                    {copiedId === tok.id ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                    {copiedId === tok.id ? "Copied" : "Copy URL"}
                  </button>
                  <button
                    onClick={() =>
                      void api.deleteIntegrationToken(tok.id).then(() => setTokens((p) => p.filter((x) => x.id !== tok.id)))
                    }
                    className="rounded-xl border border-red-500/25 bg-red-500/10 p-1.5 text-red-300 hover:bg-red-500/20"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </section>

      {/* Scrobble Events Log */}
      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
          <Radio className="h-4 w-4 text-emerald-400" />
          Recent Scrobble Events
        </h2>
        {events.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/10 bg-[#11141D]/60 p-8 text-center text-sm text-zinc-400">
            No scrobbles received yet. Paste your webhook URL into Jellyfin, Plex, or Emby.
          </div>
        ) : (
          <div className="divide-y divide-white/[0.06] rounded-2xl border border-white/10 bg-[#11141D]">
            {events.map((ev) => (
              <div key={ev.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
                <div className="flex items-center gap-2.5">
                  <span
                    className={`rounded px-2 py-0.5 font-mono-tech text-[10px] font-bold uppercase ${
                      ev.status === "matched"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : ev.status === "ignored"
                          ? "bg-zinc-700/50 text-zinc-300"
                          : "bg-amber-500/20 text-amber-300"
                    }`}
                  >
                    {ev.status}
                  </span>
                  <span className="font-mono-tech uppercase text-zinc-400">{ev.server_type}</span>
                  {ev.tmdb_id && ev.media_type ? (
                    <Link
                      to={`/${ev.media_type}/${ev.tmdb_id}`}
                      className="font-semibold text-white hover:text-amber-300"
                    >
                      {ev.title}
                    </Link>
                  ) : (
                    <span className="font-semibold text-white">{ev.title}</span>
                  )}
                  {ev.season_number !== null && ev.episode_number !== null && (
                    <span className="font-mono-tech text-amber-300">
                      S{String(ev.season_number).padStart(2, "0")}E{String(ev.episode_number).padStart(2, "0")}
                    </span>
                  )}
                </div>
                <span className="font-mono-tech text-[11px] text-zinc-500">
                  {new Date(ev.received_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
