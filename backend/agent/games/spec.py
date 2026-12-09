"""The design of a browser game: what the Architect writes for a game, like ProjectSpec for a web app.

A game runs on one of two verified engines (templates/games): a 3D block-building world ("voxel") or a 2D
arcade engine ("arcade": platformer, top-down shooter, collector, breakout). The design is data the engine
reads (game.json); the only code the AI writes is rules.js, a few hooks for the game's own twists.

Designs are always original: a game "like X" gets its own title, look and names, never another game's.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Engine = Literal["voxel", "arcade"]
Preset = Literal["platformer", "top_down_shooter", "collector", "breakout"]
Behaviour = Literal["patrol", "chase", "fall", "bounce", "static", "wander"]
BlockRole = Literal["surface", "soil", "stone", "sand", "water", "wood", "leaves", "ore", "build", "snow"]
Terrain = Literal["plains", "hills", "islands", "desert", "snow"]

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "game"


class Requirement(BaseModel):
    id: str
    text: str


class Control(BaseModel):
    keys: str = Field(description='What to press, e.g. "W A S D" or "Space" or "Mouse"')
    action: str = Field(description='What it does, e.g. "move" or "jump"')


# --------------------------------------------------------------------------- voxel


class Block(BaseModel):
    name: str = Field(description="snake_case, e.g. moss, granite, sunstone")
    color: str = Field(description="#rrggbb")
    role: BlockRole = Field(default="build", description="Where the world generator puts it")
    solid: bool = True
    breakable: bool = True
    glow: bool = Field(default=False, description="Shines a little (crystals, lamps)")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _slug(v)

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        if not HEX.match(v):
            raise ValueError(f"colour {v!r} must be #rrggbb")
        return v.lower()


class VoxelGoal(BaseModel):
    type: Literal["collect", "build_height", "place", "explore"]
    block: str | None = Field(default=None, description="collect / place: which block")
    count: int = Field(default=10, ge=1, le=500, description="collect / place: how many; explore: metres to walk")
    height: int = Field(default=10, ge=2, le=40, description="build_height: how tall a tower of placed blocks")
    text: str = Field(default="", description="Shown in the HUD; written for you when empty")


class Creature(BaseModel):
    name: str
    color: str = "#f4f1de"
    count: int = Field(default=4, ge=0, le=20)
    size: float = Field(default=0.8, ge=0.3, le=2.0)

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return v.lower() if HEX.match(v) else "#f4f1de"


class VoxelConfig(BaseModel):
    size_x: int = Field(default=96, ge=32, le=128)
    size_y: int = Field(default=48, ge=24, le=64)
    size_z: int = Field(default=96, ge=32, le=128)
    seed: int = Field(default=7, ge=0, le=2**31 - 1)
    terrain: Terrain = "hills"
    water_level: int = Field(default=12, ge=0, le=40)
    trees: bool = True
    palette: list[Block] = Field(min_length=4, max_length=16)
    jump: float = Field(default=1.2, ge=0.5, le=3.0, description="Jump height in blocks")
    speed: float = Field(default=4.5, ge=2.0, le=10.0, description="Walking speed, blocks per second")
    reach: float = Field(default=5.0, ge=2.0, le=8.0)
    fly: bool = Field(default=False, description="F toggles flying")
    creative: bool = Field(default=False, description="Placing never uses up blocks")
    day_night: bool = True
    sky: str = "#8ecae6"
    creatures: list[Creature] = Field(default_factory=list, max_length=4)
    goals: list[VoxelGoal] = Field(default_factory=list, max_length=4)

    @field_validator("sky")
    @classmethod
    def _sky(cls, v: str) -> str:
        return v.lower() if HEX.match(v) else "#8ecae6"

    @model_validator(mode="after")
    def _consistent(self) -> VoxelConfig:
        names: set[str] = set()
        kept: list[Block] = []
        for b in self.palette:
            if b.name not in names:
                names.add(b.name)
                kept.append(b)
        self.palette = kept
        roles = {b.role for b in self.palette}
        if not roles & {"surface", "sand", "snow"}:
            self.palette[0].role = "surface"  # the ground needs a top layer
        if "stone" not in roles:
            fallback = next((b for b in self.palette if b.role == "build" and b.solid), None)
            if fallback:
                fallback.role = "stone"
        for b in self.palette:
            if b.role == "water":
                b.solid, b.breakable = False, False
        self.water_level = min(self.water_level, self.size_y - 12)
        for g in self.goals:
            if g.type in ("collect", "place"):
                if g.block not in names:
                    raise ValueError(f"goal {g.type} uses unknown block {g.block!r}; blocks: {sorted(names)}")
                if g.type == "collect" and not next(b for b in self.palette if b.name == g.block).breakable:
                    raise ValueError(f"goal collect {g.block}: that block cannot be broken")
        return self


# --------------------------------------------------------------------------- arcade


class Thing(BaseModel):
    """Anything in an arcade game besides the player: enemies, pickups, hazards, bricks' power-ups."""

    name: str
    role: Literal["enemy", "pickup", "hazard"]
    look: str = Field(default="", description="One emoji, or empty for a coloured shape")
    shape: Literal["rect", "circle"] = "rect"
    color: str = "#f94144"
    size: int = Field(default=24, ge=8, le=80, description="Pixels")
    behaviour: Behaviour = "static"
    speed: float = Field(default=80, ge=0, le=600, description="Pixels per second")
    points: int = Field(default=10, ge=0, le=1000, description="Score for collecting or destroying it")
    hp: int = Field(default=1, ge=1, le=20, description="Hits to destroy (enemies)")
    spawn_every: float = Field(default=0, ge=0, le=60, description="Seconds between spawns (0 = only from the level)")
    max_alive: int = Field(default=8, ge=0, le=60)
    spawn_at: Literal["edges", "top", "random"] = "random"

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _slug(v)

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return v.lower() if HEX.match(v) else "#f94144"


