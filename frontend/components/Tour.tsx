"use client";

import { useCallback, useEffect, useLayoutEffect, useState } from "react";

/** A step points at an element marked data-tour="<target>"; without one it is shown in the middle. */
export type TourStep = { target?: string; title: string; text: string };

const DONE_KEY = "vibestack-tour-done";
const START_EVENT = "vibestack:tour";

/** Replay the tour from anywhere (the header's Help button). */
export function startTour() {
  window.dispatchEvent(new Event(START_EVENT));
}

export const WORKSPACE_TOUR: TourStep[] = [
  {
    title: "Welcome to your project",
    text: "This is where an app gets built. It takes a quick tour of 5 steps; you can replay it any time with the ? button at the top.",
  },
  {
    target: "chat",
    title: "The conversation",
    text: "Your request and every version of the app appear here. Below each version, the eight AI agents light up one by one as they design, code, test and fix it.",
  },
  {
    target: "tabs",
    title: "What you can look at",
    text: "“App” is the real working app. “Design” shows the plan the agents made. “What happened” explains the build in plain words. Switch to Engineer view for the code, the tests and every fix.",
  },
  {
    target: "guide",
    title: "How to use the app",
    text: "This guide gives you the demo login (with copy buttons) and a few things to try. The app opens with sample data, so there is something to click on straight away.",
  },
  {
    target: "composer",
    title: "Ask for changes",
    text: "Type a change in plain English, such as “add reviews with a 1–5 star rating”. The agents build version 2 and only redo what changed.",
  },
];

type Box = { top: number; left: number; width: number; height: number };

/** Coach marks over the page, shown once per browser (and again on request). */
export function Tour({ steps, autoStart = true }: { steps: TourStep[]; autoStart?: boolean }) {
  const [index, setIndex] = useState<number | null>(null);
  const [box, setBox] = useState<Box | null>(null);

  useEffect(() => {
    let seen = false;
    try {
      seen = localStorage.getItem(DONE_KEY) === "1";
    } catch {}
    // Wait a moment so the page is laid out before the first step points at it.
    const timer = autoStart && !seen ? setTimeout(() => setIndex(0), 900) : undefined;
    const start = () => setIndex(0);
    window.addEventListener(START_EVENT, start);
    return () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener(START_EVENT, start);
    };
  }, [autoStart]);

  const step = index === null ? null : steps[index];

  const measure = useCallback(() => {
    if (!step?.target) return setBox(null);
    const el = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
    if (!el) return setBox(null);
    const r = el.getBoundingClientRect();
    setBox({ top: r.top, left: r.left, width: r.width, height: r.height });
  }, [step]);

  useLayoutEffect(() => {
    if (!step) return;
    document.querySelector(`[data-tour="${step.target}"]`)?.scrollIntoView({ block: "nearest" });
    const frame = requestAnimationFrame(measure);
    window.addEventListener("resize", measure);
    const timer = setInterval(measure, 500); // the page keeps changing while a build runs
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", measure);
      clearInterval(timer);
    };
  }, [step, measure]);

  const close = useCallback(() => {
    setIndex(null);
    try {
      localStorage.setItem(DONE_KEY, "1");
    } catch {}
  }, []);

  useEffect(() => {
    if (index === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      if (e.key === "ArrowRight") setIndex((i) => (i === null ? i : Math.min(steps.length - 1, i + 1)));
      if (e.key === "ArrowLeft") setIndex((i) => (i === null ? i : Math.max(0, i - 1)));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, steps.length, close]);

  if (!step || index === null) return null;
  const last = index === steps.length - 1;
  const pad = 6;
  // The card goes beside the highlighted area where there is room, otherwise below or above it.
  const card: React.CSSProperties = { width: 340 };
  if (box && typeof window !== "undefined") {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    if (box.left + box.width + 360 < vw) {
      card.left = box.left + box.width + 16;
      card.top = Math.min(Math.max(16, box.top), vh - 240);
    } else if (box.top + box.height + 220 < vh) {
      card.top = box.top + box.height + 16;
      card.left = Math.min(Math.max(16, box.left), vw - 356);
    } else {
      card.top = Math.max(16, box.top - 220);
      card.left = Math.min(Math.max(16, box.left), vw - 356);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Guided tour">
      {box ? (
        <div
          className="pointer-events-none absolute rounded-xl border-2 border-signal-400 transition-all duration-200"
          style={{
            top: box.top - pad,
            left: box.left - pad,
            width: box.width + pad * 2,
            height: box.height + pad * 2,
            boxShadow: "0 0 0 9999px rgba(5, 8, 20, 0.72)",
          }}
        />
      ) : (
        <div className="absolute inset-0 bg-ink-950/75" />
      )}
      <div
        className={`absolute rounded-2xl border border-ink-600 bg-ink-900 p-5 shadow-2xl ${box ? "" : "left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2"}`}
        style={card}
      >
        <p className="text-xs font-medium text-signal-300">Step {index + 1} of {steps.length}</p>
        <p className="mt-1 font-display text-lg font-bold text-ink-50">{step.title}</p>
        <p className="mt-1.5 text-sm leading-relaxed text-ink-300">{step.text}</p>
        <div className="mt-4 flex items-center gap-2">
          <button onClick={close} className="text-sm text-ink-400 hover:text-ink-100">Skip tour</button>
          <div className="ml-auto flex gap-2">
            {index > 0 && (
              <button onClick={() => setIndex(index - 1)} className="rounded-lg border border-ink-600 px-3 py-1.5 text-sm text-ink-200 hover:border-ink-400">
                Back
              </button>
            )}
            <button
              autoFocus
              onClick={() => (last ? close() : setIndex(index + 1))}
              className="rounded-lg bg-signal-400 px-4 py-1.5 text-sm font-semibold text-ink-950 hover:bg-signal-300"
            >
              {last ? "Got it" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
