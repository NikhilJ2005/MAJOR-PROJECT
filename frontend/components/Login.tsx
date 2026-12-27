"use client";

import { useState } from "react";
import { api, friendlyError, setToken } from "@/lib/api";

export function Logo() {
  return (
    <span className="flex items-center gap-2">
      <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden>
        <rect x="1" y="1" width="20" height="20" rx="5" fill="none" stroke="var(--color-signal-400)" strokeWidth="2" />
        <path d="M6 8l5 6 5-6" fill="none" stroke="var(--color-signal-400)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="font-display text-lg font-bold tracking-tight text-ink-50">VibeStack</span>
    </span>
  );
}

const STEPS: [string, string][] = [
  ["Describe an app in plain English", "For example: “a clinic where patients book appointments with doctors”. Or pick a ready-made example."],
  ["Eight AI agents build it", "They design it, write the code, test it in a sandbox and fix their own bugs. You can watch every step live."],
  ["Use the real app", "It opens right in the page with sample data. Log in, click around, ask for changes, or download the code."],
];

export type LoginResult = { email: string; guest: boolean; projectId?: string | null };

export function Login({
  inviteRequired,
  guestEnabled,
  onDone,
}: {
  inviteRequired: boolean;
  guestEnabled: boolean;
  onDone: (result: LoginResult) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [invite, setInvite] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"form" | "guest" | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy("form");
    try {
      const res = mode === "login" ? await api.login(email, password) : await api.register(email, password, invite || undefined);
      setToken(res.token);
      onDone({ email: res.email, guest: false });
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(null);
    }
  }

  async function guest() {
    setError(null);
    setBusy("guest");
    try {
      const res = await api.guest();
      setToken(res.token);
      onDone({ email: res.email, guest: true, projectId: res.project_id });
    } catch (err) {
      setError(friendlyError(err));
      setBusy(null);
    }
  }

  const input = "mt-1.5 w-full rounded-lg border border-ink-700 bg-ink-950 px-3 py-2.5 text-ink-50 outline-none focus:border-signal-400";
  return (
    <main className="blueprint min-h-screen px-4 py-10 sm:py-16">
      <div className="mx-auto grid max-w-5xl items-start gap-10 lg:grid-cols-[1.1fr_1fr]">
        {/* What this is, for someone who has never seen it */}
        <section>
          <Logo />
          <h1 className="mt-8 font-display text-4xl font-bold leading-tight text-ink-50 sm:text-5xl">
            Describe an app. AI agents build, test and fix it.
          </h1>
          <p className="mt-3 max-w-lg text-lg text-ink-300">
            VibeStack turns a sentence into a working web app with a database, logins and tests, then runs it live for you to try.
          </p>
          <h2 className="mt-8 text-sm font-semibold uppercase tracking-wider text-signal-300">How it works</h2>
          <ol className="mt-3 space-y-4">
            {STEPS.map(([title, text], i) => (
              <li key={title} className="flex gap-3">
                <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-signal-400 text-sm font-bold text-ink-950">{i + 1}</span>
                <span>
                  <span className="block font-medium text-ink-50">{title}</span>
                  <span className="block text-sm text-ink-400">{text}</span>
                </span>
              </li>
            ))}
          </ol>
          <a href="/guide/" className="mt-6 inline-block text-signal-300 underline decoration-signal-400/40 underline-offset-4 hover:text-signal-200">Read the full guide</a>
        </section>

        {/* Getting in */}
        <section className="w-full">
          {guestEnabled && (
            <div className="rounded-2xl border border-signal-400/40 bg-signal-400/10 p-5">
              <p className="font-display text-lg font-bold text-ink-50">Just looking? Skip the sign-up.</p>
              <p className="mt-1 text-sm text-ink-300">
                One click gives you a private guest account and a finished example app to explore. Nothing to type.
              </p>
              <button
                onClick={guest}
                disabled={busy !== null}
                className="mt-4 w-full rounded-lg bg-signal-400 py-3 font-semibold text-ink-950 hover:bg-signal-300 disabled:opacity-50"
              >
                {busy === "guest" ? "Setting up your demo…" : "Try it now as a guest"}
              </button>
              <p className="mt-2 text-center text-xs text-ink-400">Your guest work is kept in this browser only.</p>
            </div>
          )}

          <div className="mt-5 rounded-2xl border border-ink-700 bg-ink-900 p-6">
            <div role="tablist" aria-label="Account" className="mb-5 flex rounded-lg bg-ink-950 p-1 text-sm">
              {(["register", "login"] as const).map((m) => (
                <button
                  key={m}
                  role="tab"
                  aria-selected={mode === m}
                  onClick={() => { setMode(m); setError(null); }}
                  className={`flex-1 rounded-md py-1.5 ${mode === m ? "bg-ink-700 font-medium text-ink-50" : "text-ink-400 hover:text-ink-100"}`}
                >
                  {m === "register" ? "Create an account" : "Log in"}
                </button>
              ))}
            </div>
            <form onSubmit={submit} className="space-y-4">
              <label className="block text-sm text-ink-200">
                Email
                <input type="email" required autoComplete="email" placeholder="you@example.com" value={email}
                  onChange={(e) => setEmail(e.target.value)} className={input} />
              </label>
              <label className="block text-sm text-ink-200">
                Password
                <input
                  type="password"
                  required
                  minLength={8}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  placeholder="at least 8 characters"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className={input}
                />
              </label>
              {mode === "register" && inviteRequired && (
                <label className="block text-sm text-ink-200">
                  Invite code
                  <input required value={invite} onChange={(e) => setInvite(e.target.value)} className={input} />
                </label>
              )}
              {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
              <button disabled={busy !== null} className="w-full rounded-lg border border-ink-500 py-2.5 font-semibold text-ink-50 hover:border-signal-400 hover:text-signal-200 disabled:opacity-50">
                {busy === "form" ? "One moment…" : mode === "login" ? "Log in" : "Create account"}
              </button>
            </form>
            {mode === "register" && (
              <div className="mt-5 rounded-lg bg-ink-950 p-3 text-xs leading-5 text-ink-300">
                <p className="font-semibold text-ink-100">Tip: a made-up email works</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  <li>
                    Use any address, such as <button type="button" onClick={() => setEmail(`demo-${Math.floor(Math.random() * 9000 + 1000)}@example.com`)}
                      className="font-mono text-signal-300 underline decoration-dotted hover:text-signal-200">demo-1234@example.com</button>. No email is ever sent.
                  </li>
                  <li>Any password of 8 or more characters. Remember it to log in again later.</li>
                  <li>An account keeps your projects across browsers; a guest does not.</li>
                </ul>
              </div>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
