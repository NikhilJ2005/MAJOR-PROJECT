/** Plain-English words for the ideas VibeStack shows, for people who are not software engineers. */

/** Each agent: who it is in everyday terms, and what it does. Keyed by graph node. */
export const AGENT_PLAIN: Record<string, { role: string; plain: string }> = {
  parse_spec: { role: "the designer", plain: "turns your description into a plan: the data, the rules and who may do what" },
  plan: { role: "the project manager", plain: "lists every file the app needs, in the order they must be written" },
  generate: { role: "the programmer", plain: "writes the code, the screens and the look of the app" },
  validate: { role: "the tester", plain: "starts the app in a safe sandbox and runs every test against it" },
  classify: { role: "the diagnostician", plain: "works out what broke and in which file" },
  reflect: { role: "the fixer", plain: "reads the error, repairs the code and re-runs the tests itself" },
  package: { role: "the shipper", plain: "sets up the database, packs the code and starts the live app" },
  failure_report: { role: "the safety switch", plain: "stops the build when fixes stop helping, and explains why" },
};

/** Terms that appear on screen, explained in one sentence. */
export const GLOSSARY: { term: string; meaning: string }[] = [
  { term: "Agent", meaning: "An AI worker with one job. Eight of them pass the app along like an assembly line." },
  { term: "Design", meaning: "The plan for the app: what it stores, its rules, and who is allowed to do what." },
  { term: "Live app / Preview", meaning: "The real, working app, running right here. You can log in and use it." },
  { term: "Draft", meaning: "An early version that opens after about a minute, while the agents are still finishing the rules." },
  { term: "Tests", meaning: "Automatic checks that try the app the way a user would and confirm it behaves correctly." },
  { term: "Self-healing", meaning: "When a test fails, the agents find the cause and fix the code themselves, with no human help." },
  { term: "Version", meaning: "Every change you ask for makes a new version. Older ones are kept and can be restored." },
  { term: "Blueprint", meaning: "A ready-made, checked design for a common kind of app. It builds in about a minute." },
  { term: "Backend (FastAPI, Flask, Django)", meaning: "The part of the app that runs on a server and stores data. These are three popular Python options." },
  { term: "Download code", meaning: "The complete source code as a zip, ready to run on any computer with Docker." },
  { term: "Game", meaning: "VibeStack also makes browser games: a 3D block world, or 2D platformers, shooters and snake-style games." },
  { term: "Engine", meaning: "The tested code that makes a game run (graphics, controls, physics). The AI designs the game and writes only its special rules." },
];

/** Stages of a build, as the time breakdown names them (agent/graph.py STAGES). */
export const STAGE_LABEL: Record<string, string> = {
  design: "Design",
  code: "Code",
  test: "Testing",
  repair: "Fixing",
  package: "Packaging",
};

export const STAGE_OF: Record<string, string> = {
  parse_spec: "design",
  plan: "design",
  generate: "code",
  validate: "test",
  classify: "repair",
  reflect: "repair",
  package: "package",
  failure_report: "package",
};