class ArcadeGoal(BaseModel):
    type: Literal["score", "survive", "clear"]
    target: int = Field(default=200, ge=1, le=100000, description="score: points; survive: seconds")
    text: str = ""


class ArcadeConfig(BaseModel):
    preset: Preset
    width: int = Field(default=800, ge=320, le=1280)
    height: int = Field(default=480, ge=240, le=800)
    background: str = "#14213d"
    player_look: str = Field(default="", description="One emoji, or empty for a coloured shape")
    player_color: str = "#ffd166"
    player_size: int = Field(default=28, ge=12, le=64)
    speed: float = Field(default=220, ge=60, le=600, description="Player speed, pixels per second")
    jump: float = Field(default=3.5, ge=1.5, le=6.0, description="platformer: jump height in tiles")
    lives: int = Field(default=3, ge=1, le=9)
    trail: bool = Field(default=False, description="collector: the player grows a tail (snake-like)")
    things: list[Thing] = Field(default_factory=list, max_length=8)
    levels: list[list[str]] = Field(
        default_factory=list, max_length=5,
        description="platformer: tile rows per level: # wall, . empty, P start, X exit, C coin (first pickup), "
        "E enemy (first enemy), ^ spikes; breakout: brick rows where a digit is the bricks' hits (1-3), . empty",
    )
    goals: list[ArcadeGoal] = Field(default_factory=list, max_length=3)

    @field_validator("background", "player_color")
    @classmethod
    def _colors(cls, v: str) -> str:
        return v.lower() if HEX.match(v) else "#14213d"

    @model_validator(mode="after")
    def _consistent(self) -> ArcadeConfig:
        names = [t.name for t in self.things]
        if len(set(names)) != len(names):
            raise ValueError("arcade things need unique names")
        if self.preset == "platformer":
            if not self.levels:
                raise ValueError("a platformer needs at least one level")
            for i, rows in enumerate(self.levels):
                _check_platform_level(rows, i + 1, self.jump)
        if self.preset == "breakout":
            if not self.levels:
                self.levels = [["1111111111", "2222222222", "1111111111"]]
            for rows in self.levels:
                if not rows or any(set(r) - set(".123") for r in rows) or len(rows) > 10:
                    raise ValueError("breakout levels are up to 10 rows of '.', '1', '2' or '3'")
        if self.trail and self.preset != "collector":
            self.trail = False
        return self


def _check_platform_level(rows: list[str], number: int, jump: float) -> None:
    """A level must be a rectangle with one start and an exit the player can reach (jumps included)."""
    if not 4 <= len(rows) <= 20:
        raise ValueError(f"level {number}: 4-20 rows")
    width = len(rows[0])
    if not 10 <= width <= 240 or any(len(r) != width for r in rows):
        raise ValueError(f"level {number}: every row must have the same length (10-240 tiles)")
    allowed = set("#.PXCE^")
    if any(set(r) - allowed for r in rows):
        raise ValueError(f"level {number}: only the characters {''.join(sorted(allowed))} may be used")
    text = "".join(rows)
    if text.count("P") != 1 or "X" not in text:
        raise ValueError(f"level {number}: exactly one P (start) and at least one X (exit)")
    if not reachable(rows, jump):
        raise ValueError(f"level {number}: the exit X cannot be reached from P with a {jump}-tile jump")


