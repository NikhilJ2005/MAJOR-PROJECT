export const API = process.env.NEXT_PUBLIC_API_URL ?? "";

export type LedgerEntry = {
  agent: string;
  action: string;
  rationale?: string;
  files?: string[];
  tokens?: number;
  iteration?: number;
  model?: string;
  diff?: Record<string, string>;
  tools?: ToolCall[];
  ts?: number;
};

export type ToolCall = { tool: string; args: Record<string, unknown>; result: string };

export type Version = {
  run_id: string;
  version: number;
  prompt: string;
  status: string;
  parent_run_id?: string | null;
  created_at: number;
  finished_at?: number | null;
  repairs?: number;
  bugs_found?: number;
  bugs_fixed?: number;
  cost_usd?: number;
};
export type Project = {
  id: string;
  name: string;
  stack: string;
  current_run_id?: string | null;
  created_at: number;
  updated_at: number;
  versions?: number;
  latest_status?: string | null;
};
export type ProjectDetail = Omit<Project, "versions"> & { versions: Version[]; busy: boolean; instructions?: string | null };

export type Field = {
  name: string;
  type: string;
  required?: boolean;
  unique?: boolean;
  references?: string | null;
  choices?: string[];
  min?: number | null;
  max?: number | null;
  transitions?: Record<string, string[]>;
  on_delete?: string | null;
  index?: boolean;
};
export type Entity = {
  name: string;
  fields: Field[];
  write_access?: "any_user" | "owner" | "admin";
  write_roles?: string[];
  requirement_ids?: string[];
  realtime?: boolean;
};
export type Role = { name: string; self_signup?: boolean; description?: string };
export type Action = {
  name: string;
  entity: string;
  method: "GET" | "POST";
  path: string;
  description?: string;
  rules?: string[];
  admin_only?: boolean;
  roles?: string[];
  locks?: boolean;
  requirement_ids?: string[];
};
export type Requirement = { id: string; text: string; kind: "data" | "rule" | "permission" | "endpoint" };
export type Spec = {
  project_name: string;
  description?: string;
  stack?: string;
  auth?: boolean;
  features?: string[];
  entities: Entity[];
  actions?: Action[];
  requirements?: Requirement[];
  roles?: Role[];
  plugins?: { name: string; reason?: string }[];
};

/** A browser game's design (agent/games/spec.py). A snapshot's `spec` is one of these when kind is "game". */
export type GameBlock = { name: string; color: string; role: string; solid?: boolean; breakable?: boolean; glow?: boolean };
export type GameGoal = { type: string; text: string; block?: string | null; count?: number; height?: number; target?: number };
export type GameThing = { name: string; role: string; look?: string; shape?: string; color: string; size: number; behaviour: string; speed: number; points: number; spawn_every?: number };
export type GameSpec = {
  kind: "game";
  title: string;
  tagline?: string;
  description?: string;
  engine: "voxel" | "arcade";
  controls: { keys: string; action: string }[];
  rules: string[];
  requirements?: { id: string; text: string }[];
  voxel?: { terrain: string; size_x: number; size_y: number; size_z: number; palette: GameBlock[]; goals: GameGoal[]; fly: boolean; creative: boolean; day_night: boolean; creatures: { name: string; color: string; count: number }[] } | null;
  arcade?: { preset: string; width: number; height: number; background: string; player_look?: string; player_color: string; lives: number; trail?: boolean; things: GameThing[]; levels: string[][]; goals: GameGoal[] } | null;
};

/** The game design inside a snapshot, or null for a web app. */
export function gameOf(spec: unknown): GameSpec | null {
  return spec && typeof spec === "object" && (spec as { kind?: string }).kind === "game" ? (spec as GameSpec) : null;
}

export type GameBlueprint = { id: string; title: string; summary: string; prompt: string; kind: string; engine: string; goals: number };

/** Production features the verified templates provide (agent/state.FEATURES). */
export const FEATURES: Record<string, string> = {
  refresh_tokens: "Refresh tokens with rotation",
  account_lockout: "Lock accounts after 5 failed logins",
  audit_log: "Immutable audit log",
  rate_limit: "Rate limits (Redis when available)",
};

