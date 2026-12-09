"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Architecture } from "@/components/Architecture";
import { AgentSteps, BuildMeter, BuildTimeBreakdown, deriveSteps, explainStop } from "@/components/AgentSteps";
import { AppGuide } from "@/components/AppGuide";
import { GameDesign } from "@/components/GameDesign";
import { HealingPanel } from "@/components/HealingPanel";
import { DeployButton } from "@/components/DeployPanel";
import { DesignReview } from "@/components/DesignReview";
import { Files } from "@/components/Files";
import { LiveCode } from "@/components/LiveCode";
import { StatusDot } from "@/components/Home";
import { BugsAndHealing, Empty } from "@/components/Ledger";
import { Tests } from "@/components/Tests";
import { Tour, WORKSPACE_TOUR } from "@/components/Tour";
import { API, api, friendlyError, gameOf, type GameSpec, type ProjectDetail, type ServerConfig, type Snapshot, type Version } from "@/lib/api";
import { useRun } from "@/lib/useRun";

type Tab = "Live" | "Preview" | "Code" | "Design" | "Tests" | "Quality" | "Summary";
type View = "simple" | "engineer";
// Simple view is for anyone; Engineer view adds the code, the tests and every fix, as they are.
const TABS: Record<View, Tab[]> = {
  simple: ["Preview", "Design", "Summary"],
  engineer: ["Live", "Preview", "Code", "Design", "Tests", "Quality"],
};
const TAB_LABEL: Record<View, Partial<Record<Tab, string>>> = {
  simple: { Preview: "App", Summary: "What happened" },
  engineer: { Live: "Live code", Preview: "App" },
};
const VIEW_KEY = "vibestack-view";

