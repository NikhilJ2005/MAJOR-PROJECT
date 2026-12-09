// VibeStack voxel engine (verified code): a block world you can walk, break and build in.
// Flat-coloured blocks from game.json's palette, seeded terrain, first-person controls, goals, save/load.
import * as THREE from "../vendor/three.min.js";

const CHUNK = 16;
const GRAVITY = 28;
const PLAYER_W = 0.6;
const PLAYER_H = 1.8;
const EYE = 1.62;
const FACES = [
  // normal, the 4 corners (unit cube), shade
  { n: [1, 0, 0], c: [[1, 0, 0], [1, 1, 0], [1, 1, 1], [1, 0, 1]], s: 0.8 },
  { n: [-1, 0, 0], c: [[0, 0, 1], [0, 1, 1], [0, 1, 0], [0, 0, 0]], s: 0.8 },
  { n: [0, 1, 0], c: [[0, 1, 1], [1, 1, 1], [1, 1, 0], [0, 1, 0]], s: 1.0 },
  { n: [0, -1, 0], c: [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]], s: 0.55 },
  { n: [0, 0, 1], c: [[1, 0, 1], [1, 1, 1], [0, 1, 1], [0, 0, 1]], s: 0.7 },
  { n: [0, 0, -1], c: [[0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]], s: 0.7 },
];

