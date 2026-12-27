"use client";

import { useState } from "react";
import { type Spec } from "@/lib/api";

const words = (name: string) => name.replace(/(?<=[a-z])(?=[A-Z])/g, " ").replace(/_/g, " ");
const plural = (name: string) => {
  const w = words(name);
  return /(s|x|ch|sh)$/i.test(w) ? `${w}es` : /[^aeiou]y$/i.test(w) ? `${w.slice(0, -1)}ies` : `${w}s`;
};

/** "a doctor", "an invoice": the noun with its article, in lower case. */
const aOrAn = (name: string) => {
  const w = words(name).toLowerCase();
  return `${/^[aeiou]/.test(w) ? "an" : "a"} ${w}`;
};

/** A rule as a person would say it ("409 if stock is low" becomes "refused if stock is low"), or null when
 * it is written in HTTP terms that do not translate well. */
const plainRule = (rule: string): string | null => {
  const text = rule.replace(/^\s*[45]\d\d\s*(?:\([a-z ]*\)\s*)?(if|when)\b/i, "refused $1").replace(/\.$/, "");
  return /\b[45]\d\d\b/.test(text) ? null : text;
};

/** A few things worth trying in the generated app, worked out from its design. */
export function thingsToTry(spec: Spec): string[] {
  const tips: string[] = [];
  const first = spec.entities[0];
  if (first) tips.push(`Open ${plural(first.name)} in the menu and add one with the “+ New” button. Click any row to see everything about it.`);
  for (const e of spec.entities) {
    const machine = e.fields.find((f) => f.transitions && Object.keys(f.transitions).length);
    if (machine?.transitions) {
      const [from, targets] = Object.entries(machine.transitions)[0];
      tips.push(`Move ${aOrAn(e.name)} from “${words(from)}” to “${words(targets[0])}” with the button on its row. Only the steps the rules allow are offered.`);
      break;
    }
  }
  const action = (spec.actions ?? []).find((a) => a.description || a.rules?.length);
  if (action) {
    const rule = action.rules?.map(plainRule).find(Boolean);
    tips.push(`Try “${words(action.name)}” on ${aOrAn(action.entity)}${rule ? `. Rule to test: ${rule}` : action.description ? `: ${action.description.replace(/\.$/, "")}` : ""}.`);
  }
  if (spec.entities.some((e) => e.realtime)) tips.push("Open the app in a second tab: changes made in one appear live in the other.");
  const signup = (spec.roles ?? []).find((r) => r.self_signup);
  if (signup) tips.push(`Change “View as” in the app to ${words(signup.name)}, to see what ${aOrAn(signup.name)} can and cannot do.`);
  return tips.slice(0, 5);
}

function Copy({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        navigator.clipboard?.writeText(value).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        }, () => undefined);
      }}
      className="rounded px-1.5 py-0.5 text-xs text-ink-400 hover:bg-ink-700 hover:text-ink-50"
      aria-label={`Copy ${value}`}
    >
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

/** How to use the app the agents made: the demo login, things to try, and tips. */
export function AppGuide({
  spec,
  demo,
  phase,
  onClose,
}: {
  spec: Spec | null | undefined;
  demo?: { email: string; password: string };
  /** building: the app is not ready yet. ready: it is running next to this guide. */
  phase: "building" | "ready";
  onClose?: () => void;
}) {
  const tips = spec ? thingsToTry(spec) : [];
  const needsLogin = spec?.auth !== false;
  return (
    <div data-tour="guide" className="space-y-4 text-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-display text-base font-bold text-ink-50">{phase === "ready" ? "How to use your app" : "While the agents build…"}</p>
          <p className="text-xs text-ink-400">
            {phase === "ready"
              ? "It is a real, working app with sample data already in it."
              : "here is what you will be able to do once the app opens."}
          </p>
        </div>
        {onClose && (
          <button onClick={onClose} className="rounded px-2 py-0.5 text-xs text-ink-400 hover:bg-ink-800 hover:text-ink-50" aria-label="Hide the guide">
            Hide
          </button>
        )}
      </div>

      {needsLogin && demo && (
        <div className="rounded-xl border border-signal-400/40 bg-signal-400/10 p-3">
          <p className="font-medium text-ink-50">1. Log in with one click</p>
          <p className="mt-0.5 text-xs text-ink-300">{`The app’s sign-in page has a button for ${["Admin", ...(spec?.roles ?? []).map((r) => words(r.name))].join(", ")}. Admin sees everything; the others see what their role allows.`}</p>
          <dl className="mt-2 space-y-1 font-mono text-xs">
            <div className="flex items-center gap-2 rounded-md bg-ink-950 px-2 py-1">
              <dt className="w-16 shrink-0 font-sans text-ink-400">Email</dt>
              <dd className="min-w-0 flex-1 truncate text-ink-50">{demo.email}</dd>
              <Copy value={demo.email} />
            </div>
            <div className="flex items-center gap-2 rounded-md bg-ink-950 px-2 py-1">
              <dt className="w-16 shrink-0 font-sans text-ink-400">Password</dt>
              <dd className="min-w-0 flex-1 truncate text-ink-50">{demo.password}</dd>
              <Copy value={demo.password} />
            </div>
          </dl>
          <p className="mt-2 text-xs text-ink-400">Or type the admin’s details yourself. All demo accounts share this password.</p>
        </div>
      )}

      {tips.length > 0 && (
        <div>
          <p className="font-medium text-ink-50">{needsLogin && demo ? "2. " : ""}Things to try</p>
          <ol className="mt-1.5 list-decimal space-y-1.5 pl-5 text-ink-300">
            {tips.map((t) => <li key={t}>{t}</li>)}
          </ol>
        </div>
      )}

      <div className="rounded-xl bg-ink-950 p-3 text-xs leading-5 text-ink-400">
        <p className="font-medium text-ink-200">Tips</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4">
          <li><span className="text-ink-200">Phone</span> shows how the app looks on a mobile.</li>
          <li><span className="text-ink-200">Open in new tab</span> gives the app the whole screen.</li>
          <li><span className="text-ink-200">Restart</span> starts it fresh with the original sample data.</li>
          <li>Want something different? Ask for a change in the chat on the left.</li>
          <li><span className="text-ink-200">Download code</span> gives you the whole project. The <a href="/guide/#download" target="_blank" className="text-signal-300 hover:text-signal-200">guide</a> shows how to run it on your computer.</li>
        </ul>
      </div>
    </div>
  );
}
