"""Model-agnostic LLM client on top of OpenRouter.

Responsibilities:
- tiered routing: callers ask for a *role* ("strong" or "cheap"), not a model
- fallback: if the routed model errors, retry once on the fallback model
- structured output: JSON extracted from the reply and validated by Pydantic,
  with one repair round-trip that feeds the validation error back to the model
- usage accounting: tokens + cost (OpenRouter-reported when available)
"""

from __future__ import annotations

import contextlib
import contextvars
import inspect
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from .config import settings

log = logging.getLogger(__name__)

Role = Literal["strong", "cheap"]
T = TypeVar("T", bound=BaseModel)

# Rough USD per 1M tokens (input, output), only used when OpenRouter does not report cost.
_PRICE_TABLE: dict[str, tuple[float, float]] = {
    "anthropic/claude-sonnet-4.6": (3.0, 15.0),
    "qwen/qwen3-coder": (0.22, 0.95),
    "deepseek/deepseek-chat-v3.1": (0.20, 0.80),
    "openai/gpt-4o-mini": (0.15, 0.60),
    # Estimates; free tiers cost nothing within their limits.
    "openai/gpt-oss-120b": (0.15, 0.60),
    "openai/gpt-oss-20b": (0.075, 0.30),
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-4-argon": (4.00, 20.00),  # shut down 15 Dec 2026: Google sends these calls to Carbon
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3-flash-preview": (0.50, 3.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


class LLMError(RuntimeError):
    pass


class RunStopped(BaseException):  # a BaseException, so `except Exception` fallbacks never swallow it
    """The run was stopped (the user pressed Stop, or it hit its deadline): abandon the work in progress."""


# Set by the run manager for the duration of a run: returns why the run must stop, or None. Worker threads
# get it through their copied context, so a model call can notice Stop within a second.
stop_check: contextvars.ContextVar[Callable[[], str | None] | None] = contextvars.ContextVar("stop_check", default=None)


def raise_if_stopped() -> None:
    check = stop_check.get()
    reason = check() if check else None
    if reason:
        raise RunStopped(reason)


def wait_for(future: Any, seconds: float) -> Any:
    """future.result(timeout=seconds), but noticing Stop every second (TimeoutError when it is late)."""
    from concurrent.futures import TimeoutError as Late

    deadline = time.monotonic() + seconds
    while True:
        try:
            return future.result(timeout=max(0.0, min(1.0, deadline - time.monotonic())))
        except Late:
            raise_if_stopped()
            if time.monotonic() >= deadline:
                raise


class BudgetExceeded(LLMError):
    pass


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0
    models: dict[str, int] = field(default_factory=dict)
    seconds: float = 0.0  # wall-clock time spent waiting for the model (fallbacks and tool rounds included)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def as_state(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost_usd, 6),
            "llm_calls": self.calls,
            "llm_seconds": round(self.seconds, 2),
        }

    def add(self, other: Usage) -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls
        self.seconds += other.seconds
        for m, n in other.models.items():
            self.models[m] = self.models.get(m, 0) + n


class LLM(Protocol):
    def complete(self, role: Role, system: str, user: str) -> tuple[str, Usage]: ...


Stream = Callable[[str], None]  # receives the reply text piece by piece, as the model writes it


def ask(llm: LLM, role: Role, system: str, user: str, *, effort: str | None = None,
        stream: Stream | None = None) -> tuple[str, Usage]:
    """llm.complete with a thinking level for this job and live streaming, when the client supports them.

    effort: "low" | "medium" | "high" (how hard a thinking model reasons for this call).
    stream: called with each new piece of the reply, so the UI can show code as it is written.
    """
    if "effort" in inspect.signature(llm.complete).parameters:
        return llm.complete(role, system, user, effort=effort, stream=stream)
    return llm.complete(role, system, user)