export type Validation = { ok: boolean; gate: string; log: string; failing_file?: string | null; duration_s?: number };
export type Bug = { id: string; found_by: string; detail: string; fixed: boolean; open?: boolean };
export type ReviewNote = { path: string; line: number; rule: string; severity: string; message: string };

export type Snapshot = {
  run_id: string;
  project_id?: string | null;
  version?: number | null;
  base_run_id?: string | null;
  changes?: { added: string[]; changed: string[]; removed: string[] } | null;
  prompt?: string;
  status: string;
  options?: { stack?: string; codegen_mode?: string; plugins?: string[]; review_design?: boolean; fast?: boolean };
  plugin_choices?: PluginChoice[];
  spec?: Spec;
  file_plan?: { path: string; owner: string; purpose: string }[];
  files?: string[];
  ledger?: LedgerEntry[];
  validation?: Validation | null;
  iteration?: number;
  usage?: { total_tokens?: number; cost_usd?: number; llm_calls?: number; llm_seconds?: number };
  timings?: Timing[];
  requirements?: Requirement[];
  bugs?: Bug[];
  review?: ReviewNote[];
  stop_reason?: string | null;
  error_class?: string | null;
  budget_usd?: number;
  report?: string | null;
  has_artifact?: boolean;
  has_draft?: boolean;
};

/** How long one agent step took (agent/graph.py timed). */
export type Timing = { node: string; seconds: number };

export type PluginInfo = { name: string; description: string; hooks: string[]; default: boolean; when?: string; always?: boolean };
export type PluginChoice = { name: string; by: "user" | "architect" | "planner" | "default"; reason: string };

export type ServerConfig = {
  llm_enabled: boolean;
  fake_llm?: boolean;
  codegen_mode: string;
  sandbox: string;
  invite_required: boolean;
  provider?: string;
  max_heal_safety: number;
  max_runs_per_day: number;
  stacks: { name: string; label: string }[];
  plugins: PluginInfo[];
  models: { strong: string; cheap: string; fallback: string };
  deploy_enabled?: boolean;
  deploy_domain?: string | null;
  guest_enabled?: boolean;
  guest_runs_per_day?: number;
  /** How to sign in to a generated app's live preview (the demo account owns the sample data). */
  demo_login?: { email: string; password: string };
};

export type Me = { id: number; email: string; is_admin: boolean; is_guest?: boolean };
export type GuestLogin = { token: string; email: string; guest: true; project_id: string | null };

export type DeployStep = { id: string; label: string; state: "waiting" | "running" | "done" | "failed"; detail: string };
export type Deployment = {
  run_id: string;
  namespace: string;
  url: string;
  status: "deploying" | "live" | "failed";
  message?: string | null;
  steps: DeployStep[];
  created_at: number;
  updated_at: number;
};

export type RunEvent = {
  seq: number;
  ts: number;
  type: "node" | "status" | "error" | "progress" | "stream";
  node?: string;
  text?: string;
  agent?: string;
  label?: string;
  delta?: string;
  done?: boolean;
  status?: string;
  message?: string;
  ledger?: LedgerEntry[];
  validation?: Validation | null;
  error_class?: string | null;
  iteration?: number | null;
  bugs?: Bug[] | null;
  stop_reason?: string | null;
};

export type RunSummary = { run_id: string; prompt: string; stack: string; status: string; created_at: number };
export type Stats = { runs: number; succeeded: number; success_rate: number; avg_repairs: number; bugs_found: number; bugs_fixed: number; cost_usd: number };
export type PreviewInfo = { running: boolean; base: string | null; docs: string | null };
export type StartRun = { prompt: string; stack: string; kind?: "auto" | "web" | "game"; codegen_mode?: string; plugins: string[]; plugins_off: string[]; review_design?: boolean; blueprint?: string };
export type Blueprint = { id: string; title: string; summary: string; prompt: string; entities: number; actions: number };

// --- login token (kept in this browser only) -------------------------------------------
const TOKEN_KEY = "vibestack-token";

export function getToken(): string {
  try {
    return typeof window === "undefined" ? "" : (localStorage.getItem(TOKEN_KEY) ?? "");
  } catch {
    return "";
  }
}

export function setToken(token: string) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {}
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json", ...((init?.headers as Record<string, string>) ?? {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, `${res.status}: ${detail}`);
  }
  const text = await res.text();
  return (text ? JSON.parse(text) : null) as T;
}

