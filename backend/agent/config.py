"""Runtime configuration, read once from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# Every provider speaks the OpenAI chat API, so switching is just a different URL, key and models.
# name: (base URL, API-key variable, strong model, cheap model, fallback model)
PROVIDERS: dict[str, tuple[str, str, str, str, str]] = {
    # Default. Gemini 4 Carbon (paid tier only) designs the app and writes the business logic; Gemini 3.8
    # Flash does the quick jobs. FREE_TIER=1 uses 3.8 Flash for everything. `python scripts/check_llm.py
    # --list` shows the model ids your key can use.
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               "gemini-4-carbon", "gemini-3.8-flash", "gemini-3.8-flash"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY",
             "openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                   "anthropic/claude-sonnet-4.6", "qwen/qwen3-coder", "deepseek/deepseek-chat-v3.1"),
    "openai_compatible": ("", "LLM_API_KEY", "", "", ""),
}


def _provider() -> str:
    """LLM_PROVIDER, or else the first provider whose API key is set (Gemini first)."""
    chosen = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if chosen in PROVIDERS:
        return chosen
    for name, (_, key_var, *_) in PROVIDERS.items():
        if os.environ.get(key_var):
            return name
    return "gemini"


def _from_provider(index: int, override: str) -> str:
    """A provider default (URL/model) that an environment variable may override."""
    if index == 2 and _provider() == "gemini" and os.environ.get("FREE_TIER") == "1":
        index = 3  # Gemini 4 Carbon has no free tier: build with Flash instead
    return os.environ.get(override) or PROVIDERS[_provider()][index]


@dataclass(frozen=True)
class Settings:
    llm_provider: str = field(default_factory=_provider)
    llm_base_url: str = field(default_factory=lambda: _from_provider(0, "LLM_BASE_URL"))
    llm_api_key: str = field(
        default_factory=lambda: os.environ.get(PROVIDERS[_provider()][1]) or os.environ.get("LLM_API_KEY", "")
    )
    # Tiered routing: strong model for design + code, cheap model for the first repairs.
    strong_model: str = field(default_factory=lambda: _from_provider(2, "STRONG_MODEL"))
    cheap_model: str = field(default_factory=lambda: _from_provider(3, "CHEAP_MODEL"))
    fallback_model: str = field(default_factory=lambda: _from_provider(4, "FALLBACK_MODEL"))
    # Free tiers allow few tokens per minute: call the model fewer times at once, and retry 429s.
    llm_max_parallel: int = field(
        default_factory=lambda: _env_int("LLM_MAX_PARALLEL", {"openrouter": 4, "gemini": 4}.get(_provider(), 1))
    )
    # Who writes the code. "cheap" (default): the fast model (Gemini 3.8 Flash) writes the business logic
    # and rule tests, while the strong model (Gemini 4 Carbon) designs the app and takes over hard repairs.
    # "strong" puts the strong model back on code generation (slower).
    build_role: str = field(default_factory=lambda: os.environ.get("BUILD_ROLE", "cheap")
                            if os.environ.get("BUILD_ROLE", "cheap") in ("cheap", "strong") else "cheap")
    # The Architect's thinking level: medium designs well and is much faster than high.
    architect_effort: str = field(default_factory=lambda: os.environ.get("ARCHITECT_EFFORT", "medium"))
    # How hard each tier thinks (Gemini thinking level / OpenAI reasoning effort): low, medium or high.
    # Empty sends nothing (the model's default).
    strong_reasoning: str = field(default_factory=lambda: os.environ.get("STRONG_REASONING", "high"))
    cheap_reasoning: str = field(default_factory=lambda: os.environ.get("CHEAP_REASONING", "low"))
    # Retries inside one call (429s, server errors). Kept low: the fallback model is the next try, and a
    # call that waits on retries holds one of the LLM_MAX_PARALLEL slots.
    llm_max_retries: int = field(default_factory=lambda: _env_int("LLM_MAX_RETRIES", 2))
    # A whole model call (all its retries and every streamed piece) may take this long, then the fallback
    # model is tried. Stops one slow or stuck call from freezing a build.
    llm_call_deadline_s: int = field(default_factory=lambda: _env_int("LLM_CALL_DEADLINE_S", 300))
    # The fast model answers quickly or not at all: give up on it sooner, then the strong model tries.
    cheap_call_deadline_s: int = field(default_factory=lambda: _env_int("CHEAP_CALL_DEADLINE_S", 150))
    max_active_runs_per_user: int = field(default_factory=lambda: _env_int("MAX_ACTIVE_RUNS_PER_USER", 2))
    queue_max: int = field(default_factory=lambda: _env_int("QUEUE_MAX", 100))  # waiting builds before 503
    retention_days: int = field(default_factory=lambda: _env_int("RETENTION_DAYS", 0))  # 0 = keep everything
    run_deadline_s: int = field(default_factory=lambda: _env_int("RUN_DEADLINE_S", 3600))  # a whole build
    llm_read_timeout_s: int = field(default_factory=lambda: _env_int("LLM_READ_TIMEOUT_S", 240))

    # "llm" lets the model write entity files; "template" is fully deterministic.
    codegen_mode: str = field(default_factory=lambda: os.environ.get("CODEGEN_MODE", "llm"))
    sandbox: str = field(default_factory=lambda: os.environ.get("SANDBOX", "local"))
    # Unprivileged OS user that runs generated code (used when the server runs as root).
    sandbox_user: str = field(default_factory=lambda: os.environ.get("SANDBOX_USER", "sandbox"))

    # Healing stops when it stops making progress (see healing.should_continue);
    # this is only a seatbelt against a pathological run.
    # MAX_HEAL_ITERATIONS is accepted as another name for it (older deployment settings use it).
    max_heal_safety: int = field(
        default_factory=lambda: _env_int("MAX_HEAL_SAFETY", _env_int("MAX_HEAL_ITERATIONS", 12)))
    # The budget per build is money: thinking models make token counts unpredictable.
    max_cost_per_run_usd: float = field(default_factory=lambda: float(os.environ.get("MAX_COST_PER_RUN_USD", "3.0")))
    max_tokens_per_run: int = field(default_factory=lambda: _env_int("MAX_TOKENS_PER_RUN", 2_000_000))
    max_concurrent_runs: int = field(default_factory=lambda: _env_int("MAX_CONCURRENT_RUNS", 2))
    # Generated apps running at the same time as live previews; the others sleep until somebody clicks in them.
    max_previews: int = field(default_factory=lambda: _env_int("MAX_PREVIEWS", 6))
    # RUN_QUEUE=redis: web servers queue builds in Redis and worker processes (python -m app.worker)
    # build them, WORKER_CONCURRENCY at a time each. Default "local": the web server builds them itself.
    run_queue: str = field(default_factory=lambda: os.environ.get("RUN_QUEUE", "local").lower())
    redis_url: str = field(default_factory=lambda: os.environ.get("REDIS_URL", ""))
    # One-click deploy of generated apps to a Kubernetes cluster (app/deploy.py, docs/DEPLOY.md).
    deploy_kubeconfig_b64: str = field(default_factory=lambda: os.environ.get("DEPLOY_KUBECONFIG_B64", ""))
    deploy_domain: str = field(default_factory=lambda: os.environ.get("DEPLOY_DOMAIN", ""))  # apps get <name>.<domain>
    deploy_runtime_image: str = field(default_factory=lambda: os.environ.get("DEPLOY_RUNTIME_IMAGE", ""))
    deploy_ingress_class: str = field(default_factory=lambda: os.environ.get("DEPLOY_INGRESS_CLASS", "nginx"))
    deploy_tls_issuer: str = field(default_factory=lambda: os.environ.get("DEPLOY_TLS_ISSUER", ""))  # cert-manager
    deploy_storage_class: str = field(default_factory=lambda: os.environ.get("DEPLOY_STORAGE_CLASS", ""))
    deploy_max_per_user: int = field(default_factory=lambda: _env_int("DEPLOY_MAX_PER_USER", 3))
    deploy_ttl_hours: int = field(default_factory=lambda: _env_int("DEPLOY_TTL_HOURS", 0))  # 0 = keep
    public_url: str = field(default_factory=lambda: os.environ.get("PUBLIC_URL", "").rstrip("/"))
    worker_concurrency: int = field(default_factory=lambda: _env_int("WORKER_CONCURRENCY", 2))
    gate_timeout_s: int = field(default_factory=lambda: _env_int("GATE_TIMEOUT_S", 60))

    # FAKE_LLM=1: deterministic stand-in model, for UI development and offline demos.
    fake_llm: bool = field(default_factory=lambda: os.environ.get("FAKE_LLM", "") == "1")

    # Public deployments: ACCESS_CODE is an invite code needed to create an account.
    access_code: str = field(default_factory=lambda: os.environ.get("ACCESS_CODE", ""))
    max_runs_per_day: int = field(default_factory=lambda: _env_int("MAX_RUNS_PER_DAY", 25))
    # One-click guest accounts for visitors (recruiters, demos): no email, no password, no invite code.
    # Each guest gets a private account, a finished showcase app to look at, and fast builds.
    guest_enabled: bool = field(default_factory=lambda: os.environ.get("GUEST_ENABLED", "1") != "0")
    guest_runs_per_day: int = field(default_factory=lambda: _env_int("GUEST_RUNS_PER_DAY", 5))
    # The blueprint a new guest's showcase project is built from ("" = no showcase).
    guest_showcase_blueprint: str = field(default_factory=lambda: os.environ.get("GUEST_SHOWCASE_BLUEPRINT", "clinic"))
    admin_emails: frozenset[str] = field(
        default_factory=lambda: frozenset(
            e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()
        )
    )
    # Resource limits for generated code (see sandbox.LocalSandbox.spawn).
    sandbox_memory_mb: int = field(default_factory=lambda: _env_int("SANDBOX_MEMORY_MB", 2048))
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
    )

    def call_deadline(self, model: str) -> int:
        """How long one call to `model` may take (all its retries included) before it is abandoned."""
        strong = self.llm_call_deadline_s
        return strong if model == self.strong_model else min(self.cheap_call_deadline_s, strong)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key) or self.fake_llm

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def checkpoint_db(self) -> Path:
        return self.data_dir / "checkpoints.sqlite"

    @property
    def platform_db(self) -> Path:
        return self.data_dir / "platform.sqlite"

    @property
    def platform_database_url(self) -> str:
        """Accounts, projects and run state: SQLite in DATA_DIR, or Postgres (PLATFORM_DATABASE_URL)."""
        url = os.environ.get("PLATFORM_DATABASE_URL", "")
        fallback = os.environ.get("DATABASE_URL", "")
        if not url and fallback.startswith(("postgres://", "postgresql://")):
            url = fallback  # Railway's Postgres plugin sets DATABASE_URL
        if not url:
            return f"sqlite:///{self.platform_db}"
        # Railway gives postgres:// or postgresql://; SQLAlchemy needs the psycopg (v3) driver named.
        return url.replace("postgres://", "postgresql://", 1).replace("postgresql://", "postgresql+psycopg://", 1)

    @property
    def uses_postgres(self) -> bool:
        return self.platform_database_url.startswith("postgresql")


settings = Settings()
