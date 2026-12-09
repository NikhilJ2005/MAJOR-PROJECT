// VibeStack game shell (verified code). It reads game.json (the design), loads the engine it names and
// rules.js (the game's own rules, the only AI-written code), and runs a fixed-step loop.
//
// Test hook for the Validator's headless browser: window.__game
//   ready, errors[], fps, state(), step(n), hold(code, ticks), act(name, args)
// With ?test the loop does not advance by itself: step() moves the game forward, so checks are repeatable.

const params = new URLSearchParams(location.search);
const TEST = params.has("test");
const DT = 1 / 60;
const errors = [];
const api = { ready: false, errors, fps: 0 };
window.__game = api;
window.addEventListener("error", (e) => errors.push(`error: ${e.message}`));
window.addEventListener("unhandledrejection", (e) => errors.push(`error: ${(e.reason && e.reason.message) || e.reason}`));

const $ = (id) => document.getElementById(id);
const stage = $("stage");
const hud = $("hud");
const overlay = $("overlay");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const cfg = await fetch("game.json").then((r) => r.json());
document.title = cfg.title;

let rules = {};
try {
  rules = await import("../rules.js");
} catch (e) {
  errors.push(`rules.js: ${e.message}`);
}

/** Seeded random numbers, so a game (and its checks) can be replayed exactly. */
function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------------------------------------------------------------------------- sound (off until switched on)

let audio = null;
let muted = localStorage.getItem("vibestack-muted") !== "0";
function beep(freq = 440, ms = 80, type = "square", volume = 0.04) {
  if (muted || TEST) return;
  try {
    audio = audio || new AudioContext();
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.type = type;
    osc.frequency.value = freq;
    gain.gain.value = volume;
    osc.connect(gain).connect(audio.destination);
    osc.start();
    gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + ms / 1000);
    osc.stop(audio.currentTime + ms / 1000);
  } catch {}
}

// ---------------------------------------------------------------------------- the world rules.js sees

const world = {
  state: {},  // free for rules.js to keep its own data in
  score: 0,
  tick: 0,
  time: 0,
  won: false,
  lost: false,
  over: "",
  messages: [],
  random: seeded((cfg.voxel && cfg.voxel.seed) || 12345),
  addScore(n) {
    const points = Number(n) || 0;
    world.score += points;
    if (points) hook("onScore", points);
  },
  message(text) {
    world.messages.push(String(text));
    if (world.messages.length > 20) world.messages.shift();
    toast(String(text));
  },
  win(text) {
    if (!world.over) finish(true, text || "You win!");
  },
  lose(text) {
    if (!world.over) finish(false, text || "Game over");
  },
};

/** Call a rules.js hook. A crash in it is recorded (the Validator reports it) and the game carries on. */
function hook(name, ...args) {
  const fn = rules[name];
  if (typeof fn !== "function") return undefined;
  try {
    return fn(world, ...args);
  } catch (e) {
    const where = (e && e.stack && (e.stack.match(/rules\.js:(\d+)/) || [])[1]) || "?";
    const message = `rules.js:${where} ${name}: ${(e && e.message) || e}`;
    if (!errors.includes(message)) errors.push(message);
    return undefined;
  }
}

// ---------------------------------------------------------------------------- input

const input = { keys: new Set(), pressed: new Set(), mouse: { dx: 0, dy: 0, down: new Set(), clicked: new Set(), x: 0, y: 0 } };
const GAME_KEYS = new Set(["Space", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]);
addEventListener("keydown", (e) => {
  if (GAME_KEYS.has(e.code)) e.preventDefault();
  if (!input.keys.has(e.code)) input.pressed.add(e.code);
  input.keys.add(e.code);
  if ((e.code === "KeyP" || e.code === "Escape") && started && !world.over) togglePause();
  if (e.code === "KeyM") setMuted(!muted);
});
addEventListener("keyup", (e) => input.keys.delete(e.code));
addEventListener("blur", () => input.keys.clear());

// ---------------------------------------------------------------------------- HUD

hud.innerHTML = `<div class="panel"><div class="title">${esc(cfg.title)}</div><div id="goals"></div></div>
  <div class="stats"><div id="score">0</div><div id="extra"></div><button class="mute" id="mute" title="Sound (M)"></button></div>
  <div class="toasts" id="toasts"></div>`;
function setMuted(m) {
  muted = m;
  localStorage.setItem("vibestack-muted", m ? "1" : "0");
  $("mute").textContent = m ? "🔇" : "🔊";
}
setMuted(muted);
$("mute").addEventListener("click", () => setMuted(!muted));

function toast(text) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = text;
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), 3000);
}

let lastHud = "";
function drawHud() {
  const goals = engine.goals();
  const html = goals.map((g) => `<div class="goal ${g.done ? "done" : ""}">${g.done ? "✓" : "○"} ${esc(g.text)}${
    g.total ? ` <span>(${Math.min(g.progress, g.total)}/${g.total})</span>` : ""}</div>`).join("");
  const extra = engine.hudText ? engine.hudText() : "";
  const key = html + world.score + extra;
  if (key === lastHud) return;
  lastHud = key;
  $("goals").innerHTML = html || `<div class="goal">Play!</div>`;
  $("score").textContent = `★ ${world.score}`;
  $("extra").textContent = extra;
}

