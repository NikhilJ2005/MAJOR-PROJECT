// The game's own rules (the only code the AI writes). The engine calls these hooks; each is optional.
// `world` has: state (your own data), score, addScore(n), message(text), random(), tick, time, win(text),
// lose(text), player, and the engine's extras (voxel: getBlock, setBlock, give, take, inventory, heightAt;
// arcade: spawn, remove, objects, lives, loseLife, level, width, height).
// The goals in game.json already work without any rules: add twists here.

export function onStart(world) {}

export function onTick(world, dt) {}
