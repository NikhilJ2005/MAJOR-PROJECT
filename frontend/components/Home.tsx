"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { PresetDetail, PresetGallery } from "@/components/Presets";
import { PromptBuilder } from "@/components/PromptBuilder";
import { IDEAS } from "@/lib/ideas";
import { api, friendlyError, type Blueprint, type Project, type ServerConfig } from "@/lib/api";

const STACK_NOTE: Record<string, string> = {
  fastapi: "Async-ready Python API",
  flask: "Lightweight and familiar",
  django: "Batteries-included ORM",
};

function ago(ts: number) {
  const s = Date.now() / 1000 - ts;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function StatusDot({ status }: { status?: string | null }) {
  const waiting = status === "awaiting_approval";
  const cls = status === "succeeded" ? "bg-emerald-400" : status === "running" || status === "queued" || waiting ? "animate-pulse bg-signal-400" : status ? "bg-rose-400" : "bg-ink-600";
  const text = status === "succeeded" ? "Working" : status === "queued" ? "In line" : status === "running" ? "Building" : waiting ? "Waiting for your approval" : status ? "Needs attention" : "Not built";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-300">
      <span className={`h-2 w-2 rounded-full ${cls}`} />
      {text}
    </span>
  );
}

export function Home({
  config,
  projects,
  guest,
  onCreate,
  onBlueprint,
  onOpen,
}: {
  config: ServerConfig | null;
  projects: Project[];
  guest?: boolean;
  onCreate: (prompt: string, stack: string, plugins: string[], pluginsOff: string[]) => Promise<void>;
  onBlueprint: (id: string, prompt: string, stack: string, review: boolean) => Promise<void>;
  onOpen: (id: string) => void;
}) {
  const [blueprints, setBlueprints] = useState<Blueprint[]>([]);
  useEffect(() => {
    api.blueprints().then(setBlueprints, () => setBlueprints([]));
  }, []);
  // The guide links here with an idea to start from (?idea=hotel).
  const [idea] = useState(() => IDEAS.find((i) => i.id === new URLSearchParams(window.location.search).get("idea")));
  const [way, setWay] = useState<"ready" | "own">(idea ? "own" : "ready");
  const [prompt, setPrompt] = useState(idea?.prompt ?? "");
  const [stack, setStack] = useState("fastapi");
  // Plugins are chosen by the agents; the user may force one on or off.
  const [force, setForce] = useState<Record<string, "on" | "off">>({});
  const [busy, setBusy] = useState(false);
  const [preset, setPreset] = useState<Blueprint | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const [guided, setGuided] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closePreset = useCallback(() => { setPreset(null); setError(null); }, []);
  const plugins = config?.plugins ?? [];
  const forced = (mode: "on" | "off") => Object.keys(force).filter((n) => force[n] === mode);
  const cycle = (name: string) =>
    setForce((f) => {
      const next = { ...f };
      if (!f[name]) next[name] = "on";
      else if (f[name] === "on") next[name] = "off";
      else delete next[name];
      return next;
    });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onCreate(prompt.trim(), stack, forced("on"), forced("off"));
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  async function buildPreset(p: Blueprint, framework: string, review: boolean) {
    setBusy(true);
    setError(null);
    try {
      await onBlueprint(p.id, p.prompt, framework, review);
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-5 pb-20">
      <section className="blueprint -mx-5 rounded-b-3xl px-5 pb-10 pt-10 sm:pt-14">
        <h1 className="font-display text-4xl font-bold leading-tight tracking-tight text-ink-50 sm:text-5xl">What do you want to build?</h1>
        <p className="mt-3 max-w-2xl text-ink-200">
          Eight AI agents design it, write it, test it and fix it. You get a working web app to use, change and download.{" "}
          <a href="/guide/" className="whitespace-nowrap text-signal-300 underline decoration-signal-400/40 underline-offset-4 hover:text-signal-200">How it works</a>
        </p>
        <div role="tablist" aria-label="How to start" className="mt-8 grid gap-3 sm:grid-cols-2">
          {([["ready", "Pick a complete app", "Ready in about a minute, with rules that are already tested"], ["own", "Describe your own", "In plain English. You approve the design before it is built"]] as const).map(([key, title, text]) => (
            <button key={key} role="tab" aria-selected={way === key} onClick={() => setWay(key)}
              className={`rounded-xl border px-5 py-4 text-left ${way === key ? "border-signal-400 bg-signal-400/10" : "border-ink-700 bg-ink-900/70 hover:border-ink-500"}`}>
              <span className="block font-medium text-ink-50">{title}</span>
              <span className="mt-0.5 block text-sm text-ink-300">{text}</span>
            </button>
          ))}
        </div>
        {guest && (
          <p className="mt-4 text-sm text-ink-300">
            You are a guest: {config?.guest_runs_per_day ? `${config.guest_runs_per_day} builds a day` : "a few builds a day"} with the fast AI model.
          </p>
        )}
        {way === "ready" && <PresetGallery presets={blueprints} onPick={setPreset} />}
        <div role="tabpanel" hidden={way !== "own"}>
        <form onSubmit={submit} className="mt-5 rounded-2xl border border-ink-600 bg-ink-900/95 p-3 shadow-[0_24px_60px_-30px_rgba(0,0,0,0.8)] focus-within:border-signal-400">
          <label htmlFor="prompt" className="sr-only">Describe your app</label>
          <textarea
            id="prompt"
            ref={box}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && prompt.trim().length >= 10) submit(e);
            }}
            rows={7}
            placeholder={"Say who uses it, what it keeps track of, and the rules. For example:\n\nA booking app for a yoga studio. Members book classes, coaches run them.\nA class has a limited number of places. When it is full, members join a waiting list."}
            className="w-full resize-none bg-transparent px-2 py-1.5 outline-none! text-base leading-relaxed text-ink-50 outline-none placeholder:text-ink-500"
          />
          <div className="flex flex-wrap items-center gap-2 border-t border-ink-700 pt-3">
            <details className="group">
              <summary className="cursor-pointer list-none rounded-lg px-3 py-1.5 text-sm text-ink-400 hover:bg-ink-800 hover:text-ink-50">
                <span className="group-open:hidden">Advanced options ▸</span>
                <span className="hidden group-open:inline">Advanced options ▾</span>
              </summary>
              <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="text-xs text-ink-500">Server framework:</span>
            <div role="radiogroup" aria-label="Backend framework" className="flex rounded-lg bg-ink-950 p-0.5">
              {(config?.stacks ?? [{ name: "fastapi", label: "FastAPI" }, { name: "flask", label: "Flask" }, { name: "django", label: "Django" }]).map((s) => (
                <button
                  type="button"
                  role="radio"
                  aria-checked={stack === s.name}
                  key={s.name}
                  title={STACK_NOTE[s.name]}
                  onClick={() => setStack(s.name)}
                  className={`rounded-md px-3 py-1.5 text-sm ${stack === s.name ? "bg-ink-700 font-medium text-ink-50" : "text-ink-400 hover:text-ink-100"}`}
                >
                  {s.label}
                </button>
              ))}
            </div>
            {plugins.length > 0 && (
              <details className="relative">
                <summary className="cursor-pointer list-none rounded-lg px-3 py-1.5 text-sm text-ink-300 hover:bg-ink-800 hover:text-ink-50">
                  Plugins: {Object.keys(force).length ? `agents + ${Object.keys(force).length} set by you` : "chosen by the agents"}
                </summary>
                <div className="absolute left-0 z-10 mt-2 w-80 space-y-1 rounded-xl border border-ink-700 bg-ink-900 p-2 shadow-xl">
                  <p className="px-2 pb-1 text-xs text-ink-400">The Architect picks the plugins your app needs and says why. Click one to force it on or off.</p>
                  {plugins.map((p) => {
                    const mode = force[p.name] ?? (p.always ? "always" : "auto");
                    const chip = { on: "bg-signal-400 text-ink-950", off: "bg-rose-500/20 text-rose-200", always: "bg-ink-700 text-ink-200", auto: "bg-ink-800 text-ink-300" }[mode];
                    return (
                      <button type="button" key={p.name} onClick={() => cycle(p.name)} className="flex w-full items-start gap-2 rounded-lg p-2 text-left hover:bg-ink-800">
                        <span className={`mt-0.5 w-14 shrink-0 rounded px-1.5 py-0.5 text-center text-[11px] font-medium ${chip}`}>{mode}</span>
                        <span>
                          <span className="block text-sm text-ink-100">{p.name}</span>
                          <span className="block text-xs text-ink-400">{p.description}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </details>
            )}
              </div>
            </details>
            <button
              disabled={busy || prompt.trim().length < 10}
              className="ml-auto rounded-lg bg-signal-400 px-5 py-2 font-semibold text-ink-950 hover:bg-signal-300 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy ? "Starting…" : "Build it"}
            </button>
          </div>
        </form>
        {error && !preset && <p className="mt-3 text-sm text-rose-300">{error}</p>}
          <div className="mt-6 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h2 className="font-medium text-ink-50">Need a start?</h2>
            <p className="text-sm text-ink-300">Take one of these and change it, or <button type="button" onClick={() => setGuided(true)} className="text-signal-300 underline decoration-signal-400/40 underline-offset-4 hover:text-signal-200">fill in a short form</button>.</p>
          </div>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {IDEAS.map((i) => (
              <li key={i.id}>
                <button type="button" onClick={() => { setPrompt(i.prompt); box.current?.focus(); }} className={`flex w-full items-center gap-3 rounded-xl border px-4 py-3 text-left text-sm ${prompt === i.prompt ? "border-signal-400 bg-signal-400/10 text-ink-50" : "border-ink-700 bg-ink-900/70 text-ink-100 hover:border-ink-500"}`}>
                  <span className="text-lg" aria-hidden>{i.icon}</span>{i.title}
                </button>
              </li>
            ))}
          </ul>
        </div>
        {preset && (
          <PresetDetail
            preset={preset}
            stacks={config?.stacks ?? [{ name: "fastapi", label: "FastAPI" }]}
            busy={busy}
            error={error}
            onBuild={(framework, review) => buildPreset(preset, framework, review)}
            onAdapt={(text) => { setPrompt(text); setWay("own"); closePreset(); setTimeout(() => { box.current?.scrollIntoView({ block: "center" }); box.current?.focus(); }, 0); }}
            onClose={closePreset}
          />
        )}
        {guided && <PromptBuilder onClose={() => setGuided(false)} onUse={(text) => { setPrompt(text); setGuided(false); }} />}
      </section>

      <section className="mt-8">
        <h2 className="font-display text-xl font-bold text-ink-50">Your projects</h2>
        {projects.length === 0 ? (
          <p className="mt-3 text-ink-400">Nothing yet. What you build appears here.</p>
        ) : (
          <ul className="mt-4 divide-y divide-ink-800 overflow-hidden rounded-2xl border border-ink-800">
            {projects.map((p) => (
              <li key={p.id}>
                <button onClick={() => onOpen(p.id)} className="grid w-full grid-cols-[1fr_auto] items-center gap-x-6 gap-y-1 bg-ink-900/60 px-5 py-4 text-left hover:bg-ink-800 sm:grid-cols-[1fr_120px_110px_130px]">
                  <span className="truncate font-medium text-ink-50">{p.name}</span>
                  <span className="text-sm text-ink-400 sm:order-none">{config?.stacks.find((s) => s.name === p.stack)?.label ?? p.stack}</span>
                  <span className="text-sm text-ink-400">
                    {p.versions ?? 0} version{p.versions === 1 ? "" : "s"}
                  </span>
                  <span className="flex items-center justify-between gap-3 sm:justify-end">
                    <StatusDot status={p.latest_status} />
                    <span className="text-xs text-ink-500">{ago(p.updated_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