// Display preferences, kept in this browser. (The workspace only renders in the browser, never on a server.)
function readPref(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writePref(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

export function Workspace({ projectId, onHome, config }: { projectId: string; onHome: () => void; config: ServerConfig | null }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [chosenTab, setChosenTab] = useState<Tab>("Preview");
  const [leftReview, setLeftReview] = useState<string | null>(null);
  const [view, setViewState] = useState<View>(() => (readPref(VIEW_KEY) === "engineer" ? "engineer" : "simple"));
  const [celebrate, setCelebrate] = useState<string | null>(null); // the run that just finished successfully
  const setView = (v: View) => {
    setViewState(v);
    writePref(VIEW_KEY, v);
  };

  const load = useCallback(async () => {
    const p = await api.project(projectId);
    setProject(p);
    return p;
  }, [projectId]);

  useEffect(() => {
    (async () => {
      const p = await load();
      const latest = p.versions[p.versions.length - 1];
      setSelected((s) => s ?? (latest?.status === "running" ? latest.run_id : p.current_run_id ?? latest?.run_id ?? null));
      if (latest?.status === "running") setChosenTab(readPref(VIEW_KEY) === "engineer" ? "Live" : "Preview");
    })();
  }, [load]);

  const running = project?.versions.find((v) => v.status === "running") ?? null;
  const live = useRun(running?.run_id ?? null, async () => {
    const p = await load();
    const latest = p.versions[p.versions.length - 1];
    setSelected(latest?.run_id ?? null);
    setChosenTab("Preview");
    if (latest?.status === "succeeded") setCelebrate(latest.run_id);
  });
  const shown = useRun(selected === running?.run_id ? null : selected);
  const snap = selected === running?.run_id ? live.snap : shown.snap;
  const reviewing = live.snap?.status === "awaiting_approval" && selected === running?.run_id;
  const [stopRequested, setStopRequested] = useState<string | null>(null);
  const stopping = !!running && (stopRequested === running.run_id ||
    live.events.some((e) => e.type === "status" && e.status === "stopping"));
  // While the build waits for the user's approval, open the design, unless they picked another tab since.
  const wanted = reviewing && leftReview !== running?.run_id ? "Design" : chosenTab;
  const tab: Tab = TABS[view].includes(wanted) ? wanted : "Preview";
  const setTab = (t: Tab) => {
    setChosenTab(t);
    if (reviewing) setLeftReview(running?.run_id ?? null);
  };

  async function send(prompt: string, mode: "edit" | "fix" = "edit") {
    const { run_id } = await api.message(projectId, prompt, mode);
    setTab(view === "engineer" ? "Live" : "Preview");
    await load();
    setSelected(run_id);
  }

  async function restore(runId: string) {
    await api.restore(projectId, runId);
    await load();
  }

  if (!project) return <div className="grid h-[calc(100vh-56px)] place-items-center text-ink-400">Opening project…</div>;

  return (
    <div className="grid h-[calc(100vh-56px)] grid-cols-1 lg:grid-cols-[400px_minmax(0,1fr)]">
      <ChatPanel
        project={project}
        selected={selected}
        onSelect={setSelected}
        onSend={send}
        onRestore={restore}
        onHome={onHome}
        liveSteps={running ? deriveSteps(live.events, live.snap) : null}
        selectedSnap={snap}
        plain={view === "simple"}
      />
      <Tour steps={WORKSPACE_TOUR} />
      <section className="flex min-h-0 flex-col border-l border-ink-800 bg-ink-900/40">
        <div data-tour="tabs" className="flex flex-wrap items-center gap-1 border-b border-ink-800 px-3">
          {TABS[view].map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`-mb-px border-b-2 px-3 py-3 text-sm ${tab === t ? "border-signal-400 font-medium text-ink-50" : "border-transparent text-ink-400 hover:text-ink-100"}`}
            >
              {TAB_LABEL[view][t] ?? t}
              {t === "Design" && reviewing && <span className="ml-1.5 inline-block h-2 w-2 animate-pulse rounded-full bg-signal-400" aria-label="waiting for your approval" />}
              {t === "Quality" && (snap?.bugs?.length ?? 0) > 0 && <span className="ml-1.5 rounded-full bg-signal-400/20 px-1.5 text-xs text-signal-300">{snap?.bugs?.length}</span>}
            </button>
          ))}
          <div className="ml-auto flex items-center gap-2 py-1.5">
            <div role="radiogroup" aria-label="How much detail" className="flex rounded-lg bg-ink-950 p-0.5 text-xs"
              title="Simple view is for anyone. Engineer view adds the generated code, the test results and every fix.">
              {(["simple", "engineer"] as const).map((v) => (
                <button key={v} role="radio" aria-checked={view === v} onClick={() => setView(v)}
                  className={`rounded-md px-2.5 py-1 ${view === v ? "bg-ink-700 font-medium text-ink-50" : "text-ink-400 hover:text-ink-100"}`}>
                  {v === "simple" ? "Simple view" : "Engineer view"}
                </button>
              ))}
            </div>
            {running && (
              <button
                disabled={stopping}
                onClick={() => {
                  if (!confirm("Stop this build? The last finished step is kept.")) return;
                  setStopRequested(running.run_id);
                  api.cancel(running.run_id).then(live.refresh, () => setStopRequested(null));
                }}
                className="rounded-lg border border-ink-700 px-3 py-1.5 text-sm text-ink-300 hover:border-rose-400 hover:text-rose-200 disabled:cursor-wait disabled:opacity-70"
              >
                {stopping ? "Stopping…" : "Stop"}
              </button>
            )}
            <DeployButton
              projectId={projectId}
              currentRunId={project.current_run_id}
              canDeploy={project.versions.some((v) => v.run_id === project.current_run_id && v.status === "succeeded")}
            />
            {snap?.has_artifact && selected && (
              <a href={api.downloadUrl(selected)} className="rounded-lg border border-ink-700 px-3 py-1.5 text-sm text-ink-100 hover:border-ink-500">
                Download code
              </a>
            )}
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto">
          {tab === "Preview" && (
            <PreviewPane
              runId={selected}
              snap={snap}
              demo={config?.demo_login}
              celebrate={celebrate === selected}
              onCelebrated={() => setCelebrate(null)}
            />
          )}
          {tab === "Live" && (
            <div className="flex h-full min-h-0 flex-col">
              {selected === running?.run_id && (
                <div className="max-h-[45%] shrink-0 overflow-y-auto border-b border-ink-800 p-3 empty:hidden">
                  <HealingPanel events={live.events} snap={live.snap} running stopping={stopping} compact />
                </div>
              )}
              <div className="min-h-0 flex-1">
                <LiveCode
                  live={selected === running?.run_id ? live.live : {}}
                  events={selected === running?.run_id ? live.events : []}
                  running={selected === running?.run_id}
                />
              </div>
            </div>
          )}
          <div className={tab === "Preview" || tab === "Live" ? "hidden" : "p-5"}>
            {tab === "Summary" && <WhatHappened snap={snap} onEngineer={() => { setView("engineer"); setChosenTab("Quality"); }} />}
            {tab === "Code" && selected && <Files runId={selected} files={snap?.files ?? []} version={snap?.ledger?.length ?? 0} />}
            {tab === "Design" && gameOf(snap?.spec) ? (
              <GameDesign spec={gameOf(snap?.spec)!} runId={selected} reviewing={reviewing}
                onSent={() => { live.refresh(); setTab(view === "engineer" ? "Live" : "Preview"); }} />
            ) : tab === "Design" &&
              (reviewing && snap?.spec && selected ? (
                <DesignReview key={JSON.stringify(snap.spec)} runId={selected} spec={snap.spec} onSent={() => { live.refresh(); setTab(view === "engineer" ? "Live" : "Preview"); }} />
              ) : snap?.spec ? (
                <Architecture spec={snap.spec} plan={snap.file_plan} plugins={snap.plugin_choices} />
              ) : (
                <Empty text="The plan for your app (its data, rules and who may do what) appears here as soon as the designer agent finishes it." />
              ))}
            {tab === "Tests" && (
              <div className="space-y-4">
                <HealingPanel
                  events={selected === running?.run_id ? live.events : []}
                  snap={snap}
                  running={selected === running?.run_id}
                  stopping={stopping}
                />
                <Tests validation={snap?.validation} report={snap?.report} files={snap?.files ?? []} />
              </div>
            )}
            {tab === "Quality" && (
              <BugsAndHealing entries={snap?.ledger ?? []} bugs={snap?.bugs ?? []} notes={snap?.review ?? []} done={snap?.status !== "running"} stopReason={snap?.stop_reason} />
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------- the conversation

function ChatPanel({
  project, selected, onSelect, onSend, onRestore, onHome, liveSteps, selectedSnap, plain,
}: {
  project: ProjectDetail;
  selected: string | null;
  onSelect: (id: string) => void;
  onSend: (prompt: string, mode?: "edit" | "fix") => Promise<void>;
  onRestore: (id: string) => Promise<void>;
  onHome: () => void;
  liveSteps: ReturnType<typeof deriveSteps> | null;
  selectedSnap: Snapshot | null;
  plain: boolean;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const busy = project.versions.some((v) => v.status === "running");
  const canEdit = project.versions.length > 0 && !busy;
  const latest = project.versions[project.versions.length - 1];
  const lastFailed = !busy && !!latest && latest.status !== "succeeded";

  const progress = liveSteps?.map((s) => s.state).join() ?? "";
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [project.versions.length, progress]);

  async function send(prompt: string, mode: "edit" | "fix" = "edit") {
    setError(null);
    try {
      await onSend(prompt, mode);
      setText("");
    } catch (err) {
      setError(friendlyError(err));
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    send(text.trim());
  }

  return (
    <aside data-tour="chat" className="flex min-h-0 flex-col bg-ink-950">
      <div className="flex items-center gap-2 border-b border-ink-800 px-4 py-3">
        <button onClick={onHome} className="text-sm text-ink-400 hover:text-ink-50" aria-label="All projects">All projects</button>
        <span className="text-ink-600">/</span>
        <span className="truncate font-medium text-ink-50">{project.name}</span>
        <ProjectRules project={project} />
      </div>
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-5">
        {project.versions.map((v) => (
          <Message
            key={v.run_id}
            version={v}
            isCurrent={v.run_id === project.current_run_id}
            isSelected={v.run_id === selected}
            steps={v.status === "running" ? liveSteps : v.run_id === selected ? deriveSteps([], selectedSnap) : null}
            snap={v.run_id === selected ? selectedSnap : null}
            onSelect={() => onSelect(v.run_id)}
            onRestore={() => onRestore(v.run_id)}
            plain={plain}
          />
        ))}
        <div ref={end} />
      </div>
      <form data-tour="composer" onSubmit={submit} className="border-t border-ink-800 p-3">
        {lastFailed && (
          <div className="mb-2 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => send("Keep fixing the current version.", "fix")}
              title="Continue healing this version's code: no new design, no new code"
              className="rounded-full bg-signal-400 px-3 py-1 text-sm font-semibold text-ink-950 hover:bg-signal-300"
            >
              Keep fixing
            </button>
            <button
              type="button"
              onClick={() => send("Rebuild this app from its design and fix whatever stopped it.")}
              title="Write the business logic again from the same design"
              className="rounded-full border border-ink-600 px-3 py-1 text-sm text-ink-200 hover:border-ink-400 hover:text-ink-50"
            >
              Rebuild from scratch
            </button>
          </div>
        )}
        <div className="rounded-xl border border-ink-700 bg-ink-900 p-2 focus-within:border-signal-400">
          <label htmlFor="followup" className="sr-only">Ask for a change</label>
          <textarea
            id="followup"
            rows={2}
            value={text}
            disabled={!canEdit}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && text.trim().length >= 3 && canEdit) submit(e);
            }}
            placeholder={busy ? "The agents are working…" : lastFailed ? "Describe a change, or press Keep fixing" : "Ask for a change, e.g. “add product reviews with a 1–5 rating”"}
            className="w-full resize-none bg-transparent px-1.5 py-1 text-sm text-ink-50 outline-none placeholder:text-ink-500 disabled:opacity-60"
          />
          <div className="flex items-center justify-between">
            <span className="px-1.5 text-xs text-ink-500">Enter to send, Shift+Enter for a new line</span>
            <button disabled={!canEdit || text.trim().length < 3} className="rounded-lg bg-signal-400 px-3 py-1.5 text-sm font-semibold text-ink-950 disabled:opacity-40">
              Send
            </button>
          </div>
        </div>
        {error && <p className="mt-2 text-sm text-rose-300">{error}</p>}
      </form>
    </aside>
  );
}

/** Rules every agent follows on every build of this project (like a knowledge file). */
function ProjectRules({ project }: { project: ProjectDetail }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(project.instructions ?? "");
  const [saved, setSaved] = useState(project.instructions ?? "");
  return (
    <div className="relative ml-auto">
      <button onClick={() => setOpen((o) => !o)} className="rounded-md px-2 py-1 text-xs text-ink-400 hover:bg-ink-800 hover:text-ink-50">
        Rules{saved ? " ✓" : ""}
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-2 w-80 rounded-xl border border-ink-700 bg-ink-900 p-3 shadow-2xl">
          <p className="text-sm font-medium text-ink-100">Project rules</p>
          <p className="mb-2 text-xs text-ink-400">Every agent follows these on every build of this project.</p>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={6}
            placeholder={"Prices are in cents.\nUse British English in the app.\nOnly admins may delete invoices."}
            className="w-full resize-none rounded-lg border border-ink-700 bg-ink-950 p-2 text-sm text-ink-100 outline-none focus:border-ink-500"
          />
          <div className="mt-2 flex justify-end gap-2">
            <button onClick={() => setOpen(false)} className="px-2 text-sm text-ink-400 hover:text-ink-100">Close</button>
            <button
              disabled={text === saved}
              onClick={async () => {
                await api.setRules(project.id, text);
                setSaved(text);
                setOpen(false);
              }}
              className="rounded-lg bg-signal-400 px-3 py-1 text-sm font-semibold text-ink-950 disabled:opacity-40"
            >
              Save rules
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function Message({
  version, isCurrent, isSelected, steps, snap, onSelect, onRestore, plain,
}: {
  version: Version;
  isCurrent: boolean;
  isSelected: boolean;
  steps: ReturnType<typeof deriveSteps> | null;
  snap: Snapshot | null;
  onSelect: () => void;
  onRestore: () => void;
  plain: boolean;
}) {
  const seconds = version.finished_at ? version.finished_at - version.created_at : null;
  const changes = snap?.changes;
  return (
    <div className="space-y-2">
      <div className="ml-8 max-h-64 overflow-y-auto whitespace-pre-line rounded-2xl rounded-tr-sm bg-ink-800 px-4 py-2.5 text-sm leading-relaxed text-ink-50">{version.prompt}</div>
      <div
        className={`rounded-2xl rounded-tl-sm border px-4 py-3 ${isSelected ? "border-ink-600 bg-ink-900" : "border-ink-800 bg-ink-900/50"}`}
      >
        <div className="flex items-center gap-2">
          <button onClick={onSelect} className="font-display font-bold text-ink-50 hover:text-signal-300">Version {version.version}</button>
          <StatusDot status={isSelected && snap?.status === "awaiting_approval" ? snap.status : version.status} />
          {isCurrent && <span className="rounded-full bg-ink-700 px-2 py-0.5 text-xs text-ink-200">current</span>}
          {!isCurrent && version.status === "succeeded" && (
            <button onClick={onRestore} className="ml-auto text-xs text-ink-400 hover:text-signal-300">Make current</button>
          )}
        </div>
        {version.status !== "running" && (
          <p className="mt-1 text-sm text-ink-300">
            {version.status === "succeeded" ? "Built and tested" : "Stopped before it worked"}
            {seconds != null && ` in ${Math.round(seconds)}s`}
            {(version.bugs_found ?? 0) > 0 && `. The agents found ${version.bugs_found} bug${version.bugs_found === 1 ? "" : "s"} and fixed ${version.bugs_fixed}`}
            .
          </p>
        )}
        {snap && version.status !== "running" && version.status !== "succeeded" && (
          <FailureSummary snap={snap} />
        )}
        {changes && (changes.added.length + changes.changed.length + changes.removed.length > 0) && (
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
            {changes.added.map((n) => <span key={n} className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-300">+ {n}</span>)}
            {changes.changed.map((n) => <span key={n} className="rounded bg-signal-400/15 px-1.5 py-0.5 text-signal-300">~ {n}</span>)}
            {changes.removed.map((n) => <span key={n} className="rounded bg-rose-500/15 px-1.5 py-0.5 text-rose-300">− {n}</span>)}
          </div>
        )}
        {snap && isSelected && <BuildMeter snap={snap} startedAt={version.created_at} finishedAt={version.finished_at} />}
        {snap && isSelected && version.status !== "running" && <BuildTimeBreakdown timings={snap.timings} />}
        {snap?.options?.fast && isSelected && (
          <p className="mt-1 text-[11px] text-ink-500" title="Guest builds use the quick AI model for every step, so they finish sooner.">Fast mode (guest)</p>
        )}
        {steps && (
          <div className="mt-3">
            <AgentSteps steps={steps} compact={version.status !== "running"} plain={plain} />
          </div>
        )}
        {!steps && (
          <button onClick={onSelect} className="mt-1 text-xs text-ink-400 hover:text-ink-100">Show what the agents did</button>
        )}
      </div>
    </div>
  );
}

/** Why a version stopped, in plain words: the open problems first, the log behind "Details". */
function FailureSummary({ snap }: { snap: Snapshot }) {
  const open = (snap.bugs ?? []).filter((b) => !b.fixed).slice(0, 3);
  return (
    <div className="mt-2 rounded-lg border border-rose-400/30 bg-rose-500/5 px-3 py-2 text-sm">
      {snap.stop_reason && <p className="text-rose-200">Stopped: {snap.stop_reason}</p>}
      {explainStop(snap.stop_reason, snap.error_class) && <p className="mt-1 text-ink-200">{explainStop(snap.stop_reason, snap.error_class)}</p>}
      {open.length > 0 && (
        <ul className="mt-1 space-y-1 text-ink-200">
          {open.map((b) => (
            <li key={b.id} className="truncate" title={b.detail}>
              <span className="text-ink-400">{b.found_by}:</span> <span className="font-mono text-xs">{b.detail}</span>
            </li>
          ))}
        </ul>
      )}
      {snap.validation?.log && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs text-ink-400 hover:text-ink-100">Technical details</summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-ink-400">{snap.validation.log.slice(-2000)}</pre>
        </details>
      )}
      <p className="mt-1 text-xs text-ink-400">Press Keep fixing to continue on this code, or describe a change.</p>
    </div>
  );
}

// ---------------------------------------------------------------------------- what happened (plain words)

const FOUND_BY_PLAIN: Record<string, string> = {
  "static checker": "the safety scan",
  "contract tests": "the standard tests",
  "edge-case tests": "the tricky-case tests",
  "rule tests": "the business-rule tests",
  "frontend check": "the screen-to-server check",
};

/** The build explained for someone who does not read code. */
function WhatHappened({ snap, onEngineer }: { snap: Snapshot | null; onEngineer: () => void }) {
  if (!snap?.spec) return <Empty text="A plain-English summary of the build appears here once the agents have a design." />;
  const game = gameOf(snap.spec);
  if (game) return <GameSummary snap={snap} game={game} onEngineer={onEngineer} />;
  const spec = snap.spec;
  const bugs = snap.bugs ?? [];
  const fixed = bugs.filter((b) => b.fixed).length;
  const ok = snap.status === "succeeded";
  const running = snap.status === "running" || snap.status === "awaiting_approval";
  const rules = (spec.actions ?? []).length;
  const card = "rounded-2xl border border-ink-800 bg-ink-900/60 p-5";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className={card}>
        <p className="font-display text-xl font-bold text-ink-50">
          {running ? "The agents are building your app…" : ok ? "Your app was built and every test passed." : "The agents could not finish this version."}
        </p>
        <p className="mt-1 text-sm text-ink-300">
          {spec.description || `An app called ${spec.project_name.replace(/_/g, " ")}.`}
        </p>
        {!running && !ok && snap.stop_reason && <p className="mt-2 text-sm text-ink-300">{explainStop(snap.stop_reason, snap.error_class) || snap.stop_reason}</p>}
      </div>

      <div className={card}>
        <p className="font-medium text-ink-50">What the agents built</p>
        <ul className="mt-2 space-y-1.5 text-sm text-ink-300">
          <li>
            <span className="text-ink-100">{spec.entities.length} kinds of data</span>: {spec.entities.map((e) => e.name.replace(/(?<=[a-z])(?=[A-Z])/g, " ")).join(", ")}.
          </li>
          {rules > 0 && <li><span className="text-ink-100">{rules} business rule{rules === 1 ? "" : "s"}</span>, such as “{((spec.actions ?? [])[0].description || (spec.actions ?? [])[0].name.replace(/_/g, " ")).replace(/\.$/, "")}”.</li>}
          {spec.auth !== false && <li><span className="text-ink-100">Logins and permissions</span>: users only change what they are allowed to.</li>}
          {(spec.roles ?? []).length > 0 && <li><span className="text-ink-100">User types</span>: {(spec.roles ?? []).map((r) => r.name.replace(/_/g, " ")).join(", ")}.</li>}
          <li><span className="text-ink-100">A full web app</span>: screens, a database with sample data, automatic tests and a deployable package.</li>
        </ul>
      </div>

      <div className={card}>
        <p className="font-medium text-ink-50">How it was checked</p>
        <p className="mt-1 text-sm text-ink-300">
          The app was started in a locked-down sandbox and tried the way a user would: creating records, breaking the rules on purpose, and
          trying to read other people’s data.
        </p>
        <p className="mt-3 text-sm text-ink-300">
          {bugs.length === 0
            ? running ? "No problems found so far." : "No problems were found: it worked on the first try."
            : `The agents found ${bugs.length} problem${bugs.length === 1 ? "" : "s"} on their own and fixed ${fixed}, with no human help.`}
        </p>
        {bugs.length > 0 && (
          <ul className="mt-2 space-y-1 text-sm">
            {bugs.slice(0, 6).map((b) => (
              <li key={b.id} className="flex gap-2 text-ink-300">
                <span className={b.fixed ? "text-emerald-300" : "text-rose-300"}>{b.fixed ? "✓ fixed" : "• open"}</span>
                <span>caught by {FOUND_BY_PLAIN[b.found_by] ?? b.found_by}</span>
              </li>
            ))}
          </ul>
        )}
        <BuildTimeBreakdown timings={snap.timings} />
      </div>

      <button onClick={onEngineer} className="text-sm text-signal-300 hover:text-signal-200">
        See the code, the test results and every fix in Engineer view →
      </button>
    </div>
  );
}

/** "What happened" for a game: what was made, and how the tester agent played it. */
function GameSummary({ snap, game, onEngineer }: { snap: Snapshot; game: GameSpec; onEngineer: () => void }) {
  const ok = snap.status === "succeeded";
  const running = snap.status === "running" || snap.status === "awaiting_approval";
  const log = snap.validation?.log ?? "";
  const checks = log.split("\n").filter((l) => /^\[(PASS|FAIL)\]/.test(l));
  const bugs = snap.bugs ?? [];
  const card = "rounded-2xl border border-ink-800 bg-ink-900/60 p-5";
  const goals = (game.voxel ? game.voxel.goals : game.arcade ? game.arcade.goals : []) ?? [];
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className={card}>
        <p className="font-display text-xl font-bold text-ink-50">
          {running ? "The agents are making your game…" : ok ? `${game.title} is ready, and the tester agent played it.` : "The agents could not finish this version."}
        </p>
        <p className="mt-1 text-sm text-ink-300">{game.tagline || game.description}</p>
        {!running && !ok && snap.stop_reason && <p className="mt-2 text-sm text-ink-300">{explainStop(snap.stop_reason, snap.error_class) || snap.stop_reason}</p>}
      </div>
      <div className={card}>
        <p className="font-medium text-ink-50">What the agents made</p>
        <ul className="mt-2 space-y-1.5 text-sm text-ink-300">
          <li><span className="text-ink-100">{game.voxel ? "A 3D block world" : `A 2D ${game.arcade?.preset.replace(/_/g, " ")}`}</span> on a verified game engine that runs in any browser.</li>
          <li><span className="text-ink-100">{goals.length} goal{goals.length === 1 ? "" : "s"}</span>{goals.length ? `: ${goals.map((g) => g.text).join("; ")}` : ""}.</li>
          <li><span className="text-ink-100">{game.rules.length} custom rule{game.rules.length === 1 ? "" : "s"}</span> written by the AI as code (rules.js).</li>
        </ul>
      </div>
      <div className={card}>
        <p className="font-medium text-ink-50">How it was tested</p>
        <p className="mt-1 text-sm text-ink-300">
          The tester agent opened the game in a real (headless) browser with no internet access and played it: moving, jumping, breaking
          and placing, collecting, losing every life, and reaching every goal. Then it mashed random keys to make sure nothing crashes.
        </p>
        {checks.length > 0 && (
          <ul className="mt-3 space-y-1 text-sm">
            {checks.map((l) => (
              <li key={l} className={l.startsWith("[PASS]") ? "text-emerald-300" : "text-rose-300"}>
                {l.startsWith("[PASS]") ? "✓" : "✗"} {l.replace(/^\[(PASS|FAIL)\] /, "").split(":")[0]}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-sm text-ink-300">
          {bugs.length === 0 ? (running ? "No problems found so far." : "It passed on the first try.")
            : `The agents found ${bugs.length} problem${bugs.length === 1 ? "" : "s"} by playing and fixed ${bugs.filter((b) => b.fixed).length} of them, with no human help.`}
        </p>
        <BuildTimeBreakdown timings={snap.timings} />
      </div>
      <button onClick={onEngineer} className="text-sm text-signal-300 hover:text-signal-200">
        See the code (rules.js, game.json), the full test log and every fix in Engineer view →
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------- the live app

const GUIDE_KEY = "vibestack-guide-hidden";

function PreviewPane({
  runId, snap, demo, celebrate, onCelebrated,
}: {
  runId: string | null;
  snap: Snapshot | null;
  demo?: { email: string; password: string };
  celebrate: boolean;
  onCelebrated: () => void;
}) {
  const [base, setBase] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mobile, setMobile] = useState(false);
  const [reload, setReload] = useState(0);
  const frame = useRef<HTMLIFrameElement>(null);
  const game = gameOf(snap?.spec);
  const [guide, setGuideState] = useState(() => readPref(GUIDE_KEY) !== "1");
  const setGuide = (open: boolean) => {
    setGuideState(open);
    writePref(GUIDE_KEY, open ? "0" : "1");
  };
  const ready = snap?.status === "succeeded" && snap.run_id === runId;
  // While the agents work (or after a failed build), the verified template build runs as a draft.
  const draft = !ready && !!snap?.has_draft && snap.run_id === runId;

  useEffect(() => {
    if ((!ready && !draft) || !runId) return;
    let cancelled = false;
    (async () => {
      setError(null);
      try {
        const status = await api.previewStatus(runId, draft);
        const info = status.running ? status : await api.startPreview(runId, draft);
        if (!cancelled) setBase(info.base);
      } catch (e) {
        if (!cancelled) setError(friendlyError(e));
      }
    })();
    return () => {
      cancelled = true;
      setBase(null);
    };
  }, [ready, draft, runId, reload]);

  if (!snap || (snap.status === "running" && !draft) || snap.status === "awaiting_approval")
    return (
      <div className="h-full overflow-y-auto p-6">
        <div className="mx-auto grid max-w-4xl gap-8 md:grid-cols-[1fr_1.2fr]">
          <div className="pt-6 text-center md:text-left">
            <div className="mx-auto mb-4 h-10 w-10 animate-spin rounded-full border-2 border-ink-700 border-t-signal-400 md:mx-0" />
            <p className="font-display text-xl text-ink-100">
              {snap?.status === "awaiting_approval" ? "Waiting for you to approve the design" : game ? "Your game is being made" : "Your app is being designed"}
            </p>
            <p className="mt-1 text-sm text-ink-400">
              {snap?.status === "awaiting_approval"
                ? "Open the Design tab, check the plan, and press “Approve and build”."
                : "A first draft opens here in about a minute. Follow the agents on the left."}
            </p>
          </div>
          {snap?.spec && (
            <div className="rounded-2xl border border-ink-800 bg-ink-900/70 p-5">
              <AppGuide spec={snap.spec} demo={demo} phase="building" />
            </div>
          )}
        </div>
      </div>
    );
  if (!ready && !draft)
    return <div className="p-8"><Empty text={`This version did not pass its tests${snap.stop_reason ? ` (${snap.stop_reason})` : ""}. Press Keep fixing in the chat to let the agents continue, or describe a change.`} /></div>;

  const url = base ? `${API}${base}/` : null;
  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-ink-800 px-3 py-2">
        <button onClick={() => setReload((n) => n + 1)} className="rounded-md px-2 py-1 text-sm text-ink-300 hover:bg-ink-800 hover:text-ink-50" title="Start the app again, with the original sample data">
          Restart
        </button>
        <div className="min-w-0 flex-1 truncate rounded-md bg-ink-950 px-3 py-1.5 font-mono text-xs text-ink-300">
          {url ? (typeof window !== "undefined" ? new URL(url, window.location.href).href : url) : "Starting the app…"}
        </div>
        <div role="radiogroup" aria-label="Screen size" className="flex rounded-md bg-ink-950 p-0.5 text-xs">
          {[["Desktop", false], ["Phone", true]].map(([label, value]) => (
            <button key={label as string} role="radio" aria-checked={mobile === value} onClick={() => setMobile(value as boolean)}
              className={`rounded px-2 py-1 ${mobile === value ? "bg-ink-700 text-ink-50" : "text-ink-400"}`}>{label as string}</button>
          ))}
        </div>
        {game && url && (
          <button onClick={() => { frame.current?.requestFullscreen?.(); frame.current?.focus(); }} className="rounded-md px-2.5 py-1.5 text-xs text-ink-300 hover:bg-ink-800 hover:text-ink-50">
            Fullscreen
          </button>
        )}
        <button onClick={() => setGuide(!guide)} aria-pressed={guide}
          className={`rounded-md px-2.5 py-1.5 text-xs ${guide ? "bg-ink-700 text-ink-50" : "text-ink-300 hover:bg-ink-800 hover:text-ink-50"}`}>
          How to use
        </button>
        {url && (
          <a href={url} target="_blank" rel="noreferrer" className="rounded-md bg-signal-400 px-3 py-1.5 text-xs font-semibold text-ink-950 hover:bg-signal-300">
            Open in new tab
          </a>
        )}
      </div>
      {celebrate && ready && (
        <div className="flex flex-wrap items-center gap-3 border-b border-emerald-400/30 bg-emerald-500/10 px-4 py-2.5 text-sm">
          <span className="font-semibold text-emerald-200">{game ? `${game.title} is ready: the tester agent played it and every check passed.` : "Your app is ready and every test passed."}</span>
          {game ? <span className="text-ink-200">Click the game, then play.</span> : demo && (
            <span className="text-ink-200">
              Log in as <code className="text-ink-50">{demo.email}</code> / <code className="text-ink-50">{demo.password}</code>
            </span>
          )}
          <button onClick={() => { setGuide(true); onCelebrated(); }} className="ml-auto text-emerald-200 underline hover:text-emerald-100">
            Show me what to try
          </button>
          <button onClick={onCelebrated} className="text-ink-400 hover:text-ink-100" aria-label="Dismiss">✕</button>
        </div>
      )}
      {draft && (
        <p className="border-b border-ink-800 bg-signal-400/10 px-4 py-2 text-sm text-signal-200">
          {snap.status === "running"
            ? game ? "Early draft: the game already plays. The agents are still writing its own rules and testing it in a browser."
              : "Early draft: every screen already works. The agents are still writing and testing the business rules."
            : `Draft of a version that did not pass its tests${snap.stop_reason ? ` (${snap.stop_reason})` : ""}: the screens work, some business rules do not yet.`}
        </p>
      )}
      {error && <p className="m-4 whitespace-pre-wrap rounded-lg bg-rose-500/10 p-3 text-sm text-rose-300">The app could not start: {error}. Press Restart to try again.</p>}
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 justify-center bg-ink-950 p-3">
          {url ? (
            <iframe
              key={url}
              src={url}
              ref={frame}
              title={game ? "Your generated game" : "Your generated app"}
              allow="pointer-lock; fullscreen; gamepad; autoplay"
              className={`h-full rounded-lg border border-ink-800 bg-white ${mobile ? "w-[390px]" : "w-full"}`}
            />
          ) : !error && (
            <div className="grid place-items-center text-sm text-ink-400">Starting the app… (a few seconds)</div>
          )}
        </div>
        {guide && (
          <aside className="w-80 shrink-0 overflow-y-auto border-l border-ink-800 bg-ink-900/80 p-4 max-md:hidden">
            <AppGuide spec={snap.spec} demo={demo} phase="ready" onClose={() => setGuide(false)} />
          </aside>
        )}
      </div>
    </div>
  );
}