export async function createEngine({ cfg, world, hook, input, stage, hud, beep, test, params }) {
  const V = cfg.voxel;
  const SX = V.size_x, SY = V.size_y, SZ = V.size_z;
  const palette = V.palette;
  const id = Object.fromEntries(palette.map((b, i) => [b.name, i + 1]));
  const info = [null, ...palette];
  const byRole = (role) => palette.findIndex((b) => b.role === role) + 1 || 0;
  const roles = {
    surface: byRole("surface") || byRole("snow") || byRole("sand") || 1,
    soil: byRole("soil"), stone: byRole("stone") || 1, sand: byRole("sand"), water: byRole("water"),
    wood: byRole("wood"), leaves: byRole("leaves"), snow: byRole("snow"),
  };
  const ores = palette.map((b, i) => (b.role === "ore" ? i + 1 : 0)).filter(Boolean);

  // ---------------------------------------------------------------------------- the world

  const blocks = new Uint8Array(SX * SY * SZ);
  const at = (x, y, z) => x + SX * (z + SZ * y);
  const inside = (x, y, z) => x >= 0 && y >= 0 && z >= 0 && x < SX && y < SY && z < SZ;
  const get = (x, y, z) => (inside(x, y, z) ? blocks[at(x, y, z)] : y < 0 ? roles.stone : 0);
  const solid = (b) => b > 0 && info[b].solid;
  const solidAt = (x, y, z) => {
    if (x < 0 || z < 0 || x >= SX || z >= SZ) return true;  // the world's edge is a wall
    return y < 0 || solid(get(x, y, z));
  };
  const diff = new Map();  // changes since the world was generated (what save keeps)

  function hash(x, z, salt) {
    let h = (Math.imul(x, 374761393) + Math.imul(z, 668265263) + Math.imul(V.seed + salt, 1442695041)) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }
  function noise(x, z, scale, salt = 0) {
    const fx = x / scale, fz = z / scale;
    const x0 = Math.floor(fx), z0 = Math.floor(fz);
    const tx = fx - x0, tz = fz - z0;
    const sx = tx * tx * (3 - 2 * tx), sz = tz * tz * (3 - 2 * tz);
    const a = hash(x0, z0, salt), b = hash(x0 + 1, z0, salt), c = hash(x0, z0 + 1, salt), d = hash(x0 + 1, z0 + 1, salt);
    return a + (b - a) * sx + (c - a) * sz + (a - b - c + d) * sx * sz;
  }
  const base = Math.floor(SY * 0.3);
  function heightAt(x, z) {
    let h;
    switch (V.terrain) {
      case "plains": h = base + noise(x, z, 32) * 4 + noise(x, z, 12, 1) * 1.5; break;
      case "islands": {
        const m = noise(x, z, 30) * 0.8 + noise(x, z, 11, 2) * 0.35;
        h = m > 0.55 ? V.water_level + 1 + (m - 0.55) * 34 + noise(x, z, 9, 3) * 2 : V.water_level - 2 - noise(x, z, 20, 4) * 4;
        break;
      }
      case "desert": h = base + noise(x, z, 44) * 6 + noise(x, z, 15, 1) * 2.5; break;
      case "snow": h = base + noise(x, z, 34) * 20 + noise(x, z, 10, 1) * 4; break;
      default: h = base + noise(x, z, 40) * 15 + noise(x, z, 13, 1) * 4;
    }
    return Math.max(2, Math.min(SY - 10, Math.floor(h)));
  }

  const tops = new Int16Array(SX * SZ);
  function generate() {
    const rand = (salt) => (x, z) => hash(x, z, salt);
    const oreRand = rand(77);
    for (let x = 0; x < SX; x += 1) {
      for (let z = 0; z < SZ; z += 1) {
        const h = heightAt(x, z);
        tops[x + SX * z] = h;
        const beach = roles.sand && h <= V.water_level + 1;
        let top = roles.surface;
        if (V.terrain === "desert" && roles.sand) top = roles.sand;
        else if (beach) top = roles.sand;
        else if (roles.snow && (V.terrain === "snow" || h > base + 14)) top = roles.snow;
        for (let y = 0; y <= h; y += 1) {
          let b = roles.stone;
          if (y === h) b = top;
          else if (y > h - 4) b = roles.soil || (top === roles.sand ? roles.sand : roles.stone);
          if (b === roles.stone && ores.length && y < h - 3 && y > 0 && oreRand(x * 31 + y, z * 17 + y) < 0.018) {
            b = ores[Math.floor(oreRand(x + y * 7, z) * ores.length) % ores.length];
          }
          blocks[at(x, y, z)] = b;
        }
        if (roles.water) for (let y = h + 1; y <= V.water_level; y += 1) blocks[at(x, y, z)] = roles.water;
      }
    }
    // Ore on the surface too (a few per 32x32), so collecting goals can be reached by walking about.
    for (const ore of ores) {
      for (let i = 0; i < (SX * SZ) / 260; i += 1) {
        const x = Math.floor(hash(i, ore, 91) * SX), z = Math.floor(hash(ore, i, 92) * SZ);
        const h = tops[x + SX * z];
        if (h > V.water_level && h + 1 < SY) blocks[at(x, h + 1, z)] = ore;
      }
    }
    if (V.trees && roles.wood && roles.leaves) {
      for (let i = 0; i < (SX * SZ) / 170; i += 1) {
        const x = 3 + Math.floor(hash(i, 5, 13) * (SX - 6)), z = 3 + Math.floor(hash(5, i, 14) * (SZ - 6));
        const h = tops[x + SX * z];
        const ground = blocks[at(x, h, z)];
        if (h <= V.water_level || ground === roles.sand || h + 8 >= SY) continue;
        const trunk = 4 + Math.floor(hash(i, 9, 15) * 2);
        for (let y = 1; y <= trunk; y += 1) blocks[at(x, h + y, z)] = roles.wood;
        for (let dy = trunk - 1; dy <= trunk + 1; dy += 1) {
          const r = dy === trunk + 1 ? 1 : 2;
          for (let dx = -r; dx <= r; dx += 1) for (let dz = -r; dz <= r; dz += 1) {
            if (Math.abs(dx) === r && Math.abs(dz) === r && hash(x + dx, z + dz, dy) < 0.5) continue;
            const p = [x + dx, h + dy, z + dz];
            if (inside(...p) && !blocks[at(...p)]) blocks[at(...p)] = roles.leaves;
          }
        }
      }
    }
  }
  generate();

  // ---------------------------------------------------------------------------- rendering

  const scene = new THREE.Scene();
  const sky = new THREE.Color(V.sky);
  const night = new THREE.Color("#0b1026");
  scene.background = sky.clone();
  scene.fog = new THREE.Fog(sky.clone(), 28, Math.max(60, Math.min(SX, SZ) * 0.9));
  const camera = new THREE.PerspectiveCamera(72, 1, 0.05, 400);
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: test, powerPreference: "high-performance" });
  } catch (e) {
    throw new Error("This game needs WebGL, which this browser has turned off.");
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5));
  stage.appendChild(renderer.domElement);
  renderer.domElement.tabIndex = 0;
  function resize() {
    const w = innerWidth, h = innerHeight;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  resize();

  const hemi = new THREE.HemisphereLight(0xffffff, 0x445566, 1.15);
  const sun = new THREE.DirectionalLight(0xffffff, 1.5);
  sun.position.set(0.5, 1, 0.3);
  scene.add(hemi, sun, new THREE.AmbientLight(0xffffff, 0.15));

  const solidMat = new THREE.MeshLambertMaterial({ vertexColors: true });
  const glowMat = new THREE.MeshBasicMaterial({ vertexColors: true });
  const waterMat = new THREE.MeshLambertMaterial({ vertexColors: true, transparent: true, opacity: 0.68, depthWrite: false });
  const colors = info.map((b) => (b ? new THREE.Color(b.color) : null));

  const chunks = new Map();
  const NCX = Math.ceil(SX / CHUNK), NCZ = Math.ceil(SZ / CHUNK);

  function buildChunk(cx, cz) {
    const parts = { solid: [[], [], [], []], glow: [[], [], [], []], water: [[], [], [], []] };
    for (let x = cx * CHUNK; x < Math.min(SX, (cx + 1) * CHUNK); x += 1) {
      for (let z = cz * CHUNK; z < Math.min(SZ, (cz + 1) * CHUNK); z += 1) {
        for (let y = 0; y < SY; y += 1) {
          const b = blocks[at(x, y, z)];
          if (!b) continue;
          const water = b === roles.water;
          const part = water ? parts.water : info[b].glow ? parts.glow : parts.solid;
          const tint = 0.92 + hash(x * 7 + y, z * 3 - y, 5) * 0.12;  // a little grain on every block
          for (const f of FACES) {
            const n = get(x + f.n[0], y + f.n[1], z + f.n[2]);
            const show = water ? n === 0 : n === 0 || n === roles.water || (!info[n].solid && n !== b) || info[n].glow !== info[b].glow && info[b].glow;
            if (!show) continue;
            const [pos, nor, col, idx] = part;
            const start = pos.length / 3;
            const shade = (info[b].glow ? 1 : f.s) * tint;
            const c = colors[b];
            for (const corner of f.c) {
              pos.push(x + corner[0], y + corner[1] - (water && f.n[1] === 1 ? 0.12 : 0), z + corner[2]);
              nor.push(...f.n);
              col.push(c.r * shade, c.g * shade, c.b * shade);
            }
            idx.push(start, start + 1, start + 2, start, start + 2, start + 3);
          }
        }
      }
    }
    const key = `${cx},${cz}`;
    const old = chunks.get(key);
    if (old) for (const m of old) { scene.remove(m); m.geometry.dispose(); }
    const meshes = [];
    for (const [name, mat] of [["solid", solidMat], ["glow", glowMat], ["water", waterMat]]) {
      const [pos, nor, col, idx] = parts[name];
      if (!idx.length) continue;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
      g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      g.setIndex(idx);
      const mesh = new THREE.Mesh(g, mat);
      if (name === "water") mesh.renderOrder = 1;
      scene.add(mesh);
      meshes.push(mesh);
    }
    chunks.set(key, meshes);
  }
  for (let cx = 0; cx < NCX; cx += 1) for (let cz = 0; cz < NCZ; cz += 1) buildChunk(cx, cz);

  const dirty = new Set();
  function setBlock(x, y, z, b, record = true) {
    if (!inside(x, y, z)) return false;
    blocks[at(x, y, z)] = b;
    if (record) diff.set(at(x, y, z), b);
    const cx = Math.floor(x / CHUNK), cz = Math.floor(z / CHUNK);
    dirty.add(`${cx},${cz}`);
    if (x % CHUNK === 0 && cx > 0) dirty.add(`${cx - 1},${cz}`);
    if (x % CHUNK === CHUNK - 1 && cx < NCX - 1) dirty.add(`${cx + 1},${cz}`);
    if (z % CHUNK === 0 && cz > 0) dirty.add(`${cx},${cz - 1}`);
    if (z % CHUNK === CHUNK - 1 && cz < NCZ - 1) dirty.add(`${cx},${cz + 1}`);
    return true;
  }

  const highlight = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1.002, 1.002, 1.002)),
    new THREE.LineBasicMaterial({ color: 0x111111 }));
  highlight.visible = false;
  scene.add(highlight);

  // ---------------------------------------------------------------------------- creatures (they just wander)

  const creatures = [];
  for (const kind of V.creatures || []) {
    for (let i = 0; i < kind.count; i += 1) {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(kind.size, kind.size * 0.8, kind.size * 1.2),
        new THREE.MeshLambertMaterial({ color: kind.color }));
      const c = { mesh, x: 0, z: 0, tx: 0, tz: 0, size: kind.size, name: kind.name };
      c.x = c.tx = 4 + world.random() * (SX - 8);
      c.z = c.tz = 4 + world.random() * (SZ - 8);
      scene.add(mesh);
      creatures.push(c);
    }
  }
  const groundAt = (x, z) => {
    const ix = Math.floor(x), iz = Math.floor(z);
    for (let y = SY - 1; y >= 0; y -= 1) if (solid(get(ix, y, iz))) return y + 1;
    return 0;
  };

  // ---------------------------------------------------------------------------- the player

  function spawnPoint() {
    const cx = Math.floor(SX / 2), cz = Math.floor(SZ / 2);
    for (let r = 0; r < Math.max(SX, SZ) / 2; r += 1) {
      for (let dx = -r; dx <= r; dx += 1) for (let dz = -r; dz <= r; dz += 1) {
        if (Math.max(Math.abs(dx), Math.abs(dz)) !== r) continue;
        const x = cx + dx, z = cz + dz;
        if (!inside(x, 0, z)) continue;
        const g = groundAt(x + 0.5, z + 0.5);
        if (g > V.water_level && g + 2 < SY && get(x, g - 1, z) !== roles.water) return { x: x + 0.5, y: g + 0.01, z: z + 0.5 };
      }
    }
    return { x: cx + 0.5, y: SY - 4, z: cz + 0.5 };
  }
  const player = { ...spawnPoint(), vx: 0, vy: 0, vz: 0, yaw: Math.PI * 0.25, pitch: -0.25, onGround: false, fly: false };
  const placeable = palette.map((b, i) => i + 1).filter((b) => info[b].solid && b !== roles.water).slice(0, 9);
  let selected = 0;
  const inventory = Object.fromEntries(palette.map((b) => [b.name, 0]));
  const collected = Object.fromEntries(palette.map((b) => [b.name, 0]));
  const placed = Object.fromEntries(palette.map((b) => [b.name, 0]));
  const placedAt = new Set();
  let tower = 0;
  let walked = 0;

  function collides(px, py, pz) {
    const h = PLAYER_W / 2;
    for (let x = Math.floor(px - h); x <= Math.floor(px + h); x += 1)
      for (let y = Math.floor(py); y <= Math.floor(py + PLAYER_H - 0.01); y += 1)
        for (let z = Math.floor(pz - h); z <= Math.floor(pz + h); z += 1) if (solidAt(x, y, z)) return true;
    return false;
  }
  const inWater = () => get(Math.floor(player.x), Math.floor(player.y + 0.4), Math.floor(player.z)) === roles.water && !!roles.water;

  function look(dx, dy) {
    player.yaw -= dx * 0.0025;
    player.pitch = Math.max(-1.55, Math.min(1.55, player.pitch - dy * 0.0025));
  }
  function forward() {
    return [-Math.sin(player.yaw) * Math.cos(player.pitch), Math.sin(player.pitch), -Math.cos(player.yaw) * Math.cos(player.pitch)];
  }

  /** The block the player looks at (voxel ray walk), and the face it was hit on. */
  function raycast() {
    const o = [player.x, player.y + EYE, player.z];
    const d = forward();
    let [x, y, z] = o.map(Math.floor);
    const step = d.map((v) => (v > 0 ? 1 : -1));
    const tDelta = d.map((v) => (v === 0 ? Infinity : Math.abs(1 / v)));
    const tMax = d.map((v, i) => (v === 0 ? Infinity : (v > 0 ? Math.floor(o[i]) + 1 - o[i] : o[i] - Math.floor(o[i])) * tDelta[i]));
    let normal = [0, 0, 0];
    for (let t = 0; t <= V.reach;) {
      const b = get(x, y, z);
      if (b && b !== roles.water && inside(x, y, z)) return { x, y, z, nx: normal[0], ny: normal[1], nz: normal[2], block: info[b].name };
      const axis = tMax[0] < tMax[1] ? (tMax[0] < tMax[2] ? 0 : 2) : tMax[1] < tMax[2] ? 1 : 2;
      t = tMax[axis];
      tMax[axis] += tDelta[axis];
      if (axis === 0) x += step[0]; else if (axis === 1) y += step[1]; else z += step[2];
      normal = [0, 0, 0];
      normal[axis] = -step[axis];
    }
    return null;
  }

  function towerAt(x, y, z) {
    let n = 0;
    while (placedAt.has(at(x, y - n, z))) n += 1;
    return n;
  }

  function mine(x, y, z) {
    const b = get(x, y, z);
    if (!b || b === roles.water || !info[b].breakable || y <= 0 || !inside(x, y, z)) return false;
    setBlock(x, y, z, 0);
    placedAt.delete(at(x, y, z));
    const name = info[b].name;
    inventory[name] += 1;
    collected[name] += 1;
    beep(320 + (b * 37) % 200, 50);
    hook("onBlockBroken", { x, y, z, block: name });
    return true;
  }

  function placeAt(x, y, z, name) {
    const b = id[name];
    if (!b || !inside(x, y, z) || (get(x, y, z) && get(x, y, z) !== roles.water)) return false;
    const h = PLAYER_W / 2;
    const hitsPlayer = x + 1 > player.x - h && x < player.x + h && z + 1 > player.z - h && z < player.z + h && y + 1 > player.y && y < player.y + PLAYER_H;
    if (hitsPlayer && info[b].solid) return false;
    if (!V.creative && inventory[name] <= 0) return false;
    setBlock(x, y, z, b);
    if (!V.creative) inventory[name] -= 1;
    placed[name] += 1;
    placedAt.add(at(x, y, z));
    tower = Math.max(tower, towerAt(x, y, z));
    beep(520, 40, "triangle");
    hook("onBlockPlaced", { x, y, z, block: name });
    return true;
  }

  function breakTarget() {
    const hit = raycast();
    return hit ? mine(hit.x, hit.y, hit.z) : false;
  }
  function placeTarget(name) {
    const hit = raycast();
    if (!hit || !placeable.length) return false;
    return placeAt(hit.x + hit.nx, hit.y + hit.ny, hit.z + hit.nz, name || info[placeable[selected]].name);
  }

  // ---------------------------------------------------------------------------- mouse and pointer lock

  const canvas = renderer.domElement;
  let locked = false;
  let dragging = null;
  document.addEventListener("pointerlockchange", () => { locked = document.pointerLockElement === canvas; });
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("mousedown", (e) => {
    canvas.focus();
    if (!locked && canvas.requestPointerLock && !test) {
      try { const p = canvas.requestPointerLock(); if (p && p.catch) p.catch(() => {}); } catch {}
    }
    dragging = { x: e.clientX, y: e.clientY, moved: false, button: e.button };
    if (locked) input.mouse.clicked.add(e.button);
  });
  addEventListener("mouseup", (e) => {
    if (!locked && dragging && !dragging.moved) input.mouse.clicked.add(dragging.button);
    dragging = null;
  });
  addEventListener("mousemove", (e) => {
    if (locked) look(e.movementX, e.movementY);
    else if (dragging) {
      const dx = e.clientX - dragging.x, dy = e.clientY - dragging.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) dragging.moved = true;
      look(dx * 1.6, dy * 1.6);
      dragging.x = e.clientX;
      dragging.y = e.clientY;
    }
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    selected = (selected + (e.deltaY > 0 ? 1 : placeable.length - 1)) % Math.max(1, placeable.length);
  }, { passive: false });
  let touchLook = null;
  canvas.addEventListener("touchstart", (e) => { touchLook = { x: e.touches[0].clientX, y: e.touches[0].clientY }; }, { passive: true });
  canvas.addEventListener("touchmove", (e) => {
    if (!touchLook) return;
    const t = e.touches[0];
    look((t.clientX - touchLook.x) * 2.2, (t.clientY - touchLook.y) * 2.2);
    touchLook = { x: t.clientX, y: t.clientY };
  }, { passive: true });

  // ---------------------------------------------------------------------------- HUD: crosshair and hotbar

  const extra = document.createElement("div");
  extra.innerHTML = `<div class="crosshair"></div><div class="slotname" id="slotname"></div><div class="hotbar" id="hotbar"></div>
    <div class="hint" id="vhint">Click the world to look around · Left click breaks · Right click places</div>`;
  hud.appendChild(extra);
  let lastBar = "";
  function drawBar() {
    const key = selected + JSON.stringify(inventory);
    if (key === lastBar) return;
    lastBar = key;
    document.getElementById("hotbar").innerHTML = placeable.map((b, i) => `<div class="slot ${i === selected ? "on" : ""}" style="background:${info[b].color}">
      <span class="n">${i + 1}</span>${V.creative ? "∞" : inventory[info[b].name]}</div>`).join("");
    document.getElementById("slotname").textContent = placeable.length ? info[placeable[selected]].name.replace(/_/g, " ") : "";
  }

  // ---------------------------------------------------------------------------- saving

  const saveKey = `vibestack-voxel:${cfg.title}`;
  function save() {
    localStorage.setItem(saveKey, JSON.stringify({ diff: [...diff], player: { x: player.x, y: player.y, z: player.z },
      inventory, collected, placed, placedAt: [...placedAt], tower, walked, score: world.score }));
    return true;
  }
  function load() {
    const raw = localStorage.getItem(saveKey);
    if (!raw) return false;
    try {
      const s = JSON.parse(raw);
      for (const [i, b] of s.diff) {
        const y = Math.floor(i / (SX * SZ)), rest = i % (SX * SZ), z = Math.floor(rest / SX), x = rest % SX;
        setBlock(x, y, z, b);
      }
      Object.assign(player, s.player);
      Object.assign(inventory, s.inventory);
      Object.assign(collected, s.collected);
      Object.assign(placed, s.placed);
      for (const i of s.placedAt || []) placedAt.add(i);
      tower = s.tower || 0;
      walked = s.walked || 0;
      world.score = s.score || 0;
      return true;
    } catch {
      return false;
    }
  }
  if (!test || params.has("load")) load();
  let autosave = 0;

  // ---------------------------------------------------------------------------- one tick

  const keys = input.keys;
  const down = (...codes) => codes.some((c) => keys.has(c));
  function update(dt) {
    for (let i = 1; i <= 9; i += 1) if (input.pressed.has(`Digit${i}`) && i <= placeable.length) selected = i - 1;
    if (input.pressed.has("KeyF") && V.fly) { player.fly = !player.fly; player.vy = 0; }
    if (input.mouse.clicked.has(0) || input.pressed.has("KeyJ")) breakTarget();
    if (input.mouse.clicked.has(2) || input.pressed.has("KeyK")) placeTarget();
    const turn = (down("KeyQ") ? 1 : 0) - (down("KeyE") ? 1 : 0);
    if (turn) player.yaw += turn * 2.2 * dt;

    const water = inWater();
    const speed = V.speed * (water ? 0.6 : 1) * (down("ShiftLeft", "ShiftRight") && !player.fly ? 1.5 : 1);
    const f = (down("KeyW", "ArrowUp") ? 1 : 0) - (down("KeyS", "ArrowDown") ? 1 : 0);
    const s = (down("KeyD", "ArrowRight") ? 1 : 0) - (down("KeyA", "ArrowLeft") ? 1 : 0);
    const len = Math.hypot(f, s) || 1;
    const sin = Math.sin(player.yaw), cos = Math.cos(player.yaw);
    const wantX = ((-sin * f + cos * s) / len) * speed, wantZ = ((-cos * f - sin * s) / len) * speed;
    const grip = player.onGround || player.fly || water ? 12 : 3;
    player.vx += (wantX - player.vx) * Math.min(1, grip * dt);
    player.vz += (wantZ - player.vz) * Math.min(1, grip * dt);
    if (player.fly) {
      player.vy = ((down("Space") ? 1 : 0) - (down("ShiftLeft", "ControlLeft") ? 1 : 0)) * V.speed;
    } else {
      player.vy -= GRAVITY * (water ? 0.3 : 1) * dt;
      if (water) player.vy = Math.max(player.vy, -3);
      if (down("Space") && (player.onGround || water)) {
        player.vy = water ? 4 : Math.sqrt(2 * GRAVITY * (V.jump + 0.08));
        player.onGround = false;
      }
    }
    const before = [player.x, player.z];
    for (const axis of ["x", "y", "z"]) {
      const v = player[`v${axis}`] * dt;
      if (!v) continue;
      player[axis] += v;
      if (collides(player.x, player.y, player.z)) {
        player[axis] -= v;
        if (axis === "y") {
          if (v < 0) player.onGround = true;
          player.vy = 0;
        } else player[`v${axis}`] = 0;
      } else if (axis === "y") player.onGround = false;
    }
    walked += Math.hypot(player.x - before[0], player.z - before[1]);
    if (player.y < -12) Object.assign(player, spawnPoint(), { vx: 0, vy: 0, vz: 0 });

    for (const c of creatures) {
      const dx = c.tx - c.x, dz = c.tz - c.z, d = Math.hypot(dx, dz);
      if (d < 0.5 || world.random() < 0.004) {
        c.tx = Math.max(2, Math.min(SX - 2, c.x + (world.random() - 0.5) * 16));
        c.tz = Math.max(2, Math.min(SZ - 2, c.z + (world.random() - 0.5) * 16));
      } else {
        const nx = c.x + (dx / d) * 1.4 * dt, nz = c.z + (dz / d) * 1.4 * dt;
        if (Math.abs(groundAt(nx, nz) - groundAt(c.x, c.z)) <= 1) { c.x = nx; c.z = nz; } else { c.tx = c.x; c.tz = c.z; }
      }
    }
    if (V.day_night) {
      const t = (world.time % 240) / 240;
      const light = 0.35 + 0.65 * Math.max(0, Math.sin(t * Math.PI * 2 + 0.6));
      scene.background.copy(night).lerp(sky, light);
      scene.fog.color.copy(scene.background);
      sun.intensity = 1.5 * light;
      hemi.intensity = 0.45 + 0.7 * light;
    }
    if (!test && (autosave += dt) > 10) { autosave = 0; save(); }
  }

  function render() {
    for (const key of dirty) { const [cx, cz] = key.split(",").map(Number); buildChunk(cx, cz); }
    dirty.clear();
    camera.position.set(player.x, player.y + EYE, player.z);
    camera.rotation.set(player.pitch, player.yaw, 0, "YXZ");
    const hit = raycast();
    highlight.visible = !!hit;
    if (hit) highlight.position.set(hit.x + 0.5, hit.y + 0.5, hit.z + 0.5);
    for (const c of creatures) c.mesh.position.set(c.x, groundAt(c.x, c.z) + c.size * 0.4, c.z);
    renderer.render(scene, camera);
    drawBar();
    const hint = document.getElementById("vhint");
    if (hint) hint.style.display = locked ? "none" : "";
  }

  function goals() {
    return (V.goals || []).map((g) => {
      const progress = g.type === "collect" ? collected[g.block] || 0 : g.type === "place" ? placed[g.block] || 0
        : g.type === "build_height" ? tower : Math.floor(walked);
      const total = g.type === "build_height" ? g.height : g.count;
      return { text: g.text, progress, total, done: progress >= total };
    });
  }

  // ---------------------------------------------------------------------------- what rules.js may use

  Object.assign(world, {
    player,
    inventory,
    getBlock: (x, y, z) => (get(x, y, z) ? info[get(x, y, z)].name : null),
    setBlock: (x, y, z, name) => setBlock(Math.floor(x), Math.floor(y), Math.floor(z), name ? id[name] || 0 : 0),
    give: (name, n = 1) => { if (name in inventory) inventory[name] += n; },
    take: (name, n = 1) => { if (name in inventory) inventory[name] = Math.max(0, inventory[name] - n); },
    heightAt: (x, z) => groundAt(x + 0.5, z + 0.5),
    size: { x: SX, y: SY, z: SZ },
  });

  // ---------------------------------------------------------------------------- test actions (the Validator)

  function find(name) {
    const b = id[name];
    let best = null, bestD = Infinity;
    for (let y = 1; y < SY; y += 1) for (let z = 0; z < SZ; z += 1) for (let x = 0; x < SX; x += 1) {
      if (blocks[at(x, y, z)] !== b) continue;
      const d = (x - player.x) ** 2 + (y - player.y) ** 2 + (z - player.z) ** 2;
      if (d < bestD) { bestD = d; best = { x, y, z }; }
    }
    return best;
  }
  const actions = {
    look: ({ yaw, pitch }) => { if (yaw !== undefined) player.yaw = yaw; if (pitch !== undefined) player.pitch = pitch; return true; },
    aim: () => raycast(),
    break: () => breakTarget(),
    place: ({ block }) => placeTarget(block),
    select: ({ block }) => { const i = placeable.indexOf(id[block]); if (i >= 0) selected = i; return i >= 0; },
    teleport: ({ x, y, z }) => { Object.assign(player, { x, y, z, vx: 0, vy: 0, vz: 0 }); return true; },
    spawn: () => spawnPoint(),
    find: ({ block }) => find(block),
    mine: ({ x, y, z }) => mine(x, y, z),
    placeAt: ({ x, y, z, block }) => placeAt(x, y, z, block),
    get: ({ x, y, z }) => (get(x, y, z) ? info[get(x, y, z)].name : null),
    give: ({ block, n }) => { world.give(block, n || 1); return inventory[block]; },
    save: () => save(),
    load: () => load(),
    clearSave: () => { localStorage.removeItem(saveKey); return true; },
    placeable: () => placeable.map((b) => info[b].name),
    // A column near the spawn with `n` free cells right above the ground (for building checks).
    freeSpot: ({ n = 1 }) => {
      const sp = spawnPoint();
      for (let r = 2; r < 30; r += 1) for (let dx = -r; dx <= r; dx += 1) for (const dz of [-r, r]) {
        const x = Math.floor(sp.x) + dx, z = Math.floor(sp.z) + dz;
        if (!inside(x, 0, z)) continue;
        const y = groundAt(x + 0.5, z + 0.5);
        let free = y + n < SY;
        for (let i = 0; free && i < n; i += 1) free = get(x, y + i, z) === 0;
        if (free) return { x, y, z };
      }
      return null;
    },
  };

  return {
    update,
    render,
    goals,
    act: (name, args) => {
      if (!actions[name]) throw new Error(`unknown test action ${name}`);
      return actions[name](args);
    },
    state: () => ({
      engine: "voxel",
      player: { x: player.x, y: player.y, z: player.z, onGround: player.onGround, fly: player.fly, yaw: player.yaw, pitch: player.pitch },
      inventory: { ...inventory },
      collected: { ...collected },
      placed: { ...placed },
      selected: placeable.length ? info[placeable[selected]].name : null,
      tower,
      walked: Math.round(walked * 10) / 10,
      changed: diff.size,
    }),
    hudText: () => (player.fly ? "flying" : ""),
    touch: [
      { label: "▲", code: "KeyW" }, { label: "◀", code: "KeyQ" }, { label: "▼", code: "KeyS" }, { label: "▶", code: "KeyE" },
      { label: "⤒", code: "Space" }, { label: "⛏", code: "KeyJ" }, { label: "▣", code: "KeyK" },
    ],
  };
}
