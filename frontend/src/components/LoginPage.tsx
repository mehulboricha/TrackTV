import { FormEvent, useEffect, useState } from "react";
import { KeyRound, Lock, Shield, ShieldCheck } from "lucide-react";
import { api, CertStatus, PublicProfile, UserProfile } from "../api/client";
import { Logo } from "./Logo";

interface LoginPageProps {
  onSuccess: (user: UserProfile) => void;
}

export function LoginPage({ onSuccess }: LoginPageProps) {
  const [needsSetup, setNeedsSetup] = useState(false);
  const [setupDisplayName, setSetupDisplayName] = useState("TrackTV Admin");
  const [setupUsername, setSetupUsername] = useState("admin");
  const [setupPassword, setSetupPassword] = useState("");
  const [setupPin, setSetupPin] = useState("");
  const [certInfo, setCertInfo] = useState<CertStatus | null>(null);

  const [profiles, setProfiles] = useState<PublicProfile[]>([]);
  const [selected, setSelected] = useState<PublicProfile | null>(null);
  const [username, setUsername] = useState("");
  const [mode, setMode] = useState<"password" | "pin">("password");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .setupStatus()
      .then((s) => {
        setNeedsSetup(s.needs_setup);
        if (!s.needs_setup) {
          api
            .profiles()
            .then((list) => {
              setProfiles(list);
              if (list.length > 0) {
                const def = list[0];
                setSelected(def);
                setUsername(def.username);
                setMode(def.has_pin && !def.has_password ? "pin" : "password");
              }
            })
            .catch(() => {});
        }
      })
      .catch(() => {});
    api.certInfo().then(setCertInfo).catch(() => {});
  }, []);

  const handleSetup = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.initialSetup({
        username: setupUsername.trim(),
        display_name: setupDisplayName.trim(),
        password: setupPassword,
        ...(setupPin.trim() ? { pin: setupPin.trim() } : {}),
        preferred_country: "IN",
      });
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Initial setup failed");
    } finally {
      setSubmitting(false);
    }
  };

  const chooseProfile = (p: PublicProfile) => {
    setSelected(p);
    setUsername(p.username);
    setSecret("");
    setError(null);
    setMode(p.has_pin && !p.has_password ? "pin" : "password");
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const payload =
        mode === "pin"
          ? { username: username.trim(), pin: secret }
          : { username: username.trim(), password: secret };
      const res = await api.login(payload);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-[#090A0F] px-4 py-12">
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-96 opacity-25"
        style={{ background: "radial-gradient(ellipse at 50% 0%, #F59E0B, transparent 70%)" }}
      />

      <div className="relative z-10 w-full max-w-lg rounded-3xl border border-white/10 bg-[#11141D] p-7 sm:p-9 shadow-2xl">
        <div className="flex flex-col items-center text-center">
          <Logo />
          <h1 className="mt-5 font-display text-3xl text-white">
            {needsSetup ? "Create Admin Account" : "Who’s Watching?"}
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            {needsSetup
              ? "First-run setup: create your private administrator profile to get started."
              : "Select your household profile or sign in to your private library."}
          </p>
        </div>

        {needsSetup ? (
          <form onSubmit={handleSetup} className="mt-6 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="text-xs font-medium text-zinc-400">Display Name</label>
                <input
                  value={setupDisplayName}
                  onChange={(e) => setSetupDisplayName(e.target.value)}
                  required
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2.5 text-sm text-white focus:border-amber-400/60 focus:outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-zinc-400">Username</label>
                <input
                  value={setupUsername}
                  onChange={(e) => setSetupUsername(e.target.value)}
                  required
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2.5 text-sm text-white focus:border-amber-400/60 focus:outline-none"
                />
              </div>
            </div>
            <div>
              <label className="text-xs font-medium text-zinc-400">Password (min 4 chars)</label>
              <input
                type="password"
                minLength={4}
                required
                value={setupPassword}
                onChange={(e) => setSetupPassword(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2.5 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-zinc-400">Optional Quick PIN (4–8 digits)</label>
              <input
                type="password"
                inputMode="numeric"
                value={setupPin}
                onChange={(e) => setSetupPin(e.target.value)}
                placeholder="Optional"
                className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2.5 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
            {error && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs text-red-300">
                {error}
              </div>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-amber-400 py-2.5 text-sm font-semibold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-60"
            >
              {submitting ? "Creating Admin..." : "Complete Setup"}
            </button>
          </form>
        ) : (
          <>

        {/* Household Profile Picker */}
        {profiles.length > 0 && (
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            {profiles.map((p) => {
              const active = selected?.id === p.id && username === p.username;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => chooseProfile(p)}
                  className={`group flex flex-col items-center gap-2 rounded-2xl border px-4 py-3 transition ${
                    active
                      ? "border-amber-400/70 bg-amber-400/10"
                      : "border-white/10 bg-white/[0.02] hover:border-white/25 hover:bg-white/[0.05]"
                  }`}
                >
                  <div
                    className="flex h-12 w-12 items-center justify-center rounded-full text-base font-bold text-zinc-950 shadow-inner"
                    style={{ backgroundColor: p.avatar_color }}
                  >
                    {p.display_name.slice(0, 2).toUpperCase()}
                  </div>
                  <div className="text-center">
                    <div className="text-xs font-semibold text-white">{p.display_name}</div>
                    <div className="mt-0.5 flex items-center justify-center gap-1 font-mono-tech text-[10px] text-zinc-400">
                      {p.role === "admin" && <Shield className="h-2.5 w-2.5 text-amber-400" />}
                      @{p.username}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label className="block text-xs font-medium text-zinc-400">Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
                setSelected(null);
              }}
              required
              autoComplete="username"
              className="mt-1.5 w-full rounded-xl border border-white/10 bg-[#090A0F] px-3.5 py-2.5 text-sm text-white focus:border-amber-400/60 focus:outline-none"
            />
          </div>

          {selected && selected.has_pin && selected.has_password && (
            <div className="flex gap-1.5 rounded-xl border border-white/10 bg-[#090A0F] p-1">
              <button
                type="button"
                onClick={() => {
                  setMode("password");
                  setSecret("");
                }}
                className={`flex-1 rounded-lg py-1.5 text-xs font-semibold transition ${
                  mode === "password" ? "bg-amber-400 text-zinc-950" : "text-zinc-400 hover:text-white"
                }`}
              >
                Password
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("pin");
                  setSecret("");
                }}
                className={`flex-1 rounded-lg py-1.5 text-xs font-semibold transition ${
                  mode === "pin" ? "bg-amber-400 text-zinc-950" : "text-zinc-400 hover:text-white"
                }`}
              >
                Quick PIN
              </button>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-zinc-400">
              {mode === "pin" ? "Household PIN" : "Password"}
            </label>
            <div className="relative mt-1.5">
              {mode === "pin" ? (
                <KeyRound className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-zinc-500" />
              ) : (
                <Lock className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-zinc-500" />
              )}
              <input
                type="password"
                inputMode={mode === "pin" ? "numeric" : "text"}
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
                placeholder={mode === "pin" ? "Enter 4–8 digit PIN" : "Enter password"}
                autoComplete="current-password"
                className="w-full rounded-xl border border-white/10 bg-[#090A0F] py-2.5 pl-10 pr-4 text-sm text-white focus:border-amber-400/60 focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-amber-400 py-2.5 text-sm font-semibold text-zinc-950 transition hover:bg-amber-300 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Enter Screening Room"}
          </button>
        </form>
          </>
        )}

        {certInfo?.ca_exists && window.location.protocol === "http:" && (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-emerald-300 shrink-0" />
              Trust Local HTTPS Certificate
            </span>
            <div className="flex items-center gap-2">
              <a href="/api/certs/ca.crt" className="underline hover:text-white">
                .crt
              </a>
              <a href="/api/certs/tracktv-ca.mobileconfig" className="underline hover:text-white">
                Apple .mobileconfig
              </a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