// ---------------------------------------------------------------------------- overlays

const controlsHtml = () => `<ul>${(cfg.controls || []).map((c) => `<li><span class="key">${esc(c.keys)}</span>${esc(c.action)}</li>`).join("")}</ul>`;
const goalsHtml = () => `<ul>${engine.goals().map((g) => `<li>○ ${esc(g.text)}</li>`).join("") || "<li>Have fun!</li>"}</ul>`;

function show(html, button, onClick) {
  overlay.innerHTML = `<div class="card">${html}${button ? `<button class="btn" id="go">${esc(button)}</button>` : ""}</div>`;
  overlay.classList.add("show");
  if (button) $("go").addEventListener("click", onClick);
}
function hide() {
  overlay.classList.remove("show");
}

let started = TEST;
let paused = false;
function start() {
  started = true;
  hide();
  if (engine.onStartClick) engine.onStartClick();
  beep(660, 90);
}
function togglePause() {
  paused = !paused;
  if (paused) show(`<h1>Paused</h1><p class="tag">Press P to carry on.</p><h2>Controls</h2>${controlsHtml()}`, "Carry on", togglePause);
  else hide();
}

function finish(won, text) {
  world.won = won;
  world.lost = !won;
  world.over = text;
  const best = Math.max(world.score, Number(localStorage.getItem(`best:${cfg.title}`) || 0));
  localStorage.setItem(`best:${cfg.title}`, String(best));
  beep(won ? 880 : 180, 300, won ? "triangle" : "sawtooth", 0.05);
  if (!TEST) show(`<h1>${won ? "🏆 " : ""}${esc(text)}</h1><div class="big">★ ${world.score}</div><p class="tag">Best: ${best}</p>`,
    "Play again", () => location.reload());
}

// ---------------------------------------------------------------------------- the engine

let engine;
try {
  const { createEngine } = await import(`./${cfg.engine}.js`);
  engine = await createEngine({ cfg, world, hook, input, stage, hud, beep, test: TEST, params, errors, seeded });
} catch (e) {
  errors.push(`engine: ${(e && e.message) || e}`);
  show(`<h1>This game could not start</h1><p class="tag">${esc((e && e.message) || e)}</p>`);
  throw e;
}

if (engine.touch && matchMedia("(pointer: coarse)").matches) {
  const pad = $("touch");
  pad.classList.add("show");
  for (const t of engine.touch) {
    const b = document.createElement("button");
    b.textContent = t.label;
    b.addEventListener("pointerdown", (e) => { e.preventDefault(); input.keys.add(t.code); input.pressed.add(t.code); });
    for (const end of ["pointerup", "pointercancel", "pointerleave"]) b.addEventListener(end, () => input.keys.delete(t.code));
    pad.appendChild(b);
  }
}

hook("onStart");

function tickOnce() {
  if (world.over && !TEST) return;
  world.tick += 1;
  world.time += DT;
  engine.update(DT);
  hook("onTick", DT);
  input.pressed.clear();
  input.mouse.clicked.clear();
  input.mouse.dx = input.mouse.dy = 0;
  if (world.over) return;
  const goals = engine.goals();
  const ruled = hook("isWon");
  const allDone = goals.length > 0 && goals.every((g) => g.done);
  if (ruled === true || (typeof rules.isWon !== "function" && allDone)) finish(true, "You win!");
  else if (hook("isLost") === true) finish(false, "Game over");
  else if (engine.lost && engine.lost()) finish(false, engine.lostText ? engine.lostText() : "Game over");
}

// ---------------------------------------------------------------------------- the loop

let last = performance.now();
let acc = 0;
let frames = 0;
let fpsAt = last;
function frame(now) {
  frames += 1;
  if (now - fpsAt >= 1000) {
    api.fps = Math.round((frames * 1000) / (now - fpsAt));
    frames = 0;
    fpsAt = now;
  }
  if (!TEST && started && !paused) {
    acc = Math.min(acc + (now - last) / 1000, 0.25);
    while (acc >= DT) {
      tickOnce();
      acc -= DT;
    }
  }
  last = now;
  engine.render();
  drawHud();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

if (!TEST) {
  show(`<h1>${esc(cfg.title)}</h1><p class="tag">${esc(cfg.tagline || cfg.description || "")}</p>
    <h2>Goals</h2>${goalsHtml()}<h2>Controls</h2>${controlsHtml()}`, "Play", start);
}

// ---------------------------------------------------------------------------- the test hook

const snapshot = () => ({
  ...engine.state(),
  score: world.score,
  tick: world.tick,
  won: world.won,
  lost: world.lost,
  over: world.over,
  goals: engine.goals(),
  messages: world.messages.slice(-5),
  rules: world.state,
});
Object.assign(api, {
  state: snapshot,
  step(n = 1) {
    for (let i = 0; i < n; i += 1) tickOnce();
    engine.render();
    return snapshot();
  },
  hold(code, ticks = 10) {
    input.keys.add(code);
    input.pressed.add(code);
    api.step(ticks);
    input.keys.delete(code);
    return snapshot();
  },
  act(name, args) {
    const out = engine.act(name, args || {});
    engine.render();
    return out === undefined ? null : out;
  },
  ready: true,
});
