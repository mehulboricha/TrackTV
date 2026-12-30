import { FormEvent, useEffect, useState } from "react";
import { useScrollLock, useVisualViewportMaxHeight } from "../hooks/useScrollLock";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Archive,
  Check,
  Database,
  Download,
  Edit3,
  ExternalLink,
  Eye,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
  UserX,
  X,
} from "lucide-react";
import {
  AdminUserSummary,
  api,
  BackupFileSummary,
  CertStatus,
  SyncStatusResponse,
  UserProfile,
} from "../api/client";

const AVATAR_COLORS = ["#F59E0B", "#38BDF8", "#A78BFA", "#34D399", "#FB7185", "#F97316"];
const COUNTRIES = ["IN", "US", "GB", "CA", "AU", "DE", "JP"];

interface AdminPageProps {
  currentUser: UserProfile;
  onUserUpdated: (u: UserProfile) => void;
  onImpersonated: (u: UserProfile) => void;
}

export function AdminPage({ currentUser, onUserUpdated, onImpersonated }: AdminPageProps) {
  const navigate = useNavigate();
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null);
  const [debugMode, setDebugMode] = useState<boolean>(currentUser.debug_mode);
  const [savingDebug, setSavingDebug] = useState(false);
  const [syncingImdb, setSyncingImdb] = useState(false);
  const [syncingTv, setSyncingTv] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // HTTPS & Certificates
  const [certStatus, setCertStatus] = useState<CertStatus | null>(null);
  const [sanInput, setSanInput] = useState(() => window.location.hostname || "tracktv.local");
  const [generatingCert, setGeneratingCert] = useState(false);
  const [httpsOnly, setHttpsOnly] = useState(false);
  const [savingHttpsOnly, setSavingHttpsOnly] = useState(false);

  // Rolling Backups
  const [backups, setBackups] = useState<BackupFileSummary[]>([]);
  const [backupsEnabled, setBackupsEnabled] = useState<boolean>(true);
  const [savingBackupsToggle, setSavingBackupsToggle] = useState(false);
  const [backingUp, setBackingUp] = useState(false);
  const [restoringFile, setRestoringFile] = useState<string | null>(null);
  const [deletingFile, setDeletingFile] = useState<string | null>(null);

  // Cache & Retention Controls
  const [cacheMaxMb, setCacheMaxMb] = useState<number>(4096);
  const [metadataTtlDays, setMetadataTtlDays] = useState<number>(175);
  const [watchProvidersTtlDays, setWatchProvidersTtlDays] = useState<number>(14);
  const [imageCacheTtlDays, setImageCacheTtlDays] = useState<number>(175);
  const [backupRetentionCount, setBackupRetentionCount] = useState<number>(14);
  const [tmdbRateLimitRps, setTmdbRateLimitRps] = useState<number>(10);
  const [tmdbConfigured, setTmdbConfigured] = useState<boolean>(false);
  const [tmdbKeySource, setTmdbKeySource] = useState<"ui" | "env" | "none">("none");
  const [tmdbKeyHint, setTmdbKeyHint] = useState<string | null>(null);
  const [tmdbKeyInput, setTmdbKeyInput] = useState<string>("");
  const [savingTmdbKey, setSavingTmdbKey] = useState<boolean>(false);
  const [testingTmdbKey, setTestingTmdbKey] = useState<boolean>(false);
  const [savingCacheSettings, setSavingCacheSettings] = useState(false);
  const [runningGc, setRunningGc] = useState(false);

  // Create User form
  const [showCreate, setShowCreate] = useState(false);
  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"member" | "admin">("member");
  const [newColor, setNewColor] = useState("#38BDF8");
  const [newCountry, setNewCountry] = useState("IN");
  const [creating, setCreating] = useState(false);

  // Edit User modal
  const [editing, setEditing] = useState<AdminUserSummary | null>(null);

  useScrollLock(Boolean(editing));
  const vpMaxHeight = useVisualViewportMaxHeight(Boolean(editing));
  const [editUsername, setEditUsername] = useState("");
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editRole, setEditRole] = useState<"member" | "admin">("member");
  const [editCountry, setEditCountry] = useState("IN");
  const [editColor, setEditColor] = useState("#38BDF8");
  const [editPassword, setEditPassword] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const notify = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2800);
  };

  const loadUsers = () => {
    setLoading(true);
    setError(null);
    api
      .adminUsers()
      .then(setUsers)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load users"))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadUsers();
    api.syncStatus().then(setSyncStatus).catch(() => {});
    api
      .adminSettings()
      .then((s) => {
        setDebugMode(s.debug_mode);
        setBackupsEnabled(s.backups_enabled);
        setHttpsOnly(s.https_only);
        setCacheMaxMb(s.cache_max_mb);
        setMetadataTtlDays(s.metadata_ttl_days);
        setWatchProvidersTtlDays(s.watch_providers_ttl_days);
        setImageCacheTtlDays(s.image_cache_ttl_days);
        setBackupRetentionCount(s.backup_retention_count);
        setTmdbRateLimitRps(s.tmdb_rate_limit_rps);
        setTmdbConfigured(s.tmdb_configured);
        setTmdbKeySource(s.tmdb_key_source);
        setTmdbKeyHint(s.tmdb_key_hint);
      })
      .catch(() => {});
    api
      .certStatus()
      .then((cs) => {
        setCertStatus(cs);
        if (cs.sans.length > 0) setSanInput(cs.sans.join(", "));
      })
      .catch(() => {});
    api.rollingBackups().then(setBackups).catch(() => {});
  }, []);

  const toggleDebugMode = async () => {
    if (savingDebug) return;
    setSavingDebug(true);
    try {
      const next = !debugMode;
      const res = await api.adminUpdateSettings({ debug_mode: next });
      setDebugMode(res.debug_mode);
      onUserUpdated({ ...currentUser, debug_mode: res.debug_mode });
      notify(res.debug_mode ? "Admin Debug Mode enabled" : "Admin Debug Mode disabled");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update debug setting");
    } finally {
      setSavingDebug(false);
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreating(true);
    try {
      const created = await api.adminCreateUser({
        username: newUsername.trim(),
        display_name: newDisplayName.trim(),
        password: newPassword,
        role: newRole,
        avatar_color: newColor,
        preferred_country: newCountry,
        spoiler_shield: true,
      });
      setUsers((prev) => [...prev, created]);
      setNewUsername("");
      setNewDisplayName("");
      setNewPassword("");
      setShowCreate(false);
      notify(`Created user @${created.username}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    } finally {
      setCreating(false);
    }
  };

  const openEdit = (u: AdminUserSummary) => {
    setEditing(u);
    setEditUsername(u.username);
    setEditDisplayName(u.display_name);
    setEditRole(u.role);
    setEditCountry(u.preferred_country);
    setEditColor(u.avatar_color);
    setEditPassword("");
    setError(null);
  };

  const handleSaveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSavingEdit(true);
    setError(null);
    try {
      const updated = await api.adminUpdateUser(editing.id, {
        username: editUsername.trim() || undefined,
        display_name: editDisplayName.trim(),
        role: editRole,
        preferred_country: editCountry,
        avatar_color: editColor,
        password: editPassword || undefined,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      if (updated.id === currentUser.id) {
        onUserUpdated({
          ...currentUser,
          username: updated.username,
          display_name: updated.display_name,
          role: updated.role,
          preferred_country: updated.preferred_country,
          avatar_color: updated.avatar_color,
        });
      }
      setEditing(null);
      notify(`Updated @${updated.username}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setSavingEdit(false);
    }
  };

  const toggleActive = async (u: AdminUserSummary) => {
    setError(null);
    try {
      const updated = await api.adminUpdateUser(u.id, { is_active: !u.is_active });
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      notify(updated.is_active ? `Reactivated @${updated.username}` : `Suspended @${updated.username}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed");
    }
  };

  const handleDelete = async (u: AdminUserSummary) => {
    if (!window.confirm(`Permanently delete @${u.username} and all their library data?`)) return;
    setError(null);
    try {
      await api.adminDeleteUser(u.id);
      setUsers((prev) => prev.filter((x) => x.id !== u.id));
      notify(`Deleted @${u.username}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const handleImpersonate = async (u: AdminUserSummary) => {
    setError(null);
    try {
      const res = await api.adminImpersonate(u.id);
      onImpersonated(res.user);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impersonation failed");
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6 pb-16">
      {toast && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2 rounded-xl border border-amber-400/40 bg-[#11141D]/95 px-4 py-2.5 text-sm font-medium text-amber-200 shadow-2xl">
          <Check className="h-4 w-4 text-amber-400" />
          {toast}
        </div>
      )}

      {currentUser.using_default_password && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
          <div className="flex items-center gap-3">
            <ShieldAlert className="h-5 w-5 shrink-0 text-amber-400" />
            <div>
              <p className="font-semibold">Default Admin Password Active</p>
              <p className="text-xs text-amber-200/80">
                You are still using the default <code className="font-mono-tech">tracktv</code> password. Update it in
                your profile security settings.
              </p>
            </div>
          </div>
          <Link
            to="/profile"
            className="rounded-xl bg-amber-400 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
          >
            Change Password
          </Link>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold text-white">
            <Users className="h-6 w-6 text-amber-400" />
            Household & Admin Controls
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Create household profiles, assign admin roles, reset passwords/PINs, or suspend access.
          </p>
        </div>
        <button
          onClick={() => {
            setShowCreate((s) => !s);
            setError(null);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-amber-300"
        >
          <UserPlus className="h-4 w-4" />
          {showCreate ? "Close Form" : "Add User"}
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-red-500/35 bg-red-500/10 px-4 py-3 text-sm text-red-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {/* Create User Form */}
      {showCreate && (
        <form
          onSubmit={handleCreate}
          className="rounded-2xl border border-amber-400/30 bg-[#11141D] p-6 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Plus className="h-4 w-4 text-amber-400" />
              New Household Account
            </h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-zinc-400">Username *</label>
              <input
                type="text"
                required
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder="e.g. alex"
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs text-zinc-400">Display Name *</label>
              <input
                type="text"
                required
                value={newDisplayName}
                onChange={(e) => setNewDisplayName(e.target.value)}
                placeholder="e.g. Alex"
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs text-zinc-400">Role</label>
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as "member" | "admin")}
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              >
                <option value="member">Member (Standard)</option>
                <option value="admin">Admin (Full Controls)</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-zinc-400">Password (min 4 chars)</label>
              <input
                type="password"
                required
                minLength={4}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Password"
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs text-zinc-400">Default OTT Country</label>
              <select
                value={newCountry}
                onChange={(e) => setNewCountry(e.target.value)}
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              >
                {COUNTRIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 pt-2">
            <div className="flex items-center gap-2">
              <span className="text-xs text-zinc-400">Avatar Color:</span>
              {AVATAR_COLORS.map((hex) => (
                <button
                  key={hex}
                  type="button"
                  onClick={() => setNewColor(hex)}
                  className={`h-6 w-6 rounded-full transition ${
                    newColor === hex ? "ring-2 ring-white ring-offset-2 ring-offset-[#11141D]" : "opacity-70"
                  }`}
                  style={{ backgroundColor: hex }}
                  aria-label={`Color ${hex}`}
                />
              ))}
            </div>
            <button
              type="submit"
              disabled={creating}
              className="rounded-xl bg-amber-400 px-5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-60"
            >
              {creating ? "Creating..." : "Create User"}
            </button>
          </div>
        </form>
      )}

      {/* Background Sync Controls (IMDb Bulk + Daily TV Changes) */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Database className="h-4 w-4 text-amber-400" />
              Nightly Metadata & IMDb Bulk Sync
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              IMDb indexed rows:{" "}
              <span className="font-mono-tech text-amber-300">
                {syncStatus ? syncStatus.imdb_ratings_count.toLocaleString() : "—"}
              </span>
              {syncStatus?.imdb_last_sync?.last_run_at && (
                <span> · Last IMDb sync: {new Date(syncStatus.imdb_last_sync.last_run_at).toLocaleString()}</span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={savingDebug}
              onClick={() => void toggleDebugMode()}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                debugMode
                  ? "border-sky-400/50 bg-sky-400/15 text-sky-200"
                  : "border-white/15 bg-white/[0.04] text-zinc-300 hover:border-amber-400/50"
              }`}
              title="Show cache hit / FTS5 / SWR telemetry badges while browsing (admin only)"
            >
              <Database className="h-3.5 w-3.5" />
              Debug Badges: {debugMode ? "ON" : "OFF"}
            </button>
            <button
              disabled={syncingImdb}
              onClick={async () => {
                setSyncingImdb(true);
                try {
                  await api.triggerImdbSync();
                  notify("IMDb bulk sync started in background");
                } finally {
                  setSyncingImdb(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingImdb ? "animate-spin" : ""}`} />
              Sync IMDb Ratings
            </button>
            <button
              disabled={syncingTv}
              onClick={async () => {
                setSyncingTv(true);
                try {
                  await api.triggerTvChangesSync();
                  const fresh = await api.syncStatus();
                  setSyncStatus(fresh);
                  notify("Checked TMDB /tv/changes for active series");
                } finally {
                  setSyncingTv(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingTv ? "animate-spin" : ""}`} />
              Check Returning TV Changes
            </button>
          </div>
        </div>
      </div>

      {/* HTTPS & Local CA Certificates */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Lock className="h-4 w-4 text-emerald-400" />
              HTTPS &amp; Local CA Certificates (Port {certStatus?.https_port ?? 4568})
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Status:{" "}
              <span className={certStatus?.https_active ? "font-semibold text-emerald-300" : "text-zinc-400"}>
                {certStatus?.https_active ? `Active on https://*:${certStatus.https_port}` : "Inactive (no certificate generated)"}
              </span>
              {certStatus?.expires_at && ` · Leaf expires ${new Date(certStatus.expires_at).toLocaleDateString()}`}
            </p>
          </div>
          {certStatus?.ca_exists && (
            <div className="flex flex-wrap items-center gap-2">
              <a
                href="/api/certs/ca.crt"
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-400 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-emerald-300"
              >
                <Download className="h-3.5 w-3.5" />
                Download CA (.crt · Mac)
              </a>
              <a
                href="/api/certs/tracktv-ca.mobileconfig"
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/50"
              >
                <Download className="h-3.5 w-3.5" />
                Apple Profile (.mobileconfig · iPhone)
              </a>
              {certStatus.https_active && (
                <a
                  href={`https://${window.location.hostname}:${certStatus.https_port}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-400/40 bg-emerald-400/15 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-400/25"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open HTTPS (:{certStatus.https_port})
                </a>
              )}
            </div>
          )}
        </div>

        {certStatus?.ca_exists && (
          <p className="rounded-xl border border-white/[0.06] bg-[#090A0F] px-3.5 py-2 text-[11px] text-zinc-400">
            <strong className="text-zinc-200">Mac:</strong> Double-click <code className="font-mono-tech">tracktv-ca.crt</code> → Keychain Access → <strong className="text-zinc-200">Always Trust</strong>.{" "}
            <strong className="text-zinc-200">iPhone/iPad:</strong> Install <code className="font-mono-tech">.mobileconfig</code> in Settings → enable in <strong className="text-zinc-200">General → About → Certificate Trust Settings</strong>.
          </p>
        )}

        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-400">
            LAN Hostnames, URLs, or IPs (comma-separated — <code className="font-mono-tech">localhost</code> &amp;{" "}
            <code className="font-mono-tech">127.0.0.1</code> are always included)
          </label>
          <input
            value={sanInput}
            onChange={(e) => setSanInput(e.target.value)}
            placeholder="192.168.1.50, tracktv.local, pi.tailnet.ts.net"
            className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2 text-xs text-white focus:border-amber-400/60 focus:outline-none"
          />
          {certStatus?.fingerprint_sha256 && (
            <p className="text-[11px] text-zinc-500">
              Leaf SHA-256: <code className="font-mono-tech text-zinc-300">{certStatus.fingerprint_sha256}</code>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            disabled={generatingCert}
            onClick={async () => {
              setGeneratingCert(true);
              try {
                const hosts = sanInput.split(/[\s,]+/).filter(Boolean);
                const res = await api.generateCerts(hosts, false);
                setCertStatus(res);
                setSanInput(res.sans.join(", "));
                notify("HTTPS certificate generated and listener active on port " + res.https_port);
              } catch (err) {
                setError(err instanceof Error ? err.message : "Certificate generation failed");
              } finally {
                setGeneratingCert(false);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${generatingCert ? "animate-spin" : ""}`} />
            {certStatus?.server_exists ? "Regenerate Leaf Certificate" : "Generate HTTPS Certificate"}
          </button>

          {certStatus?.ca_exists && (
            <button
              type="button"
              disabled={generatingCert}
              onClick={async () => {
                if (!window.confirm("Rotate Root CA? All devices will need to re-trust the new Root CA certificate.")) return;
                setGeneratingCert(true);
                try {
                  const hosts = sanInput.split(/[\s,]+/).filter(Boolean);
                  const res = await api.generateCerts(hosts, true);
                  setCertStatus(res);
                  notify("Root CA rotated and HTTPS listener reloaded");
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Root CA rotation failed");
                } finally {
                  setGeneratingCert(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/20"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Rotate Root CA
            </button>
          )}

          <button
            type="button"
            disabled={savingHttpsOnly || (!httpsOnly && !certStatus?.https_active)}
            title={
              !httpsOnly && !certStatus?.https_active
                ? "Generate and activate an HTTPS certificate first"
                : "Redirect HTTP traffic to HTTPS (keeps /api/health and CA cert downloads accessible)"
            }
            onClick={async () => {
              setSavingHttpsOnly(true);
              try {
                const res = await api.adminUpdateSettings({ https_only: !httpsOnly });
                setHttpsOnly(res.https_only);
                notify(
                  res.https_only
                    ? "HTTPS-Only mode enabled (HTTP redirects to HTTPS)"
                    : "HTTPS-Only mode disabled"
                );
              } catch (err) {
                setError(err instanceof Error ? err.message : "Failed to update HTTPS-Only setting");
              } finally {
                setSavingHttpsOnly(false);
              }
            }}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition disabled:opacity-50 ${
              httpsOnly
                ? "border-emerald-400/40 bg-emerald-400/15 text-emerald-200"
                : "border-white/15 bg-white/[0.04] text-zinc-300 hover:text-white"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            HTTPS-Only Mode: {httpsOnly ? "ON" : "OFF"}
          </button>
        </div>
      </div>

      {/* Storage, Cache & Retention */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Database className="h-4 w-4 text-amber-400" />
              Storage, Cache &amp; Retention Limits
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Unified budget applies to <code className="font-mono-tech">image_cache</code> + <code className="font-mono-tech">cache.db</code> combined (capped at 75% free disk). Changes take effect immediately.
            </p>
          </div>
          <button
            type="button"
            disabled={runningGc}
            onClick={async () => {
              setRunningGc(true);
              try {
                const res = await api.runCacheGc();
                const s = res.swept;
                notify(
                  `Cache GC done: ${s.images ?? 0} images, ${s.media ?? 0} media, ${s.seasons ?? 0} seasons swept (${res.image_cache.total_used_mb ?? res.image_cache.used_mb} / ${res.image_cache.max_mb} MB used)`
                );
              } catch (err) {
                setError(err instanceof Error ? err.message : "Cache GC failed");
              } finally {
                setRunningGc(false);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/40 hover:text-amber-200 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${runningGc ? "animate-spin" : ""}`} />
            {runningGc ? "Running GC..." : "Run Cache GC Now"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-zinc-400">Quick Budget:</span>
          {[512, 2048, 4096, 8192].map((mb) => (
            <button
              key={mb}
              type="button"
              onClick={() => setCacheMaxMb(mb)}
              className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                cacheMaxMb === mb
                  ? "border-amber-400/60 bg-amber-400/15 text-amber-200"
                  : "border-white/10 bg-[#090A0F] text-zinc-400 hover:text-white"
              }`}
            >
              {mb >= 1024 ? `${mb / 1024} GB` : `${mb} MB`}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>Total Cache Cap (MB)</span>
            <input
              type="number"
              min={128}
              max={20000}
              value={cacheMaxMb}
              onChange={(e) => setCacheMaxMb(Number(e.target.value) || 128)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>Metadata TTL (1–175d)</span>
            <input
              type="number"
              min={1}
              max={175}
              value={metadataTtlDays}
              onChange={(e) => setMetadataTtlDays(Number(e.target.value) || 1)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>Providers TTL (1–30d)</span>
            <input
              type="number"
              min={1}
              max={30}
              value={watchProvidersTtlDays}
              onChange={(e) => setWatchProvidersTtlDays(Number(e.target.value) || 1)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>Image TTL (1–175d)</span>
            <input
              type="number"
              min={1}
              max={175}
              value={imageCacheTtlDays}
              onChange={(e) => setImageCacheTtlDays(Number(e.target.value) || 1)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>Backups Kept (1–90)</span>
            <input
              type="number"
              min={1}
              max={90}
              value={backupRetentionCount}
              onChange={(e) => setBackupRetentionCount(Number(e.target.value) || 1)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
          <label className="space-y-1 text-[11px] text-zinc-400">
            <span>TMDB Rate (0.5–40 RPS)</span>
            <input
              type="number"
              min={0.5}
              max={40}
              step={0.5}
              value={tmdbRateLimitRps}
              onChange={(e) => setTmdbRateLimitRps(Number(e.target.value) || 0.5)}
              className="w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
          </label>
        </div>

        <div>
          <button
            type="button"
            disabled={savingCacheSettings}
            onClick={async () => {
              setSavingCacheSettings(true);
              try {
                const res = await api.adminUpdateSettings({
                  cache_max_mb: Math.max(128, Math.min(20000, cacheMaxMb)),
                  metadata_ttl_days: Math.max(1, Math.min(175, metadataTtlDays)),
                  watch_providers_ttl_days: Math.max(1, Math.min(30, watchProvidersTtlDays)),
                  image_cache_ttl_days: Math.max(1, Math.min(175, imageCacheTtlDays)),
                  backup_retention_count: Math.max(1, Math.min(90, backupRetentionCount)),
                  tmdb_rate_limit_rps: Math.max(0.5, Math.min(40, tmdbRateLimitRps)),
                });
                setCacheMaxMb(res.cache_max_mb);
                setMetadataTtlDays(res.metadata_ttl_days);
                setWatchProvidersTtlDays(res.watch_providers_ttl_days);
                setImageCacheTtlDays(res.image_cache_ttl_days);
                setBackupRetentionCount(res.backup_retention_count);
                setTmdbRateLimitRps(res.tmdb_rate_limit_rps);
                notify("Cache & retention settings saved");
              } catch (err) {
                setError(err instanceof Error ? err.message : "Failed to save cache settings");
              } finally {
                setSavingCacheSettings(false);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-50"
          >
            {savingCacheSettings ? "Saving..." : "Save Cache Settings"}
          </button>
        </div>

        <div className="border-t border-white/[0.06] pt-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-white">TMDB API Key (v3 Key or v4 Read Token)</div>
              <p className="text-[11px] text-zinc-400">
                Stored in <code className="font-mono-tech">/data/config/tracktv.db</code> and applied immediately with zero restart.
              </p>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                tmdbConfigured
                  ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                  : "border-amber-400/30 bg-amber-400/10 text-amber-300"
              }`}
            >
              {tmdbConfigured
                ? `Configured via ${tmdbKeySource === "ui" ? "Admin UI" : "Env"} (${tmdbKeyHint ?? "••••"})`
                : "Not Configured"}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="password"
              value={tmdbKeyInput}
              onChange={(e) => setTmdbKeyInput(e.target.value)}
              placeholder={tmdbConfigured ? "Enter new TMDB key/token to update..." : "Paste TMDB v3 API key or v4 Bearer token..."}
              className="min-w-[260px] flex-1 rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-mono-tech text-white outline-none focus:border-amber-400"
            />
            <button
              type="button"
              disabled={testingTmdbKey || (!tmdbKeyInput.trim() && !tmdbConfigured)}
              onClick={async () => {
                setTestingTmdbKey(true);
                setError(null);
                try {
                  const res = await api.testTmdbKey(tmdbKeyInput.trim() || undefined);
                  if (res.ok) {
                    notify(res.detail);
                  } else {
                    setError(res.detail);
                  }
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to test TMDB key");
                } finally {
                  setTestingTmdbKey(false);
                }
              }}
              className="rounded-xl border border-white/15 bg-white/[0.04] px-3 py-2 text-xs font-semibold text-zinc-200 hover:border-sky-400/40 hover:text-sky-200 disabled:opacity-50"
            >
              {testingTmdbKey ? "Testing..." : "Test Key"}
            </button>
            <button
              type="button"
              disabled={savingTmdbKey || !tmdbKeyInput.trim()}
              onClick={async () => {
                setSavingTmdbKey(true);
                try {
                  const res = await api.adminUpdateSettings({ tmdb_api_key: tmdbKeyInput.trim() });
                  setTmdbConfigured(res.tmdb_configured);
                  setTmdbKeySource(res.tmdb_key_source);
                  setTmdbKeyHint(res.tmdb_key_hint);
                  setTmdbKeyInput("");
                  notify("TMDB API key saved and activated");
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to save TMDB API key");
                } finally {
                  setSavingTmdbKey(false);
                }
              }}
              className="rounded-xl bg-amber-400 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-50"
            >
              {savingTmdbKey ? "Saving..." : "Save TMDB Key"}
            </button>
            {tmdbKeySource === "ui" && (
              <button
                type="button"
                disabled={savingTmdbKey}
                onClick={async () => {
                  setSavingTmdbKey(true);
                  try {
                    const res = await api.adminUpdateSettings({ tmdb_api_key: "" });
                    setTmdbConfigured(res.tmdb_configured);
                    setTmdbKeySource(res.tmdb_key_source);
                    setTmdbKeyHint(res.tmdb_key_hint);
                    notify("Cleared Admin UI TMDB key");
                  } catch (err) {
                    setError(err instanceof Error ? err.message : "Failed to clear TMDB key");
                  } finally {
                    setSavingTmdbKey(false);
                  }
                }}
                className="rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-xs font-medium text-zinc-300 hover:border-rose-500/40 hover:text-rose-300 disabled:opacity-50"
              >
                Clear Key
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Rolling Backups & Restore */}
      <div className="rounded-2xl border border-white/10 bg-[#11141D] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Archive className="h-4 w-4 text-sky-400" />
              Rolling SQLite Backups &amp; One-Click Restore
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Nightly compressed snapshots in <code className="font-mono-tech">/data/cache/backups/</code>. Restoring automatically takes a pre-restore safety snapshot first.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={savingBackupsToggle}
              onClick={async () => {
                setSavingBackupsToggle(true);
                try {
                  const res = await api.adminUpdateSettings({ backups_enabled: !backupsEnabled });
                  setBackupsEnabled(res.backups_enabled);
                  notify(res.backups_enabled ? "Nightly backups enabled" : "Nightly backups disabled");
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to update backup setting");
                } finally {
                  setSavingBackupsToggle(false);
                }
              }}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                backupsEnabled
                  ? "border-emerald-400/40 bg-emerald-400/15 text-emerald-200"
                  : "border-white/15 bg-white/[0.04] text-zinc-400 hover:text-white"
              }`}
            >
              Nightly Backups: {backupsEnabled ? "ON" : "OFF"}
            </button>
            <button
              type="button"
              disabled={backingUp}
              onClick={async () => {
                setBackingUp(true);
                try {
                  await api.runRollingBackup();
                  setBackups(await api.rollingBackups());
                  notify("Rolling snapshot created");
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Backup failed");
                } finally {
                  setBackingUp(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-semibold text-zinc-200 hover:border-amber-400/50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${backingUp ? "animate-spin" : ""}`} />
              Snapshot Now
            </button>
          </div>
        </div>

        {backups.length === 0 ? (
          <p className="text-xs text-zinc-500">No rolling snapshots yet — click Snapshot Now or wait for the nightly 03:45 job.</p>
        ) : (
          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {backups.map((b) => (
              <div
                key={b.filename}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/[0.06] bg-[#090A0F] px-3.5 py-2 text-xs"
              >
                <div>
                  <span className="font-mono-tech text-zinc-200">{b.filename}</span>
                  <span className="ml-2 text-zinc-500">
                    ({(b.size_bytes / 1024).toFixed(1)} KB · {new Date(b.created_at).toLocaleString()})
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={restoringFile === b.filename}
                    onClick={async () => {
                      if (!window.confirm(`Restore database from ${b.filename}? A safety snapshot of the current DB will be saved first.`)) return;
                      setRestoringFile(b.filename);
                      try {
                        const res = await api.restoreRollingBackup(b.filename);
                        notify(`Restored from ${res.restored_from} (safety: ${res.pre_restore_snapshot})`);
                        loadUsers();
                        setBackups(await api.rollingBackups());
                      } catch (err) {
                        setError(err instanceof Error ? err.message : "Restore failed");
                      } finally {
                        setRestoringFile(null);
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-amber-400/35 bg-amber-400/10 px-2.5 py-1 text-[11px] font-semibold text-amber-300 hover:bg-amber-400/20"
                  >
                    <RotateCcw className="h-3 w-3" />
                    {restoringFile === b.filename ? "Restoring..." : "Restore"}
                  </button>
                  <button
                    type="button"
                    disabled={deletingFile === b.filename}
                    onClick={async () => {
                      if (!window.confirm(`Delete backup ${b.filename}?`)) return;
                      setDeletingFile(b.filename);
                      try {
                        await api.deleteRollingBackup(b.filename);
                        setBackups((prev) => prev.filter((x) => x.filename !== b.filename));
                        notify(`Deleted ${b.filename}`);
                      } catch (err) {
                        setError(err instanceof Error ? err.message : "Delete failed");
                      } finally {
                        setDeletingFile(null);
                      }
                    }}
                    title="Delete backup"
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[11px] font-semibold text-rose-300 hover:bg-rose-500/20"
                  >
                    <Trash2 className="h-3 w-3" />
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* User List */}
      {loading ? (
        <div className="space-y-3">
          {[1, 2].map((i) => (
            <div key={i} className="h-20 rounded-2xl skeleton-shimmer" />
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          {users.map((u) => {
            const isSelf = u.id === currentUser.id;
            return (
              <div
                key={u.id}
                className={`flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4 transition ${
                  u.is_active
                    ? "border-white/10 bg-[#11141D]"
                    : "border-red-500/20 bg-[#11141D]/60 opacity-75"
                }`}
              >
                <div className="flex items-center gap-3.5 min-w-0">
                  <div
                    className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-sm font-bold text-zinc-950"
                    style={{ backgroundColor: u.avatar_color }}
                  >
                    {u.display_name.slice(0, 2).toUpperCase()}
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-white">{u.display_name}</span>
                      <span className="font-mono-tech text-xs text-zinc-400">@{u.username}</span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${
                          u.role === "admin"
                            ? "bg-amber-400/20 text-amber-300"
                            : "bg-sky-400/15 text-sky-300"
                        }`}
                      >
                        {u.role === "admin" && <Shield className="h-3 w-3" />}
                        {u.role}
                      </span>
                      {!u.is_active && (
                        <span className="rounded-md bg-red-500/20 px-2 py-0.5 text-[10px] font-bold uppercase text-red-300">
                          Suspended
                        </span>
                      )}
                      {isSelf && (
                        <span className="rounded-md bg-white/10 px-2 py-0.5 text-[10px] text-zinc-300">You</span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-zinc-400">
                      <span>{u.library_count} library titles</span>
                      <span>· {u.preferred_country} OTT</span>
                      <span>
                        · Auth: {u.has_password ? "Password" : "None"}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {!isSelf && u.is_active && (
                    <button
                      onClick={() => void handleImpersonate(u)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-sky-400/35 bg-sky-400/10 px-3 py-1.5 text-xs font-semibold text-sky-300 transition hover:bg-sky-400/20"
                      title={`Sign in directly as @${u.username}`}
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Impersonate
                    </button>
                  )}
                  <button
                    onClick={() => openEdit(u)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-amber-400/40 hover:text-amber-300"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    Edit / Reset
                  </button>
                  {!isSelf && (
                    <>
                      <button
                        onClick={() => void toggleActive(u)}
                        className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                          u.is_active
                            ? "border-white/10 bg-white/[0.04] text-zinc-300 hover:border-amber-400/40"
                            : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                        }`}
                      >
                        {u.is_active ? (
                          <>
                            <UserX className="h-3.5 w-3.5" /> Suspend
                          </>
                        ) : (
                          <>
                            <UserCheck className="h-3.5 w-3.5" /> Activate
                          </>
                        )}
                      </button>
                      <button
                        onClick={() => void handleDelete(u)}
                        className="rounded-xl border border-red-500/25 bg-red-500/10 p-1.5 text-red-300 transition hover:bg-red-500/20"
                        title={`Delete @${u.username}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Edit User Modal */}
      {editing && (
        <div
          role="dialog"
          aria-modal="true"
          className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          onClick={() => setEditing(null)}
        >
          <form
            onSubmit={handleSaveEdit}
            onClick={(e) => e.stopPropagation()}
            style={vpMaxHeight ? { maxHeight: `${vpMaxHeight - 24}px` } : undefined}
            className="modal-scroll max-h-[90vh] w-full max-w-md space-y-4 overflow-y-auto rounded-3xl border border-white/10 bg-[#11141D] p-6 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-semibold text-white">Edit @{editing.username}</h2>
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-white/10"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-zinc-400">Username</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={editUsername}
                  onChange={(e) => setEditUsername(e.target.value.toLowerCase().replace(/[^a-z0-9_.-]/g, ""))}
                  className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 font-mono-tech text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-zinc-400">Display Name</label>
                <input
                  type="text"
                  required
                  value={editDisplayName}
                  onChange={(e) => setEditDisplayName(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-zinc-400">Role</label>
                <select
                  value={editRole}
                  onChange={(e) => setEditRole(e.target.value as "member" | "admin")}
                  className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
                >
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-zinc-400">OTT Country</label>
                <select
                  value={editCountry}
                  onChange={(e) => setEditCountry(e.target.value)}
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

            <div>
              <label className="block text-xs text-zinc-400">Reset Password (leave blank to keep)</label>
              <input
                type="password"
                value={editPassword}
                onChange={(e) => setEditPassword(e.target.value)}
                placeholder="New password"
                className="mt-1 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3 py-2 text-sm text-white"
              />
            </div>

            <div className="flex items-center gap-2 pt-1">
              <span className="text-xs text-zinc-400">Avatar:</span>
              {AVATAR_COLORS.map((hex) => (
                <button
                  key={hex}
                  type="button"
                  onClick={() => setEditColor(hex)}
                  className={`h-6 w-6 rounded-full ${
                    editColor === hex ? "ring-2 ring-white ring-offset-2 ring-offset-[#11141D]" : "opacity-70"
                  }`}
                  style={{ backgroundColor: hex }}
                />
              ))}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded-xl border border-white/10 px-4 py-2 text-xs font-medium text-zinc-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingEdit}
                className="rounded-xl bg-amber-400 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-300"
              >
                {savingEdit ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
