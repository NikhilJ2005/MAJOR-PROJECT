// VibeStack arcade engine (verified code): 2D games on a canvas. Presets: platformer, top_down_shooter,
// collector (with an optional snake-like tail) and breakout. Things (enemies, pickups, hazards) come from
// game.json; their movement is one of a fixed set of behaviours.

const TILE = 32;
const DEFAULT_THINGS = {
  pickup: { name: "coin", role: "pickup", look: "🪙", shape: "circle", color: "#ffd166", size: 22, behaviour: "static", speed: 0, points: 10, hp: 1, spawn_every: 0, max_alive: 0, spawn_at: "random" },
  enemy: { name: "blob", role: "enemy", look: "", shape: "rect", color: "#ef476f", size: 26, behaviour: "patrol", speed: 70, points: 25, hp: 1, spawn_every: 0, max_alive: 0, spawn_at: "random" },
};

export async function createEngine({ cfg, world, hook, input, stage, hud, beep, test }) {
  const A = cfg.arcade;
  const W = A.width, H = A.height;
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  canvas.tabIndex = 0;
  stage.appendChild(canvas);
  const ctx = canvas.getContext("2d");
  function resize() {
    const scale = Math.min(innerWidth / W, innerHeight / H);
    canvas.style.width = `${Math.floor(W * scale)}px`;
    canvas.style.height = `${Math.floor(H * scale)}px`;
  }
  addEventListener("resize", resize);
  resize();

  const kinds = Object.fromEntries((A.things || []).map((t) => [t.name, t]));
  const firstOf = (role) => (A.things || []).find((t) => t.role === role) || DEFAULT_THINGS[role];
  const keys = input.keys;
  const down = (...codes) => codes.some((c) => keys.has(c));
  const pressed = (...codes) => codes.some((c) => input.pressed.has(c));

  let objects = [];
  let nextId = 1;
  let level = 0;
  let lives = A.lives;
  let invulnerable = 0;
  let cleared = false;
  let alive = 0;  // seconds survived
  const timers = {};
  const tail = [];  // collector with a trail: the positions the head passed
  let tailLength = 0;
  const particles = [];

  const player = { x: W / 2, y: H / 2, w: A.player_size, h: A.player_size, vx: 0, vy: 0, onGround: false, face: [1, 0], start: [W / 2, H / 2] };
  const camera = { x: 0, y: 0 };
  let tiles = [];
  let levelW = W, levelH = H;

  // ---------------------------------------------------------------------------- objects

  function spawn(name, x, y, extra = {}) {
    const k = kinds[name] || (name === "coin" ? DEFAULT_THINGS.pickup : name === "blob" ? DEFAULT_THINGS.enemy : null);
    if (!k) return null;
    const o = { id: nextId++, name: k.name, role: k.role, look: k.look, shape: k.shape, color: k.color, w: k.size, h: k.size,
      x, y, vx: 0, vy: 0, hp: k.hp, points: k.points, behaviour: k.behaviour, speed: k.speed, dir: world.random() < 0.5 ? -1 : 1, t: 0, ...extra };
    if (o.behaviour === "bounce" || o.behaviour === "wander") {
      const a = world.random() * Math.PI * 2;
      o.vx = Math.cos(a) * o.speed;
      o.vy = Math.sin(a) * o.speed;
    }
    objects.push(o);
    return o;
  }
  const remove = (o) => { objects = objects.filter((x) => x !== o && x.id !== o); };
  const overlap = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  const info = (o) => ({ id: o.id, name: o.name, role: o.role, x: o.x, y: o.y });

  function burst(x, y, color) {
    for (let i = 0; i < 10; i += 1) particles.push({ x, y, vx: (world.random() - 0.5) * 220, vy: (world.random() - 0.5) * 220, life: 0.5, color });
  }

  function spawnPoint(at, size) {
    if (at === "top") return [world.random() * (levelW - size), -size];
    if (at === "edges") {
      const side = Math.floor(world.random() * 4);
      return [[-size, world.random() * levelH], [levelW, world.random() * levelH], [world.random() * levelW, -size], [world.random() * levelW, levelH]][side];
    }
    for (let i = 0; i < 20; i += 1) {  // somewhere not right on the player
      const p = [20 + world.random() * (levelW - 40 - size), 20 + world.random() * (levelH - 40 - size)];
      if (Math.hypot(p[0] - player.x, p[1] - player.y) > 120 && !solidRect(p[0], p[1], size, size)) return p;
    }
    return [world.random() * (levelW - size), world.random() * (levelH - size)];
  }

  // ---------------------------------------------------------------------------- levels

  const solidAt = (tx, ty) => tiles[ty] !== undefined && tiles[ty][tx] === "#";
  function solidRect(x, y, w, h) {
    if (A.preset !== "platformer") return false;
    for (let ty = Math.floor(y / TILE); ty <= Math.floor((y + h - 1) / TILE); ty += 1)
      for (let tx = Math.floor(x / TILE); tx <= Math.floor((x + w - 1) / TILE); tx += 1) if (solidAt(tx, ty)) return true;
    return false;
  }

  function loadLevel(n) {
    objects = [];
    cleared = false;
    tail.length = 0;
    tailLength = 0;
    if (A.preset === "platformer") {
      tiles = A.levels[n];
      levelW = tiles[0].length * TILE;
      levelH = tiles.length * TILE;
      tiles.forEach((row, ty) => [...row].forEach((c, tx) => {
        const x = tx * TILE, y = ty * TILE;
        if (c === "P") player.start = [x + (TILE - player.w) / 2, y + TILE - player.h];
        if (c === "X") objects.push({ id: nextId++, name: "exit", role: "exit", look: "🚪", shape: "rect", color: "#06d6a0", x: x + 2, y: y - TILE + 4, w: TILE - 4, h: TILE * 2 - 4 });
        if (c === "^") objects.push({ id: nextId++, name: "spikes", role: "hazard", look: "", shape: "spike", color: "#adb5bd", x: x + 2, y: y + TILE / 2, w: TILE - 4, h: TILE / 2 });
        if (c === "C") { const k = firstOf("pickup"); spawn(k.name, x + (TILE - k.size) / 2, y + (TILE - k.size) / 2, { behaviour: "static" }); }
        if (c === "E") { const k = firstOf("enemy"); spawn(k.name, x + (TILE - k.size) / 2, y + TILE - k.size, { behaviour: k.behaviour === "static" ? "patrol" : k.behaviour }); }
      }));
      Object.assign(player, { x: player.start[0], y: player.start[1], vx: 0, vy: 0 });
    } else if (A.preset === "breakout") {
      tiles = [];
      levelW = W;
      levelH = H;
      const rows = A.levels[n] || A.levels[0];
      const cols = Math.max(...rows.map((r) => r.length));
      const bw = (W - 40) / cols;
      const shades = { 1: "#4cc9f0", 2: "#f72585", 3: "#ffd166" };
      rows.forEach((row, r) => [...row].forEach((c, i) => {
        if (c === ".") return;
        objects.push({ id: nextId++, name: "brick", role: "brick", shape: "rect", color: shades[c] || "#4cc9f0", x: 20 + i * bw + 2, y: 96 + r * 24, w: bw - 4, h: 20, hp: Number(c) || 1, points: 10 * (Number(c) || 1) });
      }));
      Object.assign(player, { w: Math.max(60, A.player_size * 3), h: 14, x: W / 2 - Math.max(60, A.player_size * 3) / 2, y: H - 40 });
      resetBall();
    } else {
      tiles = [];
      levelW = W;
      levelH = H;
      Object.assign(player, { x: W / 2 - player.w / 2, y: H / 2 - player.h / 2, vx: 0, vy: 0, start: [W / 2 - player.w / 2, H / 2 - player.h / 2] });
      if (A.preset === "collector" && A.trail) player.face = [1, 0];
      for (const k of A.things || []) {
        if (k.spawn_every > 0) continue;
        for (let i = 0; i < Math.min(Math.max(1, k.max_alive || 4), 12); i += 1) spawn(k.name, ...spawnPoint(k.spawn_at, k.size));
      }
      if (A.preset === "collector" && !(A.things || []).some((k) => k.role === "pickup")) {
        for (let i = 0; i < 6; i += 1) spawn("coin", ...spawnPoint("random", 22));
      }
    }
    hook("onLevel", n + 1);
  }

  // ---------------------------------------------------------------------------- breakout ball

  const ball = { x: 0, y: 0, r: 8, vx: 0, vy: 0, stuck: true };
  function resetBall() {
    Object.assign(ball, { stuck: true, vx: 0, vy: 0 });
  }
  function launch() {
    if (!ball.stuck) return false;
    ball.stuck = false;
    const s = Math.max(240, A.speed * 1.2);
    ball.vx = s * 0.55;
    ball.vy = -s * 0.85;
    return true;
  }

  // ---------------------------------------------------------------------------- damage, lives

  function hurt(force = false) {
    if ((invulnerable > 0 && !force) || lives <= 0) return false;
    lives -= 1;
    invulnerable = 1.4;
    beep(140, 180, "sawtooth");
    burst(player.x + player.w / 2, player.y + player.h / 2, "#ef476f");
    if (A.preset === "platformer") Object.assign(player, { x: player.start[0], y: player.start[1], vx: 0, vy: 0 });
    if (A.preset === "breakout") resetBall();
    if (A.preset === "collector" && A.trail) { tail.length = 0; tailLength = 0; Object.assign(player, { x: player.start[0], y: player.start[1] }); }
    hook("onHurt", lives);
    return true;
  }

  function collect(o) {
    remove(o);
    world.addScore(o.points || 0);
    beep(880, 60, "triangle");
    burst(o.x + o.w / 2, o.y + o.h / 2, o.color);
    if (A.preset === "collector" && A.trail) tailLength += 1;
    hook("onCollide", { name: "player", role: "player" }, info(o));
  }

  function nextLevel() {
    if (level + 1 < A.levels.length) {
      level += 1;
      beep(990, 200, "triangle");
      world.message(`Level ${level + 1}`);
      loadLevel(level);
    } else cleared = true;
  }

  // ---------------------------------------------------------------------------- one tick

  function moveWithTiles(o, dt, gravity) {
    if (gravity) o.vy = Math.min(o.vy + gravity * dt, 1400);
    o.onGround = false;
    o.x += o.vx * dt;
    if (solidRect(o.x, o.y, o.w, o.h)) {
      o.x = o.vx > 0 ? Math.floor((o.x + o.w) / TILE) * TILE - o.w - 0.01 : (Math.floor(o.x / TILE) + 1) * TILE + 0.01;
      o.hitWall = true;
      o.vx = 0;
    }
    o.y += o.vy * dt;
    if (solidRect(o.x, o.y, o.w, o.h)) {
      if (o.vy > 0) { o.y = Math.floor((o.y + o.h) / TILE) * TILE - o.h - 0.01; o.onGround = true; } else o.y = (Math.floor(o.y / TILE) + 1) * TILE + 0.01;
      o.vy = 0;
    }
  }

  const GRAVITY = 2000;
  // Snake mode: how many recorded positions make one tail segment (one player-width of path).
  const perSegment = () => Math.max(1, Math.round((player.w * 0.9) / Math.max(1, A.speed / 60)));
  function updatePlayer(dt) {
    const dx = (down("ArrowRight", "KeyD") ? 1 : 0) - (down("ArrowLeft", "KeyA") ? 1 : 0);
    const dy = (down("ArrowDown", "KeyS") ? 1 : 0) - (down("ArrowUp", "KeyW") ? 1 : 0);
    if (A.preset === "platformer") {
      player.vx += (dx * A.speed - player.vx) * Math.min(1, (player.onGround ? 14 : 6) * dt);
      if ((pressed("Space", "ArrowUp", "KeyW") || (down("Space", "ArrowUp", "KeyW") && player.coyote > 0)) && (player.onGround || player.coyote > 0)) {
        player.vy = -Math.sqrt(2 * GRAVITY * A.jump * TILE);
        player.coyote = 0;
        beep(520, 70, "square");
      }
      if (!down("Space", "ArrowUp", "KeyW") && player.vy < -200) player.vy += GRAVITY * dt;  // short hops on a tap
      moveWithTiles(player, dt, GRAVITY);
      player.coyote = player.onGround ? 0.08 : Math.max(0, (player.coyote || 0) - dt);
      player.x = Math.max(0, Math.min(levelW - player.w, player.x));
      if (player.y > levelH + 60) hurt(true);
    } else if (A.preset === "breakout") {
      if (input.mouse.moved) { player.x = input.mouse.x - player.w / 2; input.mouse.moved = false; }
      player.x = Math.max(0, Math.min(W - player.w, player.x + dx * A.speed * 1.6 * dt));
      if (pressed("Space") || input.mouse.clicked.has(0)) launch();
    } else if (A.preset === "collector" && A.trail) {
      if (dx || dy) player.face = dx ? [dx, 0] : [0, dy];
      player.x += player.face[0] * A.speed * dt;
      player.y += player.face[1] * A.speed * dt;
      tail.unshift([player.x, player.y]);
      const per = perSegment();
      tail.length = Math.min(tail.length, tailLength * per);
      if (player.x < 0 || player.y < 0 || player.x + player.w > W || player.y + player.h > H) hurt();
      for (let i = per * 3; i < tail.length; i += 1) {
        if (Math.hypot(tail[i][0] - player.x, tail[i][1] - player.y) < player.w * 0.55) { hurt(); break; }
      }
    } else {
      const len = Math.hypot(dx, dy) || 1;
      if (dx || dy) player.face = [dx / len, dy / len];
      player.x = Math.max(0, Math.min(W - player.w, player.x + (dx / len) * A.speed * dt));
      player.y = Math.max(0, Math.min(H - player.h, player.y + (dy / len) * A.speed * dt));
      if (A.preset === "top_down_shooter" && down("Space") && (timers.shot || 0) <= 0) {
        timers.shot = 0.18;
        const s = 520;
        objects.push({ id: nextId++, name: "shot", role: "shot", shape: "circle", color: "#fefae0", w: 8, h: 8,
          x: player.x + player.w / 2 - 4, y: player.y + player.h / 2 - 4, vx: player.face[0] * s, vy: player.face[1] * s, t: 0 });
        beep(980, 30, "square", 0.02);
      }
    }
  }

  function updateThing(o, dt) {
    o.t += dt;
    const cx = player.x + player.w / 2, cy = player.y + player.h / 2;
    switch (o.behaviour) {
      case "chase": {
        const ax = cx - (o.x + o.w / 2), ay = A.preset === "platformer" ? 0 : cy - (o.y + o.h / 2);
        const d = Math.hypot(ax, ay) || 1;
        o.vx = (ax / d) * o.speed;
        if (A.preset !== "platformer") o.vy = (ay / d) * o.speed;
        break;
      }
      case "patrol":
        if (A.preset === "platformer") {
          const ahead = o.dir > 0 ? o.x + o.w + 2 : o.x - 2;
          if (o.hitWall || !solidAt(Math.floor(ahead / TILE), Math.floor((o.y + o.h + 4) / TILE))) o.dir *= -1;
          o.hitWall = false;
          o.vx = o.dir * o.speed;
        } else {
          o.vx = o.dir * o.speed;
          if (o.x < 0 || o.x + o.w > levelW) o.dir *= -1;
        }
        break;
      case "fall":
        o.vy = o.speed || 120;
        o.vx = 0;
        break;
      case "bounce":
      case "wander":
        if (o.behaviour === "wander" && world.random() < 0.01) {
          const a = world.random() * Math.PI * 2;
          o.vx = Math.cos(a) * o.speed;
          o.vy = Math.sin(a) * o.speed;
        }
        if (A.preset === "platformer" && o.behaviour === "bounce" && o.onGround) o.vy = -Math.sqrt(2 * GRAVITY * TILE * 1.5);
        break;
      default:
        o.vx = 0;
        o.vy = 0;
    }
    if (A.preset === "platformer" && o.role !== "exit" && o.role !== "hazard" && o.behaviour !== "static") moveWithTiles(o, dt, o.behaviour === "fall" ? 0 : GRAVITY);
    else {
      o.x += o.vx * dt;
      o.y += o.vy * dt;
      if (o.behaviour === "bounce" || o.behaviour === "wander") {
        if (o.x < 0 || o.x + o.w > levelW) { o.vx *= -1; o.x = Math.max(0, Math.min(levelW - o.w, o.x)); }
        if (o.y < 0 || o.y + o.h > levelH) { o.vy *= -1; o.y = Math.max(0, Math.min(levelH - o.h, o.y)); }
      }
    }
    if (o.behaviour === "fall" && o.y > levelH + 40) remove(o);
    if (o.behaviour === "chase" && A.preset !== "platformer") { o.x = Math.max(-o.w, Math.min(levelW, o.x)); }
  }

  function updateBall(dt) {
    if (ball.stuck) {
      ball.x = player.x + player.w / 2;
      ball.y = player.y - ball.r - 1;
      return;
    }
    ball.x += ball.vx * dt;
    ball.y += ball.vy * dt;
    if (ball.x < ball.r || ball.x > W - ball.r) { ball.vx *= -1; ball.x = Math.max(ball.r, Math.min(W - ball.r, ball.x)); beep(300, 20); }
    if (ball.y < ball.r) { ball.vy = Math.abs(ball.vy); beep(300, 20); }
    const box = { x: ball.x - ball.r, y: ball.y - ball.r, w: ball.r * 2, h: ball.r * 2 };
    if (ball.vy > 0 && overlap(box, player)) {
      const hit = (ball.x - (player.x + player.w / 2)) / (player.w / 2);
      const s = Math.hypot(ball.vx, ball.vy) * 1.01;
      ball.vx = s * Math.sin(hit * 1.05);
      ball.vy = -Math.abs(s * Math.cos(hit * 1.05));
      beep(440, 30);
    }
    for (const o of objects) {
      if (o.role !== "brick" || !overlap(box, o)) continue;
      const fromSide = ball.x < o.x || ball.x > o.x + o.w;
      if (fromSide) ball.vx *= -1; else ball.vy *= -1;
      o.hp -= 1;
      beep(600 + o.hp * 100, 30);
      if (o.hp <= 0) {
        remove(o);
        world.addScore(o.points);
        burst(o.x + o.w / 2, o.y + o.h / 2, o.color);
        hook("onCollide", { name: "ball", role: "ball" }, info(o));
        const drop = (A.things || []).find((k) => k.role === "pickup");
        if (drop && world.random() < 0.15) spawn(drop.name, o.x + o.w / 2 - drop.size / 2, o.y, { behaviour: "fall", speed: drop.speed || 140 });
      }
      break;
    }
    if (ball.y > H + 20) hurt(true);
  }

  function update(dt) {
    alive += dt;
    invulnerable = Math.max(0, invulnerable - dt);
    for (const k in timers) timers[k] -= dt;
    if (pressed("KeyN") && test) nextLevel();
    updatePlayer(dt);
    if (A.preset === "breakout") updateBall(dt);

    for (const k of A.things || []) {
      if (!k.spawn_every) continue;
      timers[`spawn:${k.name}`] = (timers[`spawn:${k.name}`] ?? k.spawn_every) ;
      if (timers[`spawn:${k.name}`] <= 0) {
        timers[`spawn:${k.name}`] = k.spawn_every;
        if (objects.filter((o) => o.name === k.name).length < (k.max_alive || 8)) spawn(k.name, ...spawnPoint(k.spawn_at, k.size));
      }
    }
    for (const o of [...objects]) if (o.role !== "brick") updateThing(o, dt);

    for (const shot of objects.filter((o) => o.role === "shot")) {
      shot.t += dt;
      if (shot.t > 1.6 || shot.x < -20 || shot.y < -20 || shot.x > W + 20 || shot.y > H + 20) { remove(shot); continue; }
      const target = objects.find((o) => o.role === "enemy" && overlap(shot, o));
      if (target) {
        remove(shot);
        target.hp -= 1;
        burst(shot.x, shot.y, target.color);
        if (target.hp <= 0) {
          remove(target);
          world.addScore(target.points || 0);
          beep(200, 80, "square");
          hook("onCollide", { name: "shot", role: "shot" }, info(target));
        }
      }
    }

    for (const o of [...objects]) {
      if (!overlap(player, o)) continue;
      if (o.role === "pickup") collect(o);
      else if (o.role === "exit") nextLevel();
      else if (o.role === "enemy" && A.preset === "platformer" && player.vy > 0 && player.y + player.h - o.y < 16) {
        o.hp -= 1;
        player.vy = -Math.sqrt(2 * GRAVITY * TILE * 1.2);
        beep(260, 80);
        if (o.hp <= 0) { remove(o); world.addScore(o.points || 0); burst(o.x + o.w / 2, o.y + o.h / 2, o.color); hook("onCollide", { name: "player", role: "player" }, info(o)); }
      } else if (o.role === "enemy" || o.role === "hazard") {
        if (hurt()) hook("onCollide", { name: "player", role: "player" }, info(o));
      }
    }
    if (A.preset === "breakout" && !objects.some((o) => o.role === "brick")) {
      if (level + 1 < A.levels.length) nextLevel(); else cleared = true;
    }
    if ((A.preset === "top_down_shooter" || A.preset === "collector") && !cleared) {
      const spawners = (A.things || []).some((k) => k.spawn_every > 0 && (A.preset === "collector" ? k.role === "pickup" : k.role === "enemy"));
      const left = objects.some((o) => (A.preset === "collector" ? o.role === "pickup" : o.role === "enemy"));
      if (!left && !spawners) cleared = true;
      if (!left && A.preset === "collector" && !(A.things || []).some((k) => k.spawn_every > 0)) {
        for (let i = 0; i < 6; i += 1) spawn(firstOf("pickup").name, ...spawnPoint("random", firstOf("pickup").size));
      }
    }
    for (const p of particles) { p.x += p.vx * dt; p.y += p.vy * dt; p.life -= dt; }
    for (let i = particles.length - 1; i >= 0; i -= 1) if (particles[i].life <= 0) particles.splice(i, 1);
    if (A.preset === "platformer") {
      camera.x = Math.max(0, Math.min(levelW - W, player.x + player.w / 2 - W / 2));
      camera.y = Math.max(0, Math.min(levelH - H, player.y + player.h / 2 - H / 2));
    }
  }

  // ---------------------------------------------------------------------------- drawing

  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  function drawThing(o) {
    const x = o.x - camera.x, y = o.y - camera.y;
    if (o.look) {
      ctx.font = `${Math.round(o.h * 0.95)}px serif`;
      ctx.fillText(o.look, x + o.w / 2, y + o.h / 2 + 1);
      return;
    }
    ctx.fillStyle = o.color;
    if (o.shape === "circle") { ctx.beginPath(); ctx.arc(x + o.w / 2, y + o.h / 2, o.w / 2, 0, Math.PI * 2); ctx.fill(); }
    else if (o.shape === "spike") {
      ctx.beginPath();
      for (let i = 0; i < 3; i += 1) { const sx = x + (i * o.w) / 3; ctx.moveTo(sx, y + o.h); ctx.lineTo(sx + o.w / 6, y); ctx.lineTo(sx + o.w / 3, y + o.h); }
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.roundRect ? ctx.roundRect(x, y, o.w, o.h, 5) : ctx.rect(x, y, o.w, o.h);
      ctx.fill();
      if (o.role === "enemy") { ctx.fillStyle = "#fff"; ctx.fillRect(x + o.w * 0.25, y + o.h * 0.3, 4, 4); ctx.fillRect(x + o.w * 0.65, y + o.h * 0.3, 4, 4); }
    }
  }

  function render() {
    ctx.fillStyle = A.background;
    ctx.fillRect(0, 0, W, H);
    if (A.preset === "platformer") {
      const x0 = Math.floor(camera.x / TILE), y0 = Math.floor(camera.y / TILE);
      for (let ty = y0; ty <= y0 + Math.ceil(H / TILE) + 1; ty += 1) for (let tx = x0; tx <= x0 + Math.ceil(W / TILE) + 1; tx += 1) {
        if (!solidAt(tx, ty)) continue;
        const x = tx * TILE - camera.x, y = ty * TILE - camera.y;
        ctx.fillStyle = "#3d405b";
        ctx.fillRect(x, y, TILE, TILE);
        if (!solidAt(tx, ty - 1)) { ctx.fillStyle = "#81b29a"; ctx.fillRect(x, y, TILE, 6); }
        ctx.strokeStyle = "rgba(0,0,0,0.18)";
        ctx.strokeRect(x + 0.5, y + 0.5, TILE - 1, TILE - 1);
      }
    } else {
      ctx.strokeStyle = "rgba(255,255,255,0.04)";
      for (let x = 0; x < W; x += 40) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
      for (let y = 0; y < H; y += 40) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    }
    for (const o of objects) drawThing(o);
    if (A.preset === "collector" && A.trail) {
      ctx.fillStyle = A.player_color;
      const per = perSegment();
      for (let i = per; i < tail.length; i += per) {
        ctx.globalAlpha = 0.45 + 0.5 * (1 - i / tail.length);
        ctx.fillRect(tail[i][0] + 2, tail[i][1] + 2, player.w - 4, player.h - 4);
      }
      ctx.globalAlpha = 1;
    }
    if (A.preset === "breakout") {
      ctx.fillStyle = "#fefae0";
      ctx.beginPath();
      ctx.arc(ball.x, ball.y, ball.r, 0, Math.PI * 2);
      ctx.fill();
    }
    if (!(invulnerable > 0 && Math.floor(invulnerable * 10) % 2 === 0)) {
      drawThing({ ...player, look: A.preset === "breakout" ? "" : A.player_look, color: A.player_color, shape: "rect", role: "player" });
    }
    for (const p of particles) { ctx.globalAlpha = Math.max(0, p.life * 2); ctx.fillStyle = p.color; ctx.fillRect(p.x - camera.x, p.y - camera.y, 3, 3); }
    ctx.globalAlpha = 1;
    if (A.preset === "breakout" && ball.stuck && !test) {
      ctx.fillStyle = "rgba(255,255,255,0.7)";
      ctx.font = "14px sans-serif";
      ctx.fillText("Press Space to launch", W / 2, H - 80);
    }
  }

  // ---------------------------------------------------------------------------- mouse (breakout paddle, clicks)

  canvas.addEventListener("mousemove", (e) => {
    const r = canvas.getBoundingClientRect();
    input.mouse.x = ((e.clientX - r.left) / r.width) * W;
    input.mouse.y = ((e.clientY - r.top) / r.height) * H;
    input.mouse.moved = true;
  });
  canvas.addEventListener("mousedown", (e) => { canvas.focus(); input.mouse.clicked.add(e.button); });

  // ---------------------------------------------------------------------------- goals, world API, tests

  const goalList = A.goals && A.goals.length ? A.goals
    : [{ type: { platformer: "clear", breakout: "clear", top_down_shooter: "score", collector: "score" }[A.preset], target: A.preset === "collector" ? 200 : 500,
      text: { platformer: "Reach the exit of every level", breakout: "Break every brick", top_down_shooter: "Score 500 points", collector: "Score 200 points" }[A.preset] }];
  function goals() {
    return goalList.map((g) => {
      if (g.type === "score") return { text: g.text, progress: world.score, total: g.target, done: world.score >= g.target };
      if (g.type === "survive") return { text: g.text, progress: Math.floor(alive), total: g.target, done: alive >= g.target };
      return { text: g.text, progress: A.preset === "platformer" ? level + (cleared ? 1 : 0) : 0, total: A.preset === "platformer" ? A.levels.length : 0, done: cleared };
    });
  }

  Object.assign(world, {
    player,
    width: W,
    height: H,
    get lives() { return lives; },
    set lives(n) { lives = Math.max(0, Math.floor(n)); },
    get level() { return level + 1; },
    spawn: (name, x, y) => { const o = spawn(name, x ?? world.random() * (W - 30), y ?? world.random() * (H - 30)); return o ? info(o) : null; },
    remove: (o) => remove(typeof o === "object" ? o.id : o),
    objects: (name) => objects.filter((o) => !name || o.name === name).map(info),
    loseLife: () => hurt(true),
    nextLevel,
  });

  loadLevel(0);

  const actions = {
    things: () => (A.things || []).map((k) => ({ name: k.name, role: k.role })),
    spawnAtPlayer: ({ name }) => {
      const o = spawn(name, player.x, player.y, { behaviour: "static", speed: 0, vx: 0, vy: 0 });
      return o ? info(o) : null;
    },
    hurt: () => hurt(true),
    addScore: ({ n }) => { world.addScore(n); return world.score; },
    clear: () => {
      if (A.preset === "platformer") {
        const exit = objects.find((o) => o.role === "exit");
        if (exit) Object.assign(player, { x: exit.x, y: exit.y + exit.h - player.h - 1, vx: 0, vy: 0 });
        return !!exit;
      }
      objects = objects.filter((o) => !["brick", "enemy", "pickup"].includes(o.role));
      return true;
    },
    launch: () => launch(),
    teleport: ({ x, y }) => { Object.assign(player, { x, y, vx: 0, vy: 0 }); return true; },
    levels: () => (A.levels || []).length,
    invulnerable: () => invulnerable,
  };

  return {
    update,
    render,
    goals,
    lost: () => lives <= 0,
    lostText: () => "Out of lives",
    act: (name, args) => {
      if (!actions[name]) throw new Error(`unknown test action ${name}`);
      return actions[name](args);
    },
    state: () => ({
      engine: "arcade",
      preset: A.preset,
      player: { x: player.x, y: player.y, vx: player.vx, vy: player.vy, onGround: !!player.onGround },
      lives,
      level: level + 1,
      cleared,
      alive: Math.round(alive * 10) / 10,
      tail: tailLength,
      ball: A.preset === "breakout" ? { x: ball.x, y: ball.y, stuck: ball.stuck } : null,
      objects: objects.reduce((m, o) => ({ ...m, [o.name]: (m[o.name] || 0) + 1 }), {}),
    }),
    hudText: () => `${"♥".repeat(Math.max(0, lives))}${A.preset === "platformer" && A.levels.length > 1 ? `  · level ${level + 1}/${A.levels.length}` : ""}`,
    touch: A.preset === "platformer"
      ? [{ label: "◀", code: "ArrowLeft" }, { label: "▶", code: "ArrowRight" }, { label: "⤒", code: "Space" }]
      : A.preset === "breakout"
        ? [{ label: "◀", code: "ArrowLeft" }, { label: "●", code: "Space" }, { label: "▶", code: "ArrowRight" }]
        : [{ label: "▲", code: "ArrowUp" }, { label: "◀", code: "ArrowLeft" }, { label: "▼", code: "ArrowDown" }, { label: "▶", code: "ArrowRight" },
          ...(A.preset === "top_down_shooter" ? [{ label: "✹", code: "Space" }] : [])],
  };
}
