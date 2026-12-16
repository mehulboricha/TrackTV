import { FormEvent, useEffect, useState } from "react";
import { KeyRound, Lock, Shield, Sparkles } from "lucide-react";
import { api, PublicProfile, UserProfile } from "../api/client";
import { Logo } from "./Logo";

interface LoginPageProps {
  onSuccess: (user: UserProfile) => void;
}

export function LoginPage({ onSuccess }: LoginPageProps) {
  const [profiles, setProfiles] = useState<PublicProfile[]>([]);
  const [selected, setSelected] = useState<PublicProfile | null>(null);
  const [username, setUsername] = useState("tracktv");
  const [mode, setMode] = useState<"password" | "pin">("password");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .profiles()
      .then((list) => {
        setProfiles(list);
        if (list.length > 0) {
          const def = list.find((p) => p.username === "tracktv") ?? list[0];
          setSelected(def);
          setUsername(def.username);
          setMode(def.has_pin && !def.has_password ? "pin" : "password");
        }
      })
      .catch(() => {});
  }, []);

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
        className="pointer-events-none absolute inset-x-0 top-0 h-96 opacity-30 blur-3xl"
        style={{ background: "radial-gradient(ellipse at 50% 0%, #F59E0B, transparent 70%)" }}
      />

      <div className="relative z-10 w-full max-w-lg rounded-3xl border border-white/10 bg-[#11141D]/95 p-7 sm:p-9 shadow-2xl backdrop-blur-xl">
        <div className="flex flex-col items-center text-center">
          <Logo />
          <h1 className="mt-5 font-display text-3xl text-white">Who’s Watching?</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Select your household profile or sign in to your private library.
          </p>
        </div>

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

        <div className="mt-5 flex items-center justify-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs text-zinc-400">
          <Sparkles className="h-3.5 w-3.5 text-amber-400 shrink-0" />
          <span>
            Default admin credentials:{" "}
            <code className="font-mono-tech text-amber-300">tracktv</code> /{" "}
            <code className="font-mono-tech text-amber-300">tracktv</code>
          </span>
        </div>
      </div>
    </div>
  );
}