/** A server error as a sentence a visitor understands, with the server's own words when they help. */
export function friendlyError(err: unknown): string {
  const message = (err as Error)?.message ?? String(err);
  const status = err instanceof ApiError ? err.status : Number(message.match(/^(\d{3}):/)?.[1] ?? 0);
  const detail = message.replace(/^\d+: /, "");
  if (status === 401 && detail.includes("wrong email")) return "That email and password do not match an account. New here? Create an account, or try it as a guest.";
  if (status === 409 && detail.includes("already registered")) return "An account with this email already exists. Log in instead, or use another email.";
  if (status === 403 && detail.includes("invite")) return "This server needs an invite code to create an account. Try it as a guest instead: no code needed.";
  if (status === 429) return detail.charAt(0).toUpperCase() + detail.slice(1) + ".";
  if (status === 503) return "The server is busy right now. Please try again in a minute.";
  if (!status && /fetch|network/i.test(message)) return "Cannot reach the server. Check your connection and try again.";
  return detail;
}

const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });
// Links the browser opens by itself (event stream, downloads) cannot send headers: pass the token in the URL.
const withToken = (url: string) => `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(getToken())}`;

export const api = {
  config: () => request<ServerConfig>("/api/config"),
  register: (email: string, password: string, invite_code?: string) =>
    request<{ token: string; email: string }>("/api/auth/register", post({ email, password, invite_code })),
  login: (email: string, password: string) => request<{ token: string; email: string }>("/api/auth/login", post({ email, password })),
  guest: () => request<GuestLogin>("/api/auth/guest", { method: "POST" }),
  me: () => request<Me>("/api/auth/me"),
  runs: () => request<RunSummary[]>("/api/runs"),
  stats: () => request<{ mine: Stats; everyone?: Stats }>("/api/stats"),
  snapshot: (id: string) => request<Snapshot>(`/api/runs/${id}`),
  start: (body: StartRun) => request<{ run_id: string; project_id: string }>("/api/projects", post(body)),
  projects: () => request<Project[]>("/api/projects"),
  blueprints: () => request<Blueprint[]>("/api/blueprints"),
  gameBlueprints: () => request<GameBlueprint[]>("/api/game-blueprints"),
  project: (id: string) => request<ProjectDetail>(`/api/projects/${id}`),
  message: (id: string, prompt: string, mode: "edit" | "fix" = "edit") =>
    request<{ run_id: string; project_id: string }>(`/api/projects/${id}/messages`, post({ prompt, mode, review_design: mode === "edit" })),
  setRules: (projectId: string, instructions: string) =>
    request<Project>(`/api/projects/${projectId}`, { method: "PATCH", body: JSON.stringify({ instructions }) }),
  cancel: (id: string) => request<{ status: string }>(`/api/runs/${id}/cancel`, { method: "POST" }),
  approve: (id: string, body: { spec?: Spec; instruction?: string }) => request<{ status: string }>(`/api/runs/${id}/approve`, post(body)),
  restore: (id: string, run_id: string) => request<{ current_run_id: string }>(`/api/projects/${id}/current`, post({ run_id })),
  file: async (id: string, path: string) => {
    const res = await fetch(`${API}/api/runs/${id}/files/${path}`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error(`${res.status}`);
    return res.text();
  },
  previewStatus: (id: string, draft = false) => request<PreviewInfo>(`/api/runs/${id}/preview${draft ? "?draft=true" : ""}`),
  startPreview: (id: string, draft = false) =>
    request<PreviewInfo>(`/api/runs/${id}/preview${draft ? "?draft=true" : ""}`, { method: "POST" }),
  deploy: (projectId: string) => request<Deployment>(`/api/projects/${projectId}/deploy`, { method: "POST" }),
  deployment: (projectId: string) => request<Deployment | null>(`/api/projects/${projectId}/deployment`),
  undeploy: (projectId: string) => request<null>(`/api/projects/${projectId}/deployment`, { method: "DELETE" }),
  eventsUrl: (id: string, after: number) => withToken(`${API}/api/runs/${id}/events?after=${after}`),
  downloadUrl: (id: string) => withToken(`${API}/api/runs/${id}/download`),
};
