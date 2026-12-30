import { FormEvent, useEffect, useState } from "react";
import { Calendar, Check, Copy, Database, Download, Lock, ShieldCheck, Trash2, User as UserIcon } from "lucide-react";
import { api, CertStatus, UserProfile } from "../api/client";
import { clearAllClientCache, getBrowserStorageStats } from "../api/cache";

const AVATAR_COLORS = ["#F59E0B", "#38BDF8", "#A78BFA", "#34D399", "#FB7185", "#F97316"];
const COUNTRIES = ["IN", "US", "GB", "CA", "AU", "DE", "JP"];

interface ProfilePageProps {
  user: UserProfile;
  onUpdated: (u: UserProfile) => void;
}

export function ProfilePage({ user, onUpdated }: ProfilePageProps) {
  const [displayName, setDisplayName] = useState(user.display_name);
  const [avatarColor, setAvatarColor] = useState(user.avatar_color);
  const [preferredCountry, setPreferredCountry] = useState(user.preferred_country);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [certInfo, setCertInfo] = useState<CertStatus | null>(null);
  const [icsPath, setIcsPath] = useState<string | null>(null);
  const [icsCopied, setIcsCopied] = useState(false);
  const [storageStats, setStorageStats] = useState<{
    persisted: boolean;
    usageBytes: number;
    quotaBytes: number;
    idbEntries: number;
  } | null>(null);
  const [clearingCache, setClearingCache] = useState(false);

  const refreshStorageStats = () => {
    getBrowserStorageStats().then(setStorageStats).catch(() => {});
  };

  useEffect(() => {
    api.certInfo().then(setCertInfo).catch(() => {});
    api.calendarToken(false).then((res) => setIcsPath(res.feed_path)).catch(() => {});
    refreshStorageStats();
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const updated = await api.updateMe({
        display_name: displayName.trim(),
        avatar_color: avatarColor,
        preferred_country: preferredCountry,
        current_password: currentPassword || undefined,
        new_password: newPassword || undefined,
      });
      onUpdated(updated);
      setCurrentPassword("");
      setNewPassword("");
      setSavedMsg("Profile and security settings updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6 px-4 py-8 sm:px-6 pb-16">
      <div className="flex items-center gap-4">
        <div
          className="flex h-14 w-14 items-center justify-center rounded-2xl text-lg font-bold text-zinc-950"
          style={{ backgroundColor: avatarColor }}
        >
          {displayName.slice(0, 2).toUpperCase()}
        </div>
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-white">
            <UserIcon className="h-5 w-5 text-amber-400" />
            Profile & Security
          </h1>
          <p className="font-mono-tech text-xs text-zinc-400">
            @{user.username} · {user.role.toUpperCase()}
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5 rounded-2xl border border-white/10 bg-[#11141D] p-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs text-zinc-400">Display Name</label>
            <input
              type="text"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-zinc-400">Default OTT Country</label>
            <select
              value={preferredCountry}
              onChange={(e) => setPreferredCountry(e.target.value)}
              className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
            >
              {COUNTRIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs text-zinc-400">Avatar Color:</span>
          {AVATAR_COLORS.map((hex) => (
            <button
              key={hex}
              type="button"
              onClick={() => setAvatarColor(hex)}
              className={`h-6 w-6 rounded-full ${
                avatarColor === hex ? "ring-2 ring-white ring-offset-2 ring-offset-[#11141D]" : "opacity-70"
              }`}
              style={{ backgroundColor: hex }}
            />
          ))}
        </div>

        <div className="border-t border-white/10 pt-4 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Lock className="h-4 w-4 text-amber-400" />
            Change Password
          </div>

          {user.has_password && (
            <div>
              <label className="block text-xs text-zinc-400">Current Password (required to change password)</label>
              <input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
              />
            </div>
          )}

          <div>
            <label className="block text-xs text-zinc-400">New Password (min 4 chars)</label>
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Leave blank to keep"
              className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
            />
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            {error}
          </div>
        )}
        {savedMsg && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
            <Check className="h-4 w-4" />
            {savedMsg}
          </div>
        )}

        <div className="flex items-center justify-between pt-1">
          <span className="flex items-center gap-1.5 text-xs text-zinc-500">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            Scrypt-hashed local credentials
          </span>
          <button
            type="submit"
            disabled={saving}
            className="rounded-xl bg-amber-400 px-5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-60"
          >
            {saving ? "Saving..." : "Save Profile"}
          </button>
        </div>
      </form>

      {/* Personal .ics Calendar Feed Shortcut */}
      {icsPath && (
        <div className="rounded-2xl border border-white/10 bg-[#11141D] p-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Calendar className="h-4 w-4 text-amber-400" />
                Personal Calendar Feed (.ics)
              </h2>
              <p className="mt-0.5 text-xs text-zinc-400">
                Subscribe in Apple Calendar, Google Calendar, or Outlook for upcoming episodes and releases.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                const fullUrl = `${window.location.origin}${icsPath}`;
                void navigator.clipboard?.writeText(fullUrl).then(() => {
                  setIcsCopied(true);
                  window.setTimeout(() => setIcsCopied(false), 2000);
                });
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
            >
              {icsCopied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {icsCopied ? "Copied URL" : "Copy .ics URL"}
            </button>
          </div>
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] px-3.5 py-2 text-[11px] text-zinc-400">
            <code className="font-mono-tech break-all text-zinc-300">
              {typeof window !== "undefined" ? `${window.location.origin}${icsPath}` : icsPath}
            </code>
          </div>
        </div>
      )}

      {/* Install & Trust HTTPS Certificate (All Users) */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              Install &amp; Trust HTTPS Certificate
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Trust the TrackTV Local Root CA once per device to unlock installable PWA, offline caching, and zero browser warnings on port{" "}
              <span className="font-mono-tech text-amber-300">{certInfo?.https_port ?? 4568}</span>.
            </p>
          </div>
          {certInfo?.ca_exists ? (
            <div className="flex flex-wrap gap-2">
              <a
                href="/api/certs/ca.crt"
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-300"
              >
                <Download className="h-3.5 w-3.5" />
                Download Root CA (.crt)
              </a>
              <a
                href="/api/certs/tracktv-ca.mobileconfig"
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3.5 py-2 text-xs font-semibold text-zinc-200 hover:border-amber-400/40"
              >
                <Download className="h-3.5 w-3.5" />
                Apple Profile (.mobileconfig)
              </a>
            </div>
          ) : (
            <span className="rounded-xl border border-white/10 px-3 py-1.5 text-xs text-zinc-400">
              Not generated yet (ask an Admin)
            </span>
          )}
        </div>

        {certInfo?.ca_fingerprint_sha256 && (
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] px-3.5 py-2 text-[11px] text-zinc-400">
            <span className="text-zinc-500">Root CA SHA-256: </span>
            <code className="font-mono-tech break-all text-emerald-300">{certInfo.ca_fingerprint_sha256}</code>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 text-xs text-zinc-400 sm:grid-cols-2">
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
            <div className="font-semibold text-zinc-200">iOS / iPadOS</div>
            <p className="mt-1">
              Download <code className="font-mono-tech text-zinc-300">.mobileconfig</code> → Settings → Profile Downloaded → Install →{" "}
              <strong className="text-zinc-200">General → About → Certificate Trust Settings</strong> → Enable full trust.
            </p>
          </div>
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
            <div className="font-semibold text-zinc-200">macOS</div>
            <p className="mt-1">
              Double-click <code className="font-mono-tech text-zinc-300">tracktv-ca.crt</code> → Keychain Access (System) → Get Info → Trust →{" "}
              <strong className="text-zinc-200">Always Trust</strong>.
            </p>
          </div>
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
            <div className="font-semibold text-zinc-200">Android</div>
            <p className="mt-1">
              Settings → Security → Encryption &amp; credentials → Install a certificate → <strong className="text-zinc-200">CA certificate</strong> → select <code className="font-mono-tech text-zinc-300">tracktv-ca.crt</code>.
            </p>
          </div>
          <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
            <div className="font-semibold text-zinc-200">Windows / Linux &amp; Firefox</div>
            <p className="mt-1">
              Windows: <code className="font-mono-tech text-zinc-300">certmgr.msc</code> → Trusted Root Certification Authorities. Firefox: Settings → Privacy &amp; Security → View Certificates → Authorities → Import.
            </p>
          </div>
        </div>
      </div>

      {/* Browser Persistent Storage & Local Cache */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Database className="h-4 w-4 text-sky-400" />
              Browser Persistent Storage &amp; Local Cache
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              HTTPS enables durable IndexedDB + Service Worker poster caching (up to 2,500 images) across app updates.
            </p>
          </div>
          <button
            type="button"
            disabled={clearingCache}
            onClick={() => {
              setClearingCache(true);
              void clearAllClientCache()
                .then(() => {
                  if (typeof caches !== "undefined") {
                    return caches.delete("tracktv-images-v1").catch(() => false);
                  }
                  return false;
                })
                .finally(() => {
                  setClearingCache(false);
                  refreshStorageStats();
                });
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2 text-xs font-medium text-zinc-300 hover:border-red-500/40 hover:text-red-300 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {clearingCache ? "Clearing..." : "Clear Local Browser Cache"}
          </button>
        </div>

        {storageStats && (
          <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
              <div className="text-zinc-500">Persistence Status</div>
              <div className={`mt-1 font-semibold ${storageStats.persisted ? "text-emerald-400" : "text-amber-300"}`}>
                {storageStats.persisted ? "Granted (Durable)" : "Best-Effort"}
              </div>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
              <div className="text-zinc-500">Browser Storage Used</div>
              <div className="mt-1 font-mono-tech font-semibold text-zinc-200">
                {(storageStats.usageBytes / (1024 * 1024)).toFixed(1)} MB
                {storageStats.quotaBytes > 0 ? ` / ${(storageStats.quotaBytes / (1024 * 1024 * 1024)).toFixed(1)} GB` : ""}
              </div>
            </div>
            <div className="rounded-xl border border-white/[0.06] bg-[#090A0F] p-3">
              <div className="text-zinc-500">Cached API Responses</div>
              <div className="mt-1 font-mono-tech font-semibold text-zinc-200">
                {storageStats.idbEntries} entries
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
