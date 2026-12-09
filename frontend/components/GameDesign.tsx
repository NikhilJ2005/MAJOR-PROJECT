"use client";

import { useState } from "react";
import { api, friendlyError, type GameSpec } from "@/lib/api";

const words = (s: string) => s.replace(/_/g, " ");

function Block({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-ink-800 bg-ink-900/60 p-5">
      <h3 className="font-medium text-ink-50">{title}</h3>
      {note && <p className="mt-0.5 text-xs text-ink-400">{note}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** A platformer level as a tiny map: walls, coins, enemies, spikes, the start and the exit. */
function LevelMap({ rows }: { rows: string[] }) {
  const colour: Record<string, string> = { "#": "#3d405b", C: "#ffd166", E: "#ef476f", "^": "#adb5bd", P: "#06d6a0", X: "#4cc9f0" };
  const cell = 6;
  return (
    <svg viewBox={`0 0 ${rows[0].length * cell} ${rows.length * cell}`} className="w-full rounded-lg bg-ink-950" role="img" aria-label="Level map">
      {rows.flatMap((row, y) => [...row].map((c, x) => colour[c] ? (
        <rect key={`${x},${y}`} x={x * cell} y={y * cell} width={cell} height={cell} fill={colour[c]} />
      ) : null))}
    </svg>
  );
}

/** The design of a game: what the Architect decided, and (during review) approve or ask for a change. */
export function GameDesign({ spec, runId, reviewing, onSent }: { spec: GameSpec; runId?: string | null; reviewing?: boolean; onSent?: () => void }) {
  const [change, setChange] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const v = spec.voxel;
  const a = spec.arcade;
  const goals = (v ? v.goals : a ? a.goals : []) ?? [];

  async function send(body: { instruction?: string }) {
    if (!runId) return;
    setBusy(true);
    setError(null);
    try {
      await api.approve(runId, body);
      onSent?.();
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      {reviewing && (
        <div className="rounded-xl border border-signal-400/40 bg-signal-400/5 p-4">
          <h2 className="font-display text-lg text-ink-50">Check the game&apos;s design before it is built</h2>
          <p className="mt-1 text-sm text-ink-300">Happy with it? Approve it. Want something different? Say so in words and the designer agent changes it.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button disabled={busy} onClick={() => send({})} className="rounded-lg bg-signal-400 px-4 py-2 font-semibold text-ink-950 hover:bg-signal-300 disabled:opacity-50">
              Approve and build
            </button>
            <input value={change} onChange={(e) => setChange(e.target.value)} placeholder="e.g. add lava blocks and make the tower 20 high"
              className="min-w-[240px] flex-1 rounded-lg border border-ink-700 bg-ink-950 px-3 py-2 text-sm text-ink-50 outline-none focus:border-signal-400" />
            <button disabled={busy || change.trim().length < 3} onClick={() => send({ instruction: change.trim() })}
              className="rounded-lg border border-ink-600 px-3 py-2 text-sm text-ink-100 hover:border-ink-400 disabled:opacity-40">
              Send to the designer
            </button>
          </div>
          {error && <p className="mt-2 text-sm text-rose-300">{error}</p>}
        </div>
      )}

      <div className="rounded-2xl border border-ink-800 bg-ink-900/60 p-5">
        <p className="text-xs uppercase tracking-wider text-signal-300">{v ? "3D block world" : `2D ${words(a?.preset ?? "arcade")}`}</p>
        <h2 className="mt-1 font-display text-2xl font-bold text-ink-50">{spec.title}</h2>
        {(spec.tagline || spec.description) && <p className="mt-1 text-ink-300">{spec.tagline || spec.description}</p>}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Block title="Goals" note="Reaching every goal wins the game. The tester agent checks each one can be reached.">
          <ul className="space-y-1.5 text-sm text-ink-200">
            {goals.map((g) => <li key={g.text}>🎯 {g.text}</li>)}
            {goals.length === 0 && <li className="text-ink-400">Free play: no goals.</li>}
          </ul>
        </Block>
        <Block title="Controls">
          <ul className="space-y-1 text-sm">
            {spec.controls.map((c) => (
              <li key={c.keys + c.action} className="flex gap-3">
                <kbd className="min-w-[96px] rounded-md border border-ink-600 bg-ink-950 px-2 py-0.5 text-center font-mono text-xs text-signal-200">{c.keys}</kbd>
                <span className="text-ink-300">{c.action}</span>
              </li>
            ))}
          </ul>
        </Block>
      </div>

      {v && (
        <Block title="The world" note={`${v.size_x} × ${v.size_z} blocks, ${v.size_y} high · ${words(v.terrain)} terrain${v.day_night ? " · day and night" : ""}${v.fly ? " · flying allowed" : ""}${v.creative ? " · unlimited blocks" : ""}`}>
          <div className="flex flex-wrap gap-2">
            {v.palette.map((b) => (
              <div key={b.name} className="flex items-center gap-2 rounded-lg bg-ink-950 px-2 py-1.5 text-xs text-ink-200" title={`${b.role}${b.breakable === false ? ", unbreakable" : ""}${b.glow ? ", glows" : ""}`}>
                <span className="h-5 w-5 rounded" style={{ background: b.color, boxShadow: b.glow ? `0 0 8px ${b.color}` : undefined }} />
                {words(b.name)} <span className="text-ink-500">{words(b.role)}</span>
              </div>
            ))}
          </div>
          {v.creatures.length > 0 && <p className="mt-3 text-xs text-ink-400">Creatures: {v.creatures.map((c) => `${c.count} ${words(c.name)}`).join(", ")}</p>}
        </Block>
      )}

      {a && (
        <Block title="What is in the game" note={`${a.width} × ${a.height} · ${a.lives} lives${a.trail ? " · the player grows a tail" : ""}`}>
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="flex items-center gap-3 rounded-lg bg-ink-950 p-2 text-sm">
              <span className="grid h-8 w-8 place-items-center rounded text-lg" style={{ background: a.player_look ? "transparent" : a.player_color }}>{a.player_look}</span>
              <span className="text-ink-100">you, the player</span>
            </div>
            {a.things.map((t) => (
              <div key={t.name} className="flex items-center gap-3 rounded-lg bg-ink-950 p-2 text-sm">
                <span className="grid h-8 w-8 place-items-center rounded text-lg" style={{ background: t.look ? "transparent" : t.color, borderRadius: t.shape === "circle" ? 999 : 6 }}>{t.look}</span>
                <span>
                  <span className="block text-ink-100">{words(t.name)} <span className="text-xs text-ink-500">{t.role}</span></span>
                  <span className="block text-xs text-ink-400">{words(t.behaviour)}{t.points ? ` · ${t.points} points` : ""}{t.spawn_every ? ` · a new one every ${t.spawn_every}s` : ""}</span>
                </span>
              </div>
            ))}
          </div>
          {a.preset === "platformer" && a.levels.length > 0 && (
            <div className="mt-4 space-y-2">
              {a.levels.map((rows, i) => (
                <div key={i}>
                  <p className="mb-1 text-xs text-ink-400">Level {i + 1}</p>
                  <LevelMap rows={rows} />
                </div>
              ))}
            </div>
          )}
        </Block>
      )}

      <Block title="The game's own rules" note="The only code the AI writes (rules.js). Everything else is a verified engine.">
        <ul className="space-y-1 text-sm text-ink-200">
          {spec.rules.map((r) => <li key={r}>• {r}</li>)}
          {spec.rules.length === 0 && <li className="text-ink-400">None: the goals above are the game.</li>}
        </ul>
      </Block>
    </div>
  );
}

/** How to play a generated game: controls, goals, and tips. */
export function GameGuide({ spec, phase, onClose }: { spec: GameSpec; phase: "building" | "ready"; onClose?: () => void }) {
  const goals = (spec.voxel ? spec.voxel.goals : spec.arcade ? spec.arcade.goals : []) ?? [];
  return (
    <div data-tour="guide" className="space-y-4 text-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-display text-base font-bold text-ink-50">{phase === "ready" ? `How to play ${spec.title}` : "While the agents build…"}</p>
          <p className="text-xs text-ink-400">{phase === "ready" ? "Click the game first so it gets your keys." : "here is how you will play it."}</p>
        </div>
        {onClose && <button onClick={onClose} className="rounded px-2 py-0.5 text-xs text-ink-400 hover:bg-ink-800 hover:text-ink-50">Hide</button>}
      </div>
      <div className="rounded-xl border border-signal-400/40 bg-signal-400/10 p-3">
        <p className="font-medium text-ink-50">Controls</p>
        <ul className="mt-2 space-y-1">
          {spec.controls.map((c) => (
            <li key={c.keys + c.action} className="flex gap-2">
              <kbd className="min-w-[86px] rounded border border-ink-600 bg-ink-950 px-1.5 text-center font-mono text-[11px] text-signal-200">{c.keys}</kbd>
              <span className="text-ink-200">{c.action}</span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="font-medium text-ink-50">Goals</p>
        <ul className="mt-1.5 space-y-1 text-ink-300">
          {goals.map((g) => <li key={g.text}>🎯 {g.text}</li>)}
          {goals.length === 0 && <li>Free play.</li>}
        </ul>
      </div>
      {spec.rules.length > 0 && (
        <div>
          <p className="font-medium text-ink-50">Twists</p>
          <ul className="mt-1.5 space-y-1 text-ink-300">{spec.rules.map((r) => <li key={r}>• {r}</li>)}</ul>
        </div>
      )}
      <div className="rounded-xl bg-ink-950 p-3 text-xs leading-5 text-ink-400">
        <p className="font-medium text-ink-200">Tips</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4">
          {spec.engine === "voxel" ? (
            <>
              <li>Click the world to look around with the mouse (Esc gives the mouse back), or drag to look.</li>
              <li>Your world saves itself in this browser.</li>
            </>
          ) : (
            <li>P pauses; M turns the sound on.</li>
          )}
          <li><span className="text-ink-200">Fullscreen</span> and <span className="text-ink-200">Open in new tab</span> give it the whole screen.</li>
          <li>Want a change? Ask in the chat, e.g. “add a second level” or “make the enemies faster”.</li>
          <li><span className="text-ink-200">Download code</span> gives you the game: it runs from any web server.</li>
        </ul>
      </div>
    </div>
  );
}
