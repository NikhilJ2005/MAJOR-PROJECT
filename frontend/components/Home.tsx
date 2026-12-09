"use client";

import { useEffect, useState } from "react";
import { PromptBuilder } from "@/components/PromptBuilder";
import { api, friendlyError, type Blueprint, type GameBlueprint, type Project, type ServerConfig } from "@/lib/api";

type Kind = "auto" | "web" | "game";
const KIND_LABEL: Record<Kind, string> = { auto: "Let the AI decide", web: "Web app", game: "Game" };
const GAME_ICON: Record<string, string> = { blockfield: "🧱", sky_islands: "🏝️", neon_hopper: "🏃", orbit_defender: "🚀", snack_snake: "🍎" };

const HOW: [string, string, string][] = [
  ["✍️", "You describe it", "in plain English, or pick a ready-made app"],
  ["📐", "AI designs it", "the data, the rules and who may do what"],
  ["🧪", "AI codes and tests it", "and fixes its own bugs, with no human help"],
  ["🚀", "You use it", "a live app with sample data, right in the page"],
];

const EXAMPLES: [string, string][] = [
  ["3D block world game", "A 3D block-building game: a world of hills and lakes where you mine glowing crystals, collect wood and build a castle tower 15 blocks high. Crystals are worth 20 points each."],
  ["Space shooter game", "A top-down space shooter game: my ship moves in all directions and fires lasers, alien drones chase me and get faster every 200 points, and shield batteries give an extra life."],
  ["Shop with checkout", "An online shop. Admins manage products with a price and stock. Customers sign up and place orders made of order items. Checking out an order reduces stock for every item, fails with 409 if any product has too little stock, and marks the order paid. Customers only ever see their own orders."],
  ["Agent orchestrator", "A multi-agent orchestration backend. Users register agents with a role (planner, worker, critic) and a status that moves idle → busy → idle or offline. Task graphs store a JSON workflow definition and move draft → running → done or failed. Execution logs belong to a task graph (deleted with it), may point at an agent, and stream live to a dashboard."],
  ["Clinic booking", "Hospital appointment booking. Admins manage departments and doctors. Patients log in and book appointments with a doctor at a start time; a doctor cannot have two appointments at the same time. Patients see and cancel only their own appointments."],
  ["Library loans", "Library loans. Librarians manage books with a number of copies. Members log in and borrow books: at most 3 open loans per member, and a book cannot be borrowed when no copy is left. Returning a loan frees the copy."],
];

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
  const cls = status === "succeeded" ? "bg-emerald-400" : status === "running" || waiting ? "animate-pulse bg-signal-400" : status ? "bg-rose-400" : "bg-ink-600";
  const text = status === "succeeded" ? "Working" : status === "running" ? "Building" : waiting ? "Waiting for your approval" : status ? "Needs attention" : "Not built";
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
  onCreate: (prompt: string, stack: string, plugins: string[], pluginsOff: string[], kind: Kind) => Promise<void>;
  onBlueprint: (id: string, prompt: string, stack: string) => Promise<void>;
  onOpen: (id: string) => void;
}) {
  const [blueprints, setBlueprints] = useState<Blueprint[]>([]);
  const [games, setGames] = useState<GameBlueprint[]>([]);
  const [kind, setKind] = useState<Kind>("auto");
  useEffect(() => {
    api.blueprints().then(setBlueprints, () => setBlueprints([]));
    api.gameBlueprints().then(setGames, () => setGames([]));
  }, []);
  const [prompt, setPrompt] = useState("");
  const [stack, setStack] = useState("fastapi");
  // Plugins are chosen by the agents; the user may force one on or off.
  const [force, setForce] = useState<Record<string, "on" | "off">>({});
  const [busy, setBusy] = useState(false);
  const [guided, setGuided] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
      await onCreate(prompt.trim(), stack, forced("on"), forced("off"), kind);
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  async function blueprint(b: { id: string; prompt: string }) {
    setBusy(true);
    setError(null);
    try {
      await onBlueprint(b.id, b.prompt, stack);
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-5 pb-20">
      <section className="blueprint -mx-5 rounded-b-3xl px-5 pb-12 pt-14 sm:pt-20">
        <h1 className="max-w-3xl font-display text-4xl font-bold leading-[1.08] tracking-tight text-ink-50 sm:text-6xl">
          Describe an app. Watch it get built, tested and fixed.
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-ink-300">
          Eight AI agents turn your words into a working web app (with a database, logins and automatic tests) or a browser game. They find their own bugs and repair them before you see it.
        </p>
        <ol className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="How it works">
          {HOW.map(([icon, title, text], i) => (
            <li key={title} className="flex gap-3 rounded-xl border border-ink-800 bg-ink-900/60 p-3">
              <span className="text-xl" aria-hidden>{icon}</span>
              <span>
                <span className="block text-sm font-medium text-ink-50">{i + 1}. {title}</span>
                <span className="block text-xs text-ink-400">{text}</span>
              </span>
            </li>
          ))}
        </ol>
        {guest && (
          <p className="mt-6 rounded-xl border border-signal-400/30 bg-signal-400/10 px-4 py-3 text-sm text-ink-200">
            You are a <span className="font-semibold text-signal-200">guest</span>: your builds use the fast AI model
            {config?.guest_runs_per_day ? `, up to ${config.guest_runs_per_day} a day` : ""}. The quickest way to see everything is a ready-made app below:
            it is ready in about a minute.
          </p>
        )}
        {blueprints.length > 0 && (
          <div className="mt-8">
            <div className="flex flex-wrap items-baseline gap-x-3">
              <h2 className="font-display text-lg text-ink-50">New here? Start with a ready-made app</h2>
              <span className="text-sm text-ink-400">Ready in about a minute, with sample data and every test passing.</span>
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {blueprints.map((b) => (
                <button
                  key={b.id}
                  disabled={busy}
                  onClick={() => blueprint(b)}
                  className="rounded-xl border border-ink-700 bg-ink-900/80 p-4 text-left hover:border-signal-400 disabled:opacity-50"
                >
                  <span className="block font-medium text-ink-50">{b.title}</span>
                  <span className="mt-1 block text-sm text-ink-400">{b.summary}</span>
                  <span className="mt-2 block text-xs text-signal-300">{b.entities} kinds of data · {b.actions} business rules · ~1 minute →</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {games.length > 0 && (
          <div className="mt-8">
            <div className="flex flex-wrap items-baseline gap-x-3">
              <h2 className="font-display text-lg text-ink-50">Or play something the AI built</h2>
              <span className="text-sm text-ink-400">Browser games on verified engines. The tester agent plays each one before you do.</span>
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {games.map((g) => (
                <button key={g.id} disabled={busy} onClick={() => blueprint(g)}
                  className="rounded-xl border border-ink-700 bg-gradient-to-b from-ink-800/80 to-ink-900/80 p-4 text-left hover:border-signal-400 disabled:opacity-50">
                  <span className="block text-2xl" aria-hidden>{GAME_ICON[g.id] ?? "🎮"}</span>
                  <span className="mt-1 block font-medium text-ink-50">{g.title}</span>
                  <span className="mt-1 block text-xs text-ink-400">{g.summary}</span>
                  <span className="mt-2 block text-xs text-signal-300">{g.kind} · play in ~30 s →</span>
                </button>
              ))}
            </div>
          </div>
        )}
        <h2 className="mt-10 font-display text-lg text-ink-50">Or describe your own app or game</h2>
        <form onSubmit={submit} className="mt-8 rounded-2xl border border-ink-600 bg-ink-900/95 p-3 shadow-[0_24px_60px_-30px_rgba(0,0,0,0.8)] focus-within:border-signal-400">
          <label htmlFor="prompt" className="sr-only">Describe your app</label>
          <textarea
            id="prompt"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && prompt.trim().length >= 10) submit(e);
            }}
            rows={4}
            placeholder={kind === "game" ? "A 3D island world where I mine crystals and build bridges…  or  a platformer with 3 levels and coins…"
              : "A booking app for a yoga studio: classes with a capacity, members who book and cancel, a waitlist when a class is full…"}
            className="w-full resize-none bg-transparent px-2 py-1.5 text-base leading-relaxed text-ink-50 outline-none placeholder:text-ink-500"
          />
          <div className="flex flex-wrap items-center gap-2 border-t border-ink-700 pt-3">
            <div role="radiogroup" aria-label="What to build" className="flex rounded-lg bg-ink-950 p-0.5">
              {(Object.keys(KIND_LABEL) as Kind[]).map((k) => (
                <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                  title={k === "auto" ? "A game when you describe one (levels, score, player…), otherwise a web app" : undefined}
                  className={`rounded-md px-3 py-1.5 text-sm ${kind === k ? "bg-ink-700 font-medium text-ink-50" : "text-ink-400 hover:text-ink-100"}`}>
                  {KIND_LABEL[k]}
                </button>
              ))}
            </div>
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
        {error && <p className="mt-3 text-sm text-rose-300">{error}</p>}
        {guided && <PromptBuilder onClose={() => setGuided(false)} onUse={(text) => { setPrompt(text); setGuided(false); }} />}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button onClick={() => setGuided(true)} className="rounded-full bg-signal-400/15 px-3 py-1 text-sm font-medium text-signal-200 hover:bg-signal-400/25">
            Build it step by step
          </button>
          <span className="text-sm text-ink-400">or try:</span>
          {EXAMPLES.map(([name, text]) => (
            <button
              key={name}
              onClick={() => setPrompt(text)}
              className="rounded-full border border-ink-700 bg-ink-900 px-3 py-1 text-sm text-ink-200 hover:border-ink-500 hover:text-ink-50"
            >
              {name}
            </button>
          ))}
        </div>
      </section>

      <section className="mt-12">
        <h2 className="font-display text-xl font-bold text-ink-50">Your projects</h2>
        {projects.length === 0 ? (
          <p className="mt-3 text-ink-400">Nothing yet. Pick a ready-made app or describe your own above, and it will appear here.</p>
        ) : (
          <ul className="mt-4 divide-y divide-ink-800 overflow-hidden rounded-2xl border border-ink-800">
            {projects.map((p) => (
              <li key={p.id}>
                <button onClick={() => onOpen(p.id)} className="grid w-full grid-cols-[1fr_auto] items-center gap-x-6 gap-y-1 bg-ink-900/60 px-5 py-4 text-left hover:bg-ink-800 sm:grid-cols-[1fr_120px_110px_130px]">
                  <span className="truncate font-medium text-ink-50">{p.name}</span>
                  <span className="text-sm text-ink-400 sm:order-none">{p.stack === "game" ? "🎮 Game" : config?.stacks.find((s) => s.name === p.stack)?.label ?? p.stack}</span>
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
