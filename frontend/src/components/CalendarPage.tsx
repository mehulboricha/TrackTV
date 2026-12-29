import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Bell,
  Calendar as CalendarIcon,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Plus,
  Send,
  Timer,
  Trash2,
} from "lucide-react";
import {
  api,
  CalendarEvent,
  CalendarResponse,
  NotificationChannel,
  WebhookProvider,
} from "../api/client";

function parseMonthParam(raw: string | null): Date {
  if (raw && /^\d{4}-\d{2}$/.test(raw)) {
    const [y, m] = raw.split("-").map(Number);
    if (m >= 1 && m <= 12) return new Date(y, m - 1, 1);
  }
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), 1);
}

export function CalendarPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const monthParam = searchParams.get("month");
  const cursor = useMemo(() => parseMonthParam(monthParam), [monthParam]);
  const [cal, setCal] = useState<CalendarResponse | null>(null);

  const setCursor = (next: Date) => {
    const nextParams = new URLSearchParams(searchParams);
    const now = new Date();
    if (next.getFullYear() === now.getFullYear() && next.getMonth() === now.getMonth()) {
      nextParams.delete("month");
    } else {
      nextParams.set("month", `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}`);
    }
    setSearchParams(nextParams);
  };
  const [icsPath, setIcsPath] = useState<string>("");
  const [copied, setCopied] = useState(false);

  const [channels, setChannels] = useState<NotificationChannel[]>([]);
  const [provider, setProvider] = useState<WebhookProvider>("ntfy");
  const [chName, setChName] = useState("");
  const [chServer, setChServer] = useState("https://ntfy.sh");
  const [chTopic, setChTopic] = useState("");
  const [chWebhookUrl, setChWebhookUrl] = useState("");
  const [chBotToken, setChBotToken] = useState("");
  const [chChatId, setChChatId] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  const notify = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2600);
  };

  useEffect(() => {
    const start = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
    const end = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0);
    const fmt = (d: Date) =>
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

    api.calendar(fmt(start), fmt(end)).then(setCal).catch(() => {});
  }, [cursor]);

  useEffect(() => {
    api.calendarToken().then((t) => setIcsPath(t.feed_path)).catch(() => {});
    api.notificationChannels().then(setChannels).catch(() => {});
  }, []);

  const fullIcsUrl = icsPath ? `${window.location.origin}${icsPath}` : "";

  const copyIcs = async () => {
    if (!fullIcsUrl) return;
    await navigator.clipboard.writeText(fullIcsUrl);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  const handleAddChannel = async (e: FormEvent) => {
    e.preventDefault();
    let config: Record<string, unknown> = {};
    if (provider === "ntfy") {
      config = { server_url: chServer, topic: chTopic };
    } else if (provider === "telegram") {
      config = { bot_token: chBotToken, chat_id: chChatId };
    } else {
      config = { webhook_url: chWebhookUrl };
    }
    const created = await api.createNotificationChannel({
      provider,
      name: chName.trim() || `${provider} alert`,
      config,
      notify_episodes: true,
      notify_status_changes: true,
    });
    setChannels((prev) => [created, ...prev]);
    setChName("");
    setChTopic("");
    setChWebhookUrl("");
    notify("Webhook channel added");
  };

  const handleTest = async (id: number) => {
    try {
      await api.testNotificationChannel(id);
      notify("Test notification delivered!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Delivery failed");
    }
  };

  const eventsByDate = new Map<string, CalendarEvent[]>();
  for (const ev of cal?.events ?? []) {
    const arr = eventsByDate.get(ev.date) ?? [];
    arr.push(ev);
    eventsByDate.set(ev.date, arr);
  }

  const year = cursor.getFullYear();
  const month = cursor.getMonth();
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const monthLabel = cursor.toLocaleDateString(undefined, { month: "long", year: "numeric" });

  return (
    <div className="mx-auto max-w-7xl space-y-6 sm:space-y-8 px-3.5 py-4 sm:px-6 sm:py-8 pb-16">
      {toast && (
        <div className="fixed bottom-24 left-4 right-4 sm:left-auto sm:right-6 sm:bottom-6 z-50 flex items-center gap-2 rounded-xl border border-amber-400/40 bg-[#11141D]/95 px-4 py-2.5 text-sm font-medium text-amber-200 shadow-2xl">
          <Check className="h-4 w-4 text-amber-400" />
          {toast}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <CalendarIcon className="h-6 w-6 text-amber-400" />
            Release Calendar & Alerts
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Local timezone ({cal?.timezone ?? "Asia/Kolkata"}) episode airings, movie premieres, `.ics` feed, and
            webhooks.
          </p>
        </div>
      </div>

      {/* Next Airing Countdown Strip */}
      {cal && cal.upcoming_countdown.length > 0 && (
        <section className="space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-amber-300">
            <Timer className="h-4 w-4" /> Next Airing Countdown
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {cal.upcoming_countdown.slice(0, 4).map((ev, i) => (
              <Link
                key={i}
                to={`/${ev.event_type === "episode" ? "tv" : "movie"}/${ev.tmdb_id}`}
                className="flex items-center justify-between gap-3 rounded-2xl border border-amber-400/25 bg-[#11141D] p-3.5 transition hover:border-amber-400/60"
              >
                <div className="min-w-0">
                  <div className="truncate text-sm font-bold text-white">{ev.title}</div>
                  <div className="mt-0.5 truncate font-mono-tech text-xs text-zinc-400">
                    {ev.event_type === "episode"
                      ? `S${String(ev.season_number).padStart(2, "0")}E${String(ev.episode_number).padStart(2, "0")}`
                      : "Movie Premiere"}
                    {" · "}
                    {ev.date}
                  </div>
                </div>
                <span className="shrink-0 rounded-xl bg-amber-400/20 px-2.5 py-1 font-mono-tech text-xs font-bold text-amber-300">
                  {ev.days_until === 0 ? "TODAY" : `${ev.days_until}d`}
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {/* Monthly Calendar Grid */}
      <section className="rounded-2xl border border-white/10 bg-[#11141D] p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold text-white">{monthLabel}</h2>
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setCursor(new Date(year, month - 1, 1))}
              className="rounded-lg border border-white/10 p-1.5 text-zinc-300 hover:bg-white/10"
              aria-label="Previous month"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              onClick={() => {
                const d = new Date();
                setCursor(new Date(d.getFullYear(), d.getMonth(), 1));
              }}
              className="rounded-lg border border-white/10 px-3 py-1 text-xs font-medium text-zinc-300 hover:bg-white/10"
            >
              Today
            </button>
            <button
              onClick={() => setCursor(new Date(year, month + 1, 1))}
              className="rounded-lg border border-white/10 p-1.5 text-zinc-300 hover:bg-white/10"
              aria-label="Next month"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-7 gap-2 text-center text-[11px] font-semibold uppercase text-zinc-500 pb-2">
          {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => (
            <div key={d}>{d}</div>
          ))}
        </div>

        <div className="grid grid-cols-7 gap-2">
          {Array.from({ length: firstWeekday }).map((_, i) => (
            <div key={`pad-${i}`} className="min-h-24 rounded-xl bg-white/[0.01]" />
          ))}
          {Array.from({ length: daysInMonth }).map((_, idx) => {
            const day = idx + 1;
            const dIso = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
            const dayEvents = eventsByDate.get(dIso) ?? [];
            return (
              <div
                key={dIso}
                className="min-h-24 rounded-xl border border-white/[0.06] bg-[#090A0F]/60 p-1.5 text-left"
              >
                <div className="font-mono-tech text-[11px] text-zinc-400">{day}</div>
                <div className="mt-1 space-y-1">
                  {dayEvents.slice(0, 3).map((ev, eIdx) => (
                    <Link
                      key={eIdx}
                      to={`/${ev.event_type === "episode" ? "tv" : "movie"}/${ev.tmdb_id}`}
                      className="block truncate rounded bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-200 hover:bg-amber-400/30"
                      title={`${ev.title}${ev.episode_name ? ` - ${ev.episode_name}` : ""}`}
                    >
                      {ev.event_type === "episode"
                        ? `${ev.title} S${ev.season_number}E${ev.episode_number}`
                        : ev.title}
                    </Link>
                  ))}
                  {dayEvents.length > 3 && (
                    <div className="text-[10px] text-zinc-500">+{dayEvents.length - 3} more</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Personal .ics Feed + Webhooks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">Personal `.ics` Calendar Feed</h2>
          <p className="text-xs text-zinc-400">
            Subscribe in Apple Calendar, Google Calendar, or Thunderbird for automatic upcoming episode updates.
          </p>
          <div className="flex items-center gap-2">
            <input
              type="text"
              readOnly
              value={fullIcsUrl}
              className="flex-1 rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 font-mono-tech text-xs text-zinc-300"
            />
            <button
              onClick={() => void copyIcs()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <button
            onClick={() => void api.calendarToken(true).then((t) => setIcsPath(t.feed_path))}
            className="text-xs text-zinc-500 hover:text-amber-300"
          >
            Rotate private token
          </button>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
          <div className="flex items-center gap-2 text-base font-semibold text-white">
            <Bell className="h-4 w-4 text-amber-400" />
            Webhook Release & Status Alerts
          </div>

          <form onSubmit={handleAddChannel} className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value as WebhookProvider)}
                className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
              >
                <option value="ntfy">ntfy</option>
                <option value="telegram">Telegram Bot</option>
                <option value="discord">Discord Webhook</option>
                <option value="home_assistant">Home Assistant</option>
              </select>
              <input
                type="text"
                value={chName}
                onChange={(e) => setChName(e.target.value)}
                placeholder="Label (e.g. Living Room)"
                className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
              />
            </div>

            {provider === "ntfy" ? (
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="url"
                  required
                  value={chServer}
                  onChange={(e) => setChServer(e.target.value)}
                  placeholder="https://ntfy.sh"
                  className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
                />
                <input
                  type="text"
                  required
                  value={chTopic}
                  onChange={(e) => setChTopic(e.target.value)}
                  placeholder="Topic name"
                  className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
                />
              </div>
            ) : provider === "telegram" ? (
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  required
                  value={chBotToken}
                  onChange={(e) => setChBotToken(e.target.value)}
                  placeholder="Bot Token"
                  className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
                />
                <input
                  type="text"
                  required
                  value={chChatId}
                  onChange={(e) => setChChatId(e.target.value)}
                  placeholder="Chat ID"
                  className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
                />
              </div>
            ) : (
              <input
                type="url"
                required
                value={chWebhookUrl}
                onChange={(e) => setChWebhookUrl(e.target.value)}
                placeholder="Webhook URL"
                className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs text-white"
              />
            )}

            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              <Plus className="h-3.5 w-3.5" /> Add Webhook
            </button>
          </form>

          {channels.length > 0 && (
            <div className="space-y-2 border-t border-white/10 pt-3">
              {channels.map((ch) => (
                <div
                  key={ch.id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-[#090A0F]/60 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-semibold text-white">{ch.name}</span>
                    <span className="ml-2 rounded bg-white/10 px-1.5 py-0.5 font-mono-tech text-[10px] uppercase text-zinc-300">
                      {ch.provider}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => void handleTest(ch.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/10 px-2.5 py-1 text-[11px] text-amber-300 hover:bg-white/10"
                    >
                      <Send className="h-3 w-3" /> Test
                    </button>
                    <button
                      onClick={() =>
                        void api
                          .deleteNotificationChannel(ch.id)
                          .then(() => setChannels((p) => p.filter((x) => x.id !== ch.id)))
                      }
                      className="rounded p-1 text-zinc-500 hover:text-red-300"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