def extract_json(text: str) -> Any:
    """Pull the first JSON object out of a model reply (tolerates ``` fences and chatter)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object found in model reply")
        candidate = text[start : end + 1]
    return json.loads(candidate)


def structured(llm: LLM, role: Role, system: str, user: str, model: type[T], *, effort: str | None = None,
               stream: Stream | None = None) -> tuple[T, Usage]:
    schema = json.dumps(model.model_json_schema(), indent=None)
    sys = f"{system}\n\nReply with ONLY a JSON object matching this JSON schema:\n{schema}"
    total = Usage()
    prompt = user
    last_err: Exception | None = None
    for _ in range(2):
        text, usage = ask(llm, role, sys, prompt, effort=effort, stream=stream)
        total.add(usage)
        try:
            return model.model_validate(extract_json(text)), total
        except (ValueError, ValidationError) as exc:
            last_err = exc
            prompt = (
                f"{user}\n\nYour previous reply was invalid:\n{text[:4000]}\n\n"
                f"Error: {exc}\nReturn corrected JSON only."
            )
    raise LLMError(f"model did not return valid {model.__name__}: {last_err}")


def parse_file_blocks(text: str) -> dict[str, str]:
    """Parse replies of the form '### FILE: path' followed by a fenced code block."""
    files: dict[str, str] = {}
    pattern = re.compile(r"###\s*FILE:\s*(\S+)\s*\n```[a-zA-Z]*\n(.*?)```", re.DOTALL)
    for path, body in pattern.findall(text):
        files[path.strip()] = body.rstrip() + "\n"
    return files


def model_options(model: str, reasoning: str) -> dict[str, Any]:
    """ChatOpenAI settings for one model.

    - Thinking models get a thinking level (`reasoning_effort`: low, medium or high), which Gemini's
      OpenAI-compatible API maps to its thinking level.
    - Gemini 4 ignores sampling settings such as temperature, so none is sent; older models get 0.1.
    - Thinking counts against the output limit, so no low max_tokens is set.
    """
    # The SDK's own Timeout, not httpx.Timeout: newer SDKs are built on httpx2 and refuse httpx's class.
    from openai import Timeout

    options: dict[str, Any] = {
        # Waiting for the next bytes may take a while (a thinking model says nothing until it has thought),
        # connecting may not. The whole call is also capped by LLM_CALL_DEADLINE_S (with_deadline).
        "timeout": Timeout(settings.llm_read_timeout_s, connect=15.0),
        # The OpenAI SDK retries rate limits (429) and server errors with exponential
        # backoff and honours the provider's retry-after header.
        "max_retries": settings.llm_max_retries,
    }
    thinking = settings.llm_provider in ("gemini", "openai_compatible") or model.startswith(("gemini", "openai/gpt-oss"))
    if reasoning and thinking:
        options["reasoning_effort"] = reasoning
    if not model.startswith("gemini-4"):
        options["temperature"] = 0.1
    return options


def with_deadline(fn: Callable[[], Any], seconds: float, what: str) -> Any:
    """Run fn, but give up after `seconds` (TimeoutError), saying every 30 s that we are still waiting.

    The call runs in its own thread (with this thread's context, so live streaming still works). A call
    that misses its deadline is abandoned, not killed: its read timeout ends it soon after.
    """
    from concurrent.futures import ThreadPoolExecutor
    from concurrent.futures import TimeoutError as Late

    from .ledger import progress

    raise_if_stopped()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm")
    future = pool.submit(contextvars.copy_context().run, fn)
    pool.shutdown(wait=False)
    started = time.monotonic()
    said = 0
    while True:
        waited = time.monotonic() - started
        if waited >= seconds:
            raise TimeoutError(f"{what} took longer than {seconds:.0f}s")
        try:
            return future.result(timeout=min(1.0, seconds - waited))  # wake every second to notice Stop
        except Late:
            raise_if_stopped()
            if int(time.monotonic() - started) // 30 > said:
                said = int(time.monotonic() - started) // 30
                progress("llm", f"Still waiting for {what} ({said * 30}s of {seconds:.0f}s)…")


class ProviderLLM:
    """Chat models of the configured provider (OpenRouter, Groq, Gemini or any OpenAI-compatible API)."""

    def __init__(self) -> None:
        from langchain_openai import ChatOpenAI

        extra = {}
        if settings.llm_provider == "openrouter":
            extra = {"extra_body": {"usage": {"include": True}}, "default_headers": {"X-Title": "VibeStack"}}

        def make(model: str, reasoning: str) -> Any:
            return ChatOpenAI(model=model, api_key=settings.llm_api_key, base_url=settings.llm_base_url,
                              stream_usage=True, **model_options(model, reasoning), **extra)

        self._models = {
            "strong": (settings.strong_model, make(settings.strong_model, settings.strong_reasoning)),
            "cheap": (settings.cheap_model, make(settings.cheap_model, settings.cheap_reasoning)),
        }
        self._fallback = (settings.fallback_model, make(settings.fallback_model, "medium"))
        self._slots = threading.BoundedSemaphore(max(1, settings.llm_max_parallel))

    @contextlib.contextmanager
    def _slot(self) -> Any:
        """One of the LLM_MAX_PARALLEL call slots; waiting for it still notices Stop."""
        while not self._slots.acquire(timeout=1.0):
            raise_if_stopped()
        try:
            yield
        finally:
            self._slots.release()

    def chat(self, role: Role) -> Any:
        """The LangChain chat model for a role (used by the tool-using Reflector)."""
        return self._models[role][1]

    def complete(self, role: Role, system: str, user: str, effort: str | None = None,
                 stream: Stream | None = None) -> tuple[str, Usage]:
        attempts = [self._models[role]]
        if self._fallback[0] != self._models[role][0]:  # retrying the model that just failed only wastes time
            attempts.append(self._fallback)
        elif role == "cheap":
            attempts.append(self._models["strong"])  # the cheap model failed: let the strong one try once
        last: Exception | None = None
        started = time.monotonic()
        for name, chat in attempts:
            if effort and "reasoning_effort" in model_options(name, effort):
                chat = chat.bind(reasoning_effort=effort)  # this job's thinking level
            t0 = time.monotonic()

            def call(chat: Any = chat) -> Any:
                return self._stream(chat, system, user, stream) if stream else chat.invoke(
                    [("system", system), ("user", user)])

            try:
                with self._slot():  # waiting for a free slot does not count against the call's deadline
                    msg = with_deadline(call, settings.call_deadline(name), f"the {role} model ({name})")
            except Exception as exc:  # noqa: BLE001 - any provider failure triggers fallback (RunStopped is not one)
                log.warning("model %s failed after %.1fs: %s", name, time.monotonic() - t0, exc)
                last = exc
                continue
            used = _usage(name, msg)
            used.seconds = time.monotonic() - started
            return _content(msg), used
        raise LLMError(f"all models failed: {last}")

    @staticmethod
    def _stream(chat: Any, system: str, user: str, stream: Stream) -> Any:
        """Ask for the reply in pieces, hand each new piece of text to `stream`, return the whole message."""
        whole = None
        usage: dict[str, int] = {}
        for chunk in chat.stream([("system", system), ("user", user)]):
            # Some providers (Gemini) send the running total in every chunk, others only once at the end:
            # the largest value of each counter is right for both. Adding chunks up would count it many times.
            for key, value in (getattr(chunk, "usage_metadata", None) or {}).items():
                if isinstance(value, int):
                    usage[key] = max(usage.get(key, 0), value)
            whole = chunk if whole is None else whole + chunk
            piece = _content(chunk)
            if piece:
                stream(piece)
        if whole is None:
            raise LLMError("the model returned nothing")
        if usage:
            whole.usage_metadata = {**(whole.usage_metadata or {}), **usage}
        return whole

    def complete_with_tools(self, role: Role, system: str, user: str, toolbox: Any) -> tuple[str, Usage]:
        """Let the model call tools (function calling) until it answers, at most toolbox.max_calls calls.

        Each round: the model either asks for tools, we run them and send back the results, or it
        gives its final answer. When the budget is used up, the last round forbids tools.
        """
        from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

        name, chat = self._models[role]
        schemas = [t.schema() for t in toolbox.tools]
        with_tools = chat.bind_tools(schemas)
        answer_now = chat.bind_tools(schemas, tool_choice="none")
        messages: list[Any] = [SystemMessage(system), HumanMessage(user)]
        usage = Usage()
        started = time.monotonic()
        deadline = started + settings.call_deadline(name) + 60  # the whole repair, tools included
        for _ in range(toolbox.max_calls + 2):  # a safety net in case a provider ignores tool_choice
            model = answer_now if len(toolbox.calls) >= toolbox.max_calls else with_tools
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("the tool-using repair took too long")

            def call(model: Any = model) -> Any:
                return model.invoke(messages)

            with self._slot():
                msg = with_deadline(call, min(left, settings.call_deadline(name)), f"the {role} model ({name})")
            usage.add(_usage(name, msg))
            messages.append(msg)
            if not msg.tool_calls:
                usage.seconds = time.monotonic() - started
                return _content(msg), usage
            for call in msg.tool_calls:
                messages.append(ToolMessage(toolbox.call(call["name"], call["args"]), tool_call_id=call["id"]))
        usage.seconds = time.monotonic() - started
        return _content(msg), usage  # the last reply; the caller also keeps the staged write_file changes


OpenRouterLLM = ProviderLLM  # old name, kept for scripts


class FastLLM:
    """Fast mode (guest builds): every job the strong model would do goes to the quick model instead.

    Wraps any client, so the agents' code does not change: they still ask for "strong" where a design or a
    hard repair needs it, and get the quick model, which answers in seconds instead of minutes.
    """

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    @staticmethod
    def _role(role: Role) -> Role:
        return "cheap" if role == "strong" else role

    def complete(self, role: Role, system: str, user: str, effort: str | None = None,
                 stream: Stream | None = None) -> tuple[str, Usage]:
        if "effort" in inspect.signature(self.inner.complete).parameters:
            return self.inner.complete(self._role(role), system, user, effort=effort, stream=stream)
        return self.inner.complete(self._role(role), system, user)

    def __getattr__(self, name: str) -> Any:  # chat(), call logs of test doubles, ...
        value = getattr(self.inner, name)  # AttributeError when the client has no such method: hasattr stays honest
        if name == "complete_with_tools":
            return lambda role, system, user, toolbox: value(self._role(role), system, user, toolbox)
        return value


def _content(msg: Any) -> str:
    content = msg.content
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)


def _usage(model: str, msg: Any) -> Usage:
    meta = getattr(msg, "usage_metadata", None) or {}
    pt = int(meta.get("input_tokens", 0))
    ct = int(meta.get("output_tokens", 0))
    reported = (getattr(msg, "response_metadata", {}) or {}).get("token_usage", {}) or {}
    cost = reported.get("cost")
    if cost is None:
        pin, pout = _PRICE_TABLE.get(model, (1.0, 3.0))
        cost = (pt * pin + ct * pout) / 1_000_000
    return Usage(prompt_tokens=pt, completion_tokens=ct, cost_usd=float(cost), calls=1, models={model: 1})


_llm: LLM | None = None
_overridden = False


def get_llm() -> LLM | None:
    """The process-wide client, or None when no API key is configured (offline mode)."""
    global _llm
    if _llm is None and not _overridden and settings.llm_enabled:
        if settings.fake_llm:
            from .fake_llm import FakeLLM

            _llm = FakeLLM()
        else:
            _llm = ProviderLLM()
    return _llm


def set_llm(llm: LLM | None) -> None:
    """Swap the client; None forces offline mode (used by tests and the offline eval runner)."""
    global _llm, _overridden
    _llm = llm
    _overridden = True


def budget_left(state_usage: dict[str, Any] | None, budget_usd: float | None = None) -> str | None:
    """Why the run's budget is used up (money first, then tokens), or None while there is budget left.

    budget_usd: this run's money budget (healing.scaled_limits gives bigger apps more); tokens scale with it.
    """
    usage = state_usage or {}
    budget = budget_usd or settings.max_cost_per_run_usd
    max_tokens = int(settings.max_tokens_per_run * budget / settings.max_cost_per_run_usd)
    cost, tokens = float(usage.get("cost_usd", 0.0)), int(usage.get("total_tokens", 0))
    if cost >= budget:
        return f"cost budget used up (${cost:.2f} of ${budget:.2f})"
    if tokens >= max_tokens:
        return f"token budget used up ({tokens} of {max_tokens})"
    return None


def check_budget(state_usage: dict[str, Any] | None, budget_usd: float | None = None) -> None:
    reason = budget_left(state_usage, budget_usd)
    if reason:
        raise BudgetExceeded(reason)
