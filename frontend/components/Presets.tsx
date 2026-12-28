"use client";

import { useEffect, useState } from "react";
import { EntityDiagram, StateMachines } from "@/components/DesignReview";
import { api, friendlyError, type Action, type Blueprint, type BlueprintDetail, type Entity, type Spec } from "@/lib/api";

const words = (name: string) => name.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/_/g, " ");
const lower = (name: string) => words(name).toLowerCase();
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const list = (items: string[]) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

/** "409 if the stock is too low" as a person would say it. */
const plain = (rule: string) => capital(rule.replace(/^\s*[45]\d\d\s+(if|unless|without|while|once|when|after)\b/i, "Refused $1"));

/** The ready-made apps: complete products, each with its architecture to look at before building. */
export function PresetGallery({ presets, onPick }: { presets: Blueprint[]; onPick: (p: Blueprint) => void }) {
  return (
    <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {presets.map((p) => (
        <li key={p.id}>
          <button onClick={() => onPick(p)} className="flex h-full w-full flex-col rounded-xl border border-ink-700 bg-ink-900/80 p-4 text-left transition hover:border-signal-400">
            <span className="text-2xl" aria-hidden>{p.icon}</span>
            <span className="mt-2 block font-medium text-ink-50">{p.title}</span>
            <span className="mt-1 block flex-1 text-sm text-ink-300">{p.summary}</span>
            <span className="mt-3 block text-xs text-ink-400">{p.roles.length} roles · {p.entities} tables · {p.actions} actions</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

type Tab = "overview" | "architecture" | "access" | "rules";
const TABS: [Tab, string][] = [["overview", "Overview"], ["architecture", "Architecture"], ["access", "Who can do what"], ["rules", "Rules and tests"]];

/** One ready-made app: what it does, how it is built, who may do what, and which rules are tested. */
export function PresetDetail({
  preset, stacks, busy, error, onBuild, onAdapt, onClose,
}: {
  preset: Blueprint;
  stacks: { name: string; label: string }[];
  busy: boolean;
  error: string | null;
  onBuild: (stack: string, review: boolean) => void;
  onAdapt: (prompt: string) => void;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<BlueprintDetail | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [stack, setStack] = useState("fastapi");
  useEffect(() => {
    api.blueprint(preset.id).then(setDetail, (e) => setFailed(friendlyError(e)));
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [preset.id, onClose]);
  const spec = detail?.spec;
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-black/70 p-3 sm:p-6" onClick={onClose}>
      <div role="dialog" aria-label={preset.title} onClick={(e) => e.stopPropagation()} className="flex max-h-full w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-ink-700 bg-ink-900 shadow-2xl">
        <div className="flex items-start gap-4 border-b border-ink-800 px-6 pb-0 pt-5">
          <span className="text-3xl" aria-hidden>{preset.icon}</span>
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-2xl font-bold text-ink-50">{preset.title}</h2>
            <p className="mt-1 text-sm text-ink-200">{preset.summary}</p>
            <div role="tablist" aria-label="About this app" className="-mb-px mt-4 flex gap-5 overflow-x-auto whitespace-nowrap text-sm">
              {TABS.map(([key, label]) => (
                <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                  className={`border-b-2 pb-2.5 ${tab === key ? "border-signal-400 font-medium text-ink-50" : "border-transparent text-ink-300 hover:text-ink-50"}`}>{label}</button>
              ))}
            </div>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded px-2 py-1 text-ink-300 hover:text-ink-50">✕</button>
        </div>
        <div role="tabpanel" className="min-h-[320px] flex-1 overflow-y-auto px-6 py-5">
          {failed && <p className="text-sm text-rose-300">{failed}</p>}
          {!spec && !failed && <p className="text-sm text-ink-300">Loading the design…</p>}
          {spec && tab === "overview" && <Overview preset={preset} spec={spec} />}
          {spec && tab === "architecture" && <Structure spec={spec} />}
          {spec && tab === "access" && <Access spec={spec} />}
          {spec && tab === "rules" && <Rules spec={spec} tests={detail.rule_tests} />}
        </div>
        <div className="border-t border-ink-800 bg-ink-950/60 px-6 py-4">
          {error && <p className="mb-3 text-sm text-rose-300">{error}</p>}
          <div className="flex flex-wrap items-center gap-3">
            <button disabled={busy} onClick={() => onBuild(stack, false)} className="rounded-lg bg-signal-400 px-5 py-2.5 font-semibold text-ink-950 hover:bg-signal-300 disabled:opacity-40">
              {busy ? "Starting…" : "Build this app"}
            </button>
            <button disabled={busy} onClick={() => onBuild(stack, true)} title="The build waits until you have changed and approved the design"
              className="rounded-lg border border-ink-600 px-4 py-2.5 text-sm text-ink-50 hover:border-ink-400 disabled:opacity-40">
              Customise first
            </button>
            <button onClick={() => onAdapt(preset.prompt)} className="px-2 text-sm text-ink-300 hover:text-ink-50">Copy to my own prompt</button>
            <label className="ml-auto flex items-center gap-2 text-xs text-ink-300">Built with
              <select value={stack} onChange={(e) => setStack(e.target.value)} className="rounded-md border border-ink-700 bg-ink-900 px-2 py-1.5 text-sm text-ink-100">
                {stacks.map((s) => <option key={s.name} value={s.name}>{s.label}</option>)}
              </select>
            </label>
          </div>
        </div>
      </div>
    </div>
  );
}

function Overview({ preset, spec }: { preset: Blueprint; spec: Spec }) {
  return (
    <div className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
      <div>
        <p className="leading-relaxed text-ink-100">{preset.prompt}</p>
        <h3 className="mt-6 text-sm font-medium text-ink-50">What makes it more than a form</h3>
        <ul className="mt-2 space-y-2 text-sm text-ink-200">
          {preset.highlights.map((h) => <li key={h} className="flex gap-2"><span className="text-emerald-400" aria-hidden>✓</span>{h}</li>)}
        </ul>
      </div>
      <div className="space-y-5">
        <div>
          <h3 className="text-sm font-medium text-ink-50">Who uses it</h3>
          <ul className="mt-2 space-y-1.5 text-sm">
            {(spec.roles ?? []).map((r) => (
              <li key={r.name} className="text-ink-200"><span className="font-medium text-ink-50">{capital(words(r.name))}</span> {r.description}{r.self_signup === false && <span className="text-ink-400"> (given by an admin)</span>}</li>
            ))}
            <li className="text-ink-200"><span className="font-medium text-ink-50">Admin</span> sees and does everything</li>
          </ul>
        </div>
        <div>
          <h3 className="text-sm font-medium text-ink-50">What you get</h3>
          <p className="mt-2 text-sm leading-relaxed text-ink-200">
            A running web app with sample data and a login for every role, the full source code, a database with migrations, and tests of every rule.
          </p>
        </div>
      </div>
    </div>
  );
}

function Structure({ spec }: { spec: Spec }) {
  return (
    <div className="space-y-6">
      <section>
        <h3 className="text-sm font-medium text-ink-50">How the data connects</h3>
        <p className="mb-2 text-xs text-ink-300">Every box is a table. A line joins a yellow field to the table it points to.</p>
        <EntityDiagram spec={spec} />
      </section>
      <StateMachines spec={spec} />
      <section>
        <h3 className="text-sm font-medium text-ink-50">How it is built</h3>
        <p className="mt-1 text-sm leading-relaxed text-ink-200">
          A React app talks to a Python API, which checks the login, the role and the rules before it changes the database. Actions that change several
          records run in one transaction: either everything happens, or nothing does.
        </p>
      </section>
    </div>
  );
}

function seenBy(e: Entity, spec: Spec): string {
  if (e.write_access !== "owner") return "Everyone who is logged in";
  const staff = (spec.roles ?? []).filter((r) => r.self_signup === false).map((r) => r.name);
  // Staff who work with a row also see the row it belongs to: the patient of an appointment (agent/codegen.py staff_roles).
  const tables = new Set([e.name]);
  for (const name of tables) for (const c of spec.entities) if (c.write_access === "owner" && c.fields.some((f) => f.references === name)) tables.add(c.name);
  const named = new Set([
    ...spec.entities.filter((x) => tables.has(x.name)).flatMap((x) => x.write_roles ?? []),
    ...(spec.actions ?? []).filter((a) => tables.has(a.entity)).flatMap((a) => a.roles ?? []),
  ]);
  const who = staff.filter((r) => named.has(r)).map((r) => capital(words(r)));
  return `The person it belongs to${who.length ? `, ${list(who)}` : ""}`;
}

function changedBy(e: Entity): string {
  if (e.write_access === "admin") return "Admins";
  if (e.write_roles?.length) return list(e.write_roles.map((r) => capital(words(r))));
  return e.write_access === "owner" ? "The person it belongs to" : "Everyone who is logged in";
}

function Access({ spec }: { spec: Spec }) {
  const roles = (spec.roles ?? []).map((r) => r.name);
  const may = (a: Action, role: string) => !a.admin_only && (!a.roles?.length || a.roles.includes(role));
  return (
    <div className="space-y-7">
      <section>
        <h3 className="text-sm font-medium text-ink-50">Who sees which records</h3>
        <div className="mt-2 overflow-x-auto rounded-xl border border-ink-800">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-ink-800 text-xs text-ink-300"><tr><th className="px-3 py-2 font-medium">Records</th><th className="px-3 py-2 font-medium">Seen by</th><th className="px-3 py-2 font-medium">Added and edited by</th></tr></thead>
            <tbody>{spec.entities.map((e) => (
              <tr key={e.name} className="border-b border-ink-800/60 last:border-0">
                <td className="px-3 py-2 font-medium text-ink-50">{capital(lower(e.name))}{e.write_access === "owner" && <span className="ml-2 rounded bg-violet-500/15 px-1.5 py-0.5 text-[11px] text-violet-300">private</span>}</td>
                <td className="px-3 py-2 text-ink-200">{seenBy(e, spec)}</td>
                <td className="px-3 py-2 text-ink-200">{changedBy(e)}</td>
              </tr>))}</tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-ink-300">Admins can see and change everything. Other people’s private records look as if they do not exist.</p>
      </section>
      <section>
        <h3 className="text-sm font-medium text-ink-50">Who may do what</h3>
        <div className="mt-2 overflow-x-auto rounded-xl border border-ink-800">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-ink-800 text-xs text-ink-300"><tr><th className="px-3 py-2 font-medium">Action</th>{roles.map((r) => <th key={r} className="px-3 py-2 text-center font-medium">{capital(words(r))}</th>)}</tr></thead>
            <tbody>{(spec.actions ?? []).map((a) => (
              <tr key={`${a.entity}.${a.name}`} className="border-b border-ink-800/60 last:border-0">
                <td className="px-3 py-2"><span className="font-medium text-ink-50">{capital(words(a.name))}</span> <span className="text-ink-300">on {lower(a.entity)}</span></td>
                {roles.map((r) => <td key={r} className={`px-3 py-2 text-center ${may(a, r) ? "text-emerald-300" : "text-ink-500"}`}>{may(a, r) ? <span aria-label="yes">✓</span> : <span aria-label="no">–</span>}</td>)}
              </tr>))}</tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function Rules({ spec, tests }: { spec: Spec; tests: string[] }) {
  return (
    <div className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
      <ul className="space-y-3">
        {(spec.actions ?? []).filter((a) => a.rules?.length).map((a) => (
          <li key={`${a.entity}.${a.name}`} className="rounded-xl border border-ink-800 p-3.5">
            <p className="text-sm"><span className="font-medium text-ink-50">{capital(words(a.name))}</span> <span className="text-ink-300">{a.description}</span></p>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-sm text-ink-200">{a.rules!.map((r) => <li key={r}>{plain(r)}</li>)}</ul>
          </li>
        ))}
      </ul>
      <div>
        <h3 className="text-sm font-medium text-ink-50">Tested on every build</h3>
        <p className="mt-1 text-xs text-ink-300">These business-rule tests come with the app, next to the standard ones for logins, permissions and wrong input.</p>
        <ul className="mt-3 space-y-2 text-sm text-ink-200">
          {tests.map((t) => <li key={t} className="flex gap-2"><span className="text-emerald-400" aria-hidden>✓</span>{capital(t)}</li>)}
        </ul>
      </div>
    </div>
  );
}
