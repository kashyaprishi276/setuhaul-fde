"""The real LLM: Claude via the Anthropic Messages API (D1, D2). It only extracts facts, picks one
tool from the allowed set, and words replies. Refusals, timeouts and invalid output get one retry,
then `LLMFailure` (the loop escalates). Credentials come from the environment (ANTHROPIC_API_KEY or
an `ant auth login` profile); never from code. With `llm_provider="openrouter"` (D13) the same SDK
talks to OpenRouter's Anthropic-compatible endpoint (ANTHROPIC_BASE_URL) without the
Anthropic-only server-side fallback, which OpenRouter rejects; our own retry covers refusals."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

import anthropic
from pydantic import ValidationError

from setuhaul.agent import extraction, prompts
from setuhaul.agent.errors import LLMFailure
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ThreadState, ToolChoice
from setuhaul.log import get_logger

log = get_logger(__name__)

T = TypeVar("T")

MAX_TOKENS = 4096
TIMEOUT_SECONDS = 60.0
# Server-side refusal fallback (opt-in, recommended for claude-opus-5-5).
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class _Invalid(Exception):
    """Output that cannot be used: refusal, truncation, bad JSON or schema mismatch."""


class AnthropicLLM:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._client = client or anthropic.Anthropic(timeout=TIMEOUT_SECONDS, max_retries=2)

    # ------------------------------------------------------------------ plumbing

    def _create(self, *, effort: str, **kwargs: Any) -> Any:
        output_config = {"effort": effort, **kwargs.pop("output_config", {})}
        common = {
            "model": self._settings.llm_model,
            "max_tokens": MAX_TOKENS,
            "output_config": output_config,
            **kwargs,
        }
        if self._settings.llm_provider == "openrouter":
            response = self._client.messages.create(**common)
        else:
            response = self._client.beta.messages.create(
                **common, betas=[FALLBACK_BETA], fallbacks="default"
            )
        if response.stop_reason == "refusal":
            raise _Invalid("refusal")
        if response.stop_reason == "max_tokens":
            raise _Invalid("truncated")
        return response

    def _with_retry(self, what: str, call: Callable[[], T]) -> T:
        last: Exception | None = None
        for attempt in (1, 2):
            try:
                return call()
            except (
                _Invalid,
                ValidationError,
                json.JSONDecodeError,
                anthropic.APITimeoutError,
                anthropic.APIConnectionError,
                anthropic.RateLimitError,
                anthropic.InternalServerError,
            ) as exc:
                last = exc
                log.warning("llm %s attempt %d failed: %s", what, attempt, type(exc).__name__)
            except anthropic.APIStatusError as exc:  # 4xx other than 429: not retryable
                raise LLMFailure(f"{what}: {exc.status_code}") from exc
        raise LLMFailure(f"{what}: {type(last).__name__}") from last

    @staticmethod
    def _text(response: Any) -> str:
        texts = [b.text for b in response.content if getattr(b, "type", None) == "text"]
        if not texts:
            raise _Invalid("no text")
        return "".join(texts).strip()

    # ------------------------------------------------------------------ LLMClient

    def extract(self, *, message: str, history: list[dict[str, str]], now: datetime) -> DriverFacts:
        recent = "\n".join(f"{h['role']}: {h['text']}" for h in history[-6:])
        user = (
            f"Local time now: {now:%H:%M} on {now:%d %b %Y}.\n"
            f"Recent conversation:\n{recent or '(none)'}\n\n"
            f"Driver's new message:\n{message}"
        )

        def call() -> DriverFacts:
            r = self._create(
                effort=self._settings.llm_effort,
                system=extraction.EXTRACTION_SYSTEM,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "format": {"type": "json_schema", "schema": extraction.EXTRACTION_SCHEMA}
                },
            )
            return extraction.facts_from_json(json.loads(self._text(r)))

        return self._with_retry("extract", call)

    def choose(
        self,
        *,
        state: ThreadState,
        allowed: tuple[str, ...],
        facts: DriverFacts,
        context: dict[str, object],
    ) -> ToolChoice:
        user = json.dumps(
            {
                "state": state.value,
                "allowed_tools": list(allowed),
                "driver_facts": facts.model_dump(exclude_defaults=True),
                "context": context,
            },
            default=str,
            sort_keys=True,
        )
        tools = prompts.tools_for(allowed)

        def call() -> ToolChoice:
            r = self._create(
                effort=self._settings.llm_effort,
                system=prompts.CHOOSE_SYSTEM,
                messages=[{"role": "user", "content": user}],
                tools=tools,
                tool_choice={"type": "auto"},
            )
            uses = [b for b in r.content if getattr(b, "type", None) == "tool_use"]
            if not uses:
                return ToolChoice(action="reply")
            first = uses[0]
            if first.name not in allowed:
                raise _Invalid(f"tool {first.name} not offered")
            args = {
                k: v
                for k, v in dict(first.input).items()
                if v is None or isinstance(v, (str, int, bool))
            }
            return ToolChoice(action=first.name, arguments=args)

        return self._with_retry("choose", call)

    def word(
        self,
        *,
        state: ThreadState,
        language: str,
        content: dict[str, object],
        must_include: tuple[str, ...],
    ) -> str:
        user = json.dumps(
            {
                "state": state.value,
                "language": language,
                "content": content,
                "must_include": list(must_include),
            },
            default=str,
            ensure_ascii=False,
        )

        def call() -> str:
            r = self._create(
                effort="low",
                system=prompts.WORD_SYSTEM,
                messages=[{"role": "user", "content": user}],
            )
            return self._text(r)

        return self._with_retry("word", call)
