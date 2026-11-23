"""LLM boundary. `FakeLLM` replays scripted answers so tests and `make scenarios` run offline and
deterministically; the real client lives in agent/anthropic_llm.py (Track B)."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from datetime import datetime

from setuhaul.contracts import DriverFacts, LLMClient, ThreadState, ToolChoice

__all__ = ["FakeLLM", "LLMClient", "ScriptExhausted"]


class ScriptExhausted(AssertionError):
    """The conversation asked the fake LLM for more than the script provides."""


class FakeLLM:
    """Scripted LLM. `word` is deterministic when not scripted: it joins the facts the reply must
    contain, so offline transcripts still show every code-supplied time and dock."""

    def __init__(
        self,
        facts: Iterable[DriverFacts] = (),
        choices: Iterable[ToolChoice] = (),
        words: Iterable[str] = (),
    ) -> None:
        self._facts = deque(facts)
        self._choices = deque(choices)
        self._words = deque(words)
        self.calls: list[tuple[str, dict[str, object]]] = []

    def extract(self, *, message: str, history: list[dict[str, str]], now: datetime) -> DriverFacts:
        self.calls.append(("extract", {"message": message}))
        if not self._facts:
            raise ScriptExhausted(f"no scripted facts left for message {message!r}")
        return self._facts.popleft()

    def choose(
        self,
        *,
        state: ThreadState,
        allowed: tuple[str, ...],
        facts: DriverFacts,
        context: dict[str, object],
    ) -> ToolChoice:
        self.calls.append(("choose", {"state": state, "allowed": allowed}))
        if not self._choices:
            raise ScriptExhausted(f"no scripted tool choice left in state {state}")
        return self._choices.popleft()

    def word(
        self,
        *,
        state: ThreadState,
        language: str,
        content: dict[str, object],
        must_include: tuple[str, ...],
    ) -> str:
        self.calls.append(("word", {"state": state, "must_include": must_include}))
        if self._words:
            return self._words.popleft()
        return f"[{state}] " + " · ".join(must_include)


def _conforms(client: LLMClient) -> LLMClient:  # static check that FakeLLM fits the Protocol
    return client


_conforms(FakeLLM())
