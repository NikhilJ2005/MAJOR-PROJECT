"use client";

import { useCallback, useEffect, useState } from "react";
import { Home } from "@/components/Home";
import { Login, Logo, type LoginResult } from "@/components/Login";
import { startTour } from "@/components/Tour";
import { Workspace } from "@/components/Workspace";
import { api, getToken, setToken, type Project, type ServerConfig } from "@/lib/api";
import { GLOSSARY } from "@/lib/glossary";

/** One page: log in, then either the home screen (?) or a project workspace (?project=<id>). */
export default function Page() {
  const [config, setConfig] = useState<ServerConfig | null>(null);
  const [user, setUser] = useState<string | null>(null);
  const [guest, setGuest] = useState(false);
  const [checked, setChecked] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState<string | null>(null);

  const go = useCallback((id: string | null) => {
    setProjectId(id);
    window.history.pushState(null, "", id ? `?project=${id}` : window.location.pathname);
  }, []);

  useEffect(() => {
    api.config().then(setConfig, () => undefined);
    (async () => {
      if (getToken()) {
        try {
          const me = await api.me();
          setUser(me.email);
          setGuest(!!me.is_guest);
        } catch {
          setToken(""); // expired: show the login screen
        }
      }
      setProjectId(new URLSearchParams(window.location.search).get("project"));
      setChecked(true);
    })();
    const onBack = () => setProjectId(new URLSearchParams(window.location.search).get("project"));
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, []);

  useEffect(() => {
    if (!user || projectId) return;
    (async () => setProjects(await api.projects().catch(() => [])))();
  }, [user, projectId]);

  if (!checked) return null;
  if (!user) {
    const done = ({ email, guest, projectId }: LoginResult) => {
      setUser(email);
      setGuest(guest);
      if (projectId) go(projectId); // a guest lands on their showcase app, already building
    };
    return <Login inviteRequired={!!config?.invite_required} guestEnabled={config?.guest_enabled !== false} onDone={done} />;
  }

  async function create(prompt: string, stack: string, plugins: string[], pluginsOff: string[]) {
    const { project_id } = await api.start({ prompt, stack, plugins, plugins_off: pluginsOff, review_design: true });
    go(project_id);
  }

  async function buildBlueprint(id: string, prompt: string, stack: string, review: boolean) {
    const { project_id } = await api.start({ prompt, stack, plugins: [], plugins_off: [], blueprint: id, review_design: review });
    go(project_id);
  }

  return (
    <div className="min-h-screen">
      <header className="flex h-14 items-center gap-2 border-b border-ink-800 bg-ink-950/90 px-4 backdrop-blur sm:gap-4 sm:px-5">
        <button onClick={() => go(null)} aria-label="Home">
          <Logo />
        </button>
        <span className="hidden text-xs text-ink-500 sm:inline" title="Version of this UI build">v{process.env.NEXT_PUBLIC_UI_VERSION?.split(".")[0]}</span>
        <div className="ml-auto flex items-center gap-1.5 whitespace-nowrap text-sm sm:gap-3">
          {config?.fake_llm && <span className="hidden rounded-md bg-signal-400/15 px-2 py-1 text-xs text-signal-300 sm:inline">Offline demo model</span>}
          {config && !config.llm_enabled && <span className="rounded-md bg-rose-500/15 px-2 py-1 text-xs text-rose-300">No AI provider configured</span>}
          {config?.provider && config.llm_enabled && !config.fake_llm && <span className="hidden text-xs text-ink-400 sm:inline">Models by {config.provider}</span>}
          <a href="/guide/" target={projectId ? "_blank" : undefined} className="rounded-md px-2 py-1 text-ink-200 hover:bg-ink-800 hover:text-ink-50">Guide</a>
          <HelpMenu inProject={!!projectId} />
          {guest ? (
            <span className="hidden rounded-md bg-ink-800 px-2 py-1 text-xs text-ink-200 sm:inline" title="A private demo account. Its work is kept in this browser only.">Guest</span>
          ) : (
            <span className="hidden text-ink-300 sm:inline">{user}</span>
          )}
          <button
            onClick={() => {
              setToken("");
              setUser(null);
              setGuest(false);
              go(null);
            }}
            className="rounded-md px-2 py-1 text-ink-400 hover:bg-ink-800 hover:text-ink-50"
          >
            {guest ? "Exit guest" : "Log out"}
          </button>
        </div>
      </header>
      {projectId ? (
        <Workspace key={projectId} projectId={projectId} onHome={() => go(null)} config={config} />
      ) : (
        <Home config={config} projects={projects} guest={guest} onCreate={create} onBlueprint={buildBlueprint} onOpen={go} />
      )}
    </div>
  );
}

/** "?" in the header: replay the tour, or read what the words on screen mean. */
function HelpMenu({ inProject }: { inProject: boolean }) {
  const [open, setOpen] = useState(false);
  const [glossary, setGlossary] = useState(false);
  return (
    <div className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-label="Help"
        aria-expanded={open}
        className="grid h-7 w-7 place-items-center rounded-full border border-ink-600 text-sm font-semibold text-ink-200 hover:border-signal-400 hover:text-signal-200"
      >
        ?
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-60 rounded-xl border border-ink-700 bg-ink-900 p-1.5 text-sm shadow-2xl">
          {inProject && (
            <button onClick={() => { setOpen(false); startTour(); }} className="block w-full rounded-lg px-3 py-2 text-left text-ink-100 hover:bg-ink-800">
              Take the guided tour
            </button>
          )}
          <button onClick={() => { setOpen(false); setGlossary(true); }} className="block w-full rounded-lg px-3 py-2 text-left text-ink-100 hover:bg-ink-800">
            What do these words mean?
          </button>
          {!inProject && <p className="px-3 py-2 text-xs text-ink-400">Open a project to take the guided tour.</p>}
        </div>
      )}
      {glossary && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-ink-950/75 p-4" onClick={() => setGlossary(false)}>
          <div role="dialog" aria-label="Glossary" className="max-h-[80vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-ink-600 bg-ink-900 p-6" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <p className="font-display text-xl font-bold text-ink-50">Plain-English glossary</p>
              <button onClick={() => setGlossary(false)} className="text-ink-400 hover:text-ink-50" aria-label="Close">✕</button>
            </div>
            <dl className="mt-4 space-y-3">
              {GLOSSARY.map((g) => (
                <div key={g.term}>
                  <dt className="font-medium text-ink-100">{g.term}</dt>
                  <dd className="text-sm text-ink-400">{g.meaning}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      )}
    </div>
  );
}