def reachable(rows: list[str], jump: float) -> bool:
    """Can a player get from P to an X? A tile-level search: walk, fall, and jump up to `jump` tiles high
    and about twice that far. Generous on purpose: it catches impossible levels, not hard ones."""
    h, w = len(rows), len(rows[0])
    free = lambda x, y: 0 <= x < w and 0 <= y < h and rows[y][x] not in "#^"  # noqa: E731
    start = next((x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "P")

    def land(x: int, y: int) -> tuple[int, int] | None:
        """Where a player let go at (x, y) comes to rest: None for a pit or spikes."""
        while y + 1 < h and free(x, y + 1):
            y += 1
        return (x, y) if y + 1 < h and rows[y + 1][x] == "#" else None

    first = land(*start)
    if first is None:
        return False
    up, across = max(1, int(jump)), max(2, int(jump * 2) + 1)
    seen, todo = {first}, [first]
    while todo:
        x, y = todo.pop()
        if rows[y][x] == "X" or any(rows[yy][x] == "X" for yy in range(max(0, y - up), y + 1)):
            return True
        for dx in range(-across, across + 1):
            for dy in range(-up, 1):
                tx, ty = x + dx, y + dy
                if not free(tx, ty):
                    continue
                spot = land(tx, ty)
                if spot and spot not in seen:
                    # the arc must clear: the column above the start and the target may not be walls
                    lo, hi = min(x, tx), max(x, tx)
                    if (all(free(x, yy) for yy in range(ty, y + 1)) and all(free(tx, yy) for yy in range(ty, y + 1))
                            and all(free(cx, ty) for cx in range(lo, hi + 1))):
                        seen.add(spot)
                        todo.append(spot)
    return False


# --------------------------------------------------------------------------- the game


class GameSpec(BaseModel):
    """A whole game. Stored in the run state as `spec`, with kind "game"."""

    kind: Literal["game"] = "game"
    title: str = Field(description="An original name, never an existing game's")
    tagline: str = ""
    description: str = ""
    engine: Engine
    controls: list[Control] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    rules: list[str] = Field(default_factory=list, description="Twists rules.js implements, in plain English")
    voxel: VoxelConfig | None = None
    arcade: ArcadeConfig | None = None

    @property
    def project_name(self) -> str:
        return _slug(self.title)

    @property
    def stack(self) -> str:
        return "game"

    @model_validator(mode="after")
    def _engine_config(self) -> GameSpec:
        if self.engine == "voxel" and self.voxel is None:
            raise ValueError("a voxel game needs a voxel config")
        if self.engine == "arcade" and self.arcade is None:
            raise ValueError("an arcade game needs an arcade config")
        if self.engine == "voxel":
            self.arcade = None
        else:
            self.voxel = None
        if not self.controls:
            self.controls = default_controls(self)
        for g in self.goals:
            if not g.text:
                g.text = goal_text(g, self)
        return self

    @property
    def goals(self) -> list[Any]:
        return (self.voxel.goals if self.voxel else self.arcade.goals) if (self.voxel or self.arcade) else []


def default_controls(spec: GameSpec) -> list[Control]:
    if spec.engine == "voxel":
        out = [Control(keys="W A S D", action="walk"), Control(keys="Mouse", action="look around (click the game first)"),
               Control(keys="Space", action="jump"), Control(keys="Left click", action="break a block"),
               Control(keys="Right click", action="place the selected block"), Control(keys="1-9 / wheel", action="choose a block")]
        if spec.voxel and spec.voxel.fly:
            out.append(Control(keys="F", action="fly on or off"))
        return out
    preset = spec.arcade.preset if spec.arcade else "collector"
    return {
        "platformer": [Control(keys="← →", action="run"), Control(keys="Space / ↑", action="jump")],
        "top_down_shooter": [Control(keys="W A S D / arrows", action="move"), Control(keys="Space", action="shoot")],
        "collector": [Control(keys="W A S D / arrows", action="move")],
        "breakout": [Control(keys="← → / mouse", action="move the paddle"), Control(keys="Space", action="launch the ball")],
    }[preset] + [Control(keys="P", action="pause")]


def goal_text(goal: Any, spec: GameSpec) -> str:
    pretty = lambda s: (s or "").replace("_", " ")  # noqa: E731
    match goal.type:
        case "collect":
            return f"Collect {goal.count} {pretty(goal.block)}"
        case "place":
            return f"Place {goal.count} {pretty(goal.block)}"
        case "build_height":
            return f"Build a tower {goal.height} blocks high"
        case "explore":
            return f"Walk {goal.count} metres"
        case "score":
            return f"Score {goal.target} points"
        case "survive":
            return f"Survive {goal.target} seconds"
        case "clear":
            return {"platformer": "Reach the exit of every level", "breakout": "Break every brick"}.get(
                spec.arcade.preset if spec.arcade else "", "Clear the arena")
    return goal.type


GAME_WORDS = re.compile(
    r"\b(game|games|play|player|players|level|levels|score|scores|highscore|arcade|platformer|shooter|voxel|"
    r"blocks? (world|game|sandbox|builder)|sandbox|minecraft|snake|breakout|brick breaker|asteroids?|tetris|pong|"
    r"mario|jump(ing)? game|enemies|lives|boss)\b", re.IGNORECASE)
APP_WORDS = re.compile(r"\b(app|admin|crud|dashboard|api|backend|database|users? can|booking|invoice|orders?|crm|"
                       r"inventory|tickets?|appointments?|track|tracks|tracking|manage|manages|system|team)\b", re.IGNORECASE)


def detect(prompt: str) -> bool:
    """True when a prompt asks for a game rather than a web app (used when the user did not choose)."""
    game = len(GAME_WORDS.findall(prompt))
    app = len(APP_WORDS.findall(prompt))
    return (game >= 2 and game > app) or (game >= 1 and app == 0 and len(prompt.split()) < 40)
