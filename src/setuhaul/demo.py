"""`make demo`: the scripted driver conversations (scenarios/L1…L6) against the real model.

Same driver messages as `make scenarios`, but the model does all three LLM jobs (extract facts,
choose tools, word replies): the YAML's `facts`/`choices`/`words` are ignored. Code still decides
capacity, so the outcome checks (state, hold, booked, hand-off, options shown) and the integrity
invariants must hold; reply wording is a soft check. Calls, tokens, LLM failures and reply-check
failures are measured from outside the loop (a counting proxy, a usage tap on the API client and
a log watcher), so `agent/` is unchanged.

    python -m setuhaul.demo [--dry-run] [--only L4]       (make demo)
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from setuhaul.agent import loop
from setuhaul.agent.anthropic_llm import TIMEOUT_SECONDS, AnthropicLLM
from setuhaul.agent.errors import LLMFailure
from setuhaul.clock import FixedClock
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import DriverFacts, LLMClient, ThreadState, ToolChoice
from setuhaul.db import connect, prepare_working_db
from setuhaul.log import bind, configure, get_logger
from setuhaul.scenarios import (
    SCENARIO_DIR,
    Expect,
    Scenario,
    Turn,
    _apply_event,
    _check_turn,
    _start,
    invariants,
    load,
)

log = get_logger(__name__)

OUT_DIR = REPO_ROOT / "eval" / "out" / "demo"
RESULTS_PATH = REPO_ROOT / "eval" / "results" / "demo.json"
WORK_DIR = REPO_ROOT / "var" / "demo"

JOBS = ("extract", "choose", "word")
# Outcome expectations: code decides these, so the real model must reach them. Wording varies.
HARD = ("state", "hold", "booked", "min_options", "same_reply_as_turn", "handoff_reason", "urgency")
SOFT = ("reply_contains", "reply_not_contains")
# AnthropicLLM's own default (anthropic_llm.py builds its client with max_retries=2).
SDK_MAX_RETRIES = 2
# The loop logs this when the model's wording fails replies.check (loop._word).
D8_REJECTED = "reply rejected by D8 check"


# --------------------------------------------------------------------------- measuring


class Meter:
    """Per-scenario counters. `calls` are logical LLMClient calls (what the loop asked for);
    `api_calls` and `tokens` come from the API responses (AnthropicLLM retries once on invalid
    output, so api_calls can exceed calls)."""

    def __init__(self) -> None:
        self.calls = dict.fromkeys(JOBS, 0)
        self.failures = dict.fromkeys(JOBS, 0)
        self.api_calls = dict.fromkeys(JOBS, 0)
        self.tokens = {j: {"input": 0, "output": 0} for j in JOBS}
        self.job: str | None = None  # the job in flight, for the usage tap
        self.events: list[dict[str, Any]] = []  # this turn's calls, cleared per turn
        self.rejections: list[str] = []  # this turn's D8 rejections

    def start_turn(self) -> None:
        self.events, self.rejections = [], []

    def api_response(self, usage: Any) -> None:
        job = self.job or "unattributed"
        if job not in self.api_calls:
            self.api_calls[job] = 0
            self.tokens[job] = {"input": 0, "output": 0}
        self.api_calls[job] += 1
        if usage is not None:
            self.tokens[job]["input"] += int(getattr(usage, "input_tokens", 0) or 0)
            self.tokens[job]["output"] += int(getattr(usage, "output_tokens", 0) or 0)


class CountingLLM:
    """LLMClient proxy: counts calls and LLMFailures per job and records what the model returned
    (facts, tool choices, wording) for the transcript. Behaviour is the inner client's."""

    def __init__(self, inner: LLMClient, meter: Meter) -> None:
        self._inner = inner
        self._meter = meter

    def _call(self, job: str, fn: Callable[[], Any]) -> Any:
        m = self._meter
        m.calls[job] += 1
        m.job = job
        try:
            out = fn()
        except LLMFailure as exc:
            m.failures[job] += 1
            m.events.append({"job": job, "failure": str(exc)})
            raise
        finally:
            m.job = None
        m.events.append({"job": job, "out": out})
        return out

    def extract(self, *, message: str, history: list[dict[str, str]], now: datetime) -> DriverFacts:
        return self._call(
            "extract", lambda: self._inner.extract(message=message, history=history, now=now)
        )

    def choose(
        self,
        *,
        state: ThreadState,
        allowed: tuple[str, ...],
        facts: DriverFacts,
        context: dict[str, object],
    ) -> ToolChoice:
        return self._call(
            "choose",
            lambda: self._inner.choose(state=state, allowed=allowed, facts=facts, context=context),
        )

    def word(
        self,
        *,
        state: ThreadState,
        language: str,
        content: dict[str, object],
        must_include: tuple[str, ...],
    ) -> str:
        return self._call(
            "word",
            lambda: self._inner.word(
                state=state, language=language, content=content, must_include=must_include
            ),
        )


class _TappedMessages:
    def __init__(self, inner: Any, tap: UsageTap) -> None:
        self._inner = inner
        self._tap = tap

    def create(self, **kwargs: Any) -> Any:
        response = self._inner.create(**kwargs)
        if self._tap.meter is not None:
            self._tap.meter.api_response(getattr(response, "usage", None))
        return response


class UsageTap:
    """Wraps the Anthropic client handed to AnthropicLLM and reads `usage` off every response,
    so tokens are measured without changing anthropic_llm.py."""

    def __init__(self, client: Any) -> None:
        self.meter: Meter | None = None
        # Both paths: beta.messages (Anthropic direct) and messages (OpenRouter, D13).
        beta = getattr(client, "beta", None)
        if beta is not None:
            self.beta = SimpleNamespace(messages=_TappedMessages(beta.messages, self))
        if hasattr(client, "messages"):
            self.messages = _TappedMessages(client.messages, self)


class _RejectionWatch(logging.Handler):
    """Captures the loop's D8 rejection warnings (reply-check failures) into the meter."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.meter: Meter | None = None

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if self.meter is not None and msg.startswith(D8_REJECTED):
            self.meter.rejections.append(msg.removeprefix(D8_REJECTED).lstrip(": "))


# --------------------------------------------------------------------------- clients


@dataclass
class TurnContext:
    scenario: Scenario | None
    index: int  # 1-based turn number
    turn: Turn | None
    conn: sqlite3.Connection | None
    meter: Meter


ClientForTurn = Callable[[TurnContext], LLMClient]


class LiveClients:
    """The production client: one AnthropicLLM for the whole run, its API client tapped for
    token usage. Built only for a real run (never for --dry-run or tests)."""

    def __init__(self, settings: Settings, raw_client: Any | None = None) -> None:
        if raw_client is None:
            import anthropic

            raw_client = anthropic.Anthropic(timeout=TIMEOUT_SECONDS, max_retries=SDK_MAX_RETRIES)
        self._tap = UsageTap(raw_client)
        self._llm = AnthropicLLM(settings, client=self._tap)

    def __call__(self, ctx: TurnContext) -> LLMClient:
        self._tap.meter = ctx.meter
        return self._llm


# --------------------------------------------------------------------------- running


def _dump(x: Any) -> Any:
    return x.model_dump(exclude_defaults=True) if hasattr(x, "model_dump") else x


def _expectations(
    conn: sqlite3.Connection, turn: Turn, reply: str, sent: list[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Each expectation checked on its own (scenarios._check_turn with one field set)."""
    hard, soft = [], []
    for name in HARD:
        want = getattr(turn.expect, name)
        if want is None:
            continue
        one = turn.model_copy(update={"expect": Expect(**{name: want})})
        fails = _check_turn(conn, one, reply, sent)
        hard.append(
            {"check": name, "expected": want, "passed": not fails, "detail": "; ".join(fails)}
        )
    for name in SOFT:
        for s in getattr(turn.expect, name):
            ok = (s in reply) if name == "reply_contains" else (s not in reply)
            soft.append({"check": name, "expected": s, "passed": ok})
    return hard, soft


def run_scenario(
    sc: Scenario,
    conn: sqlite3.Connection,
    settings: Settings,
    client_for_turn: ClientForTurn,
    watch: _RejectionWatch,
) -> dict[str, Any]:
    clock = FixedClock(_start(sc.clock))
    meter = Meter()
    watch.meter = meter
    turns: list[dict[str, Any]] = []
    sent: list[str] = []
    error = None
    try:
        for i, turn in enumerate(sc.turns, start=1):
            for j, ev in enumerate(turn.before):
                _apply_event(conn, ev, clock, i * 10 + j)
            meter.start_turn()
            calls_before = dict(meter.calls)
            llm = CountingLLM(client_for_turn(TurnContext(sc, i, turn, conn, meter)), meter)
            reply = loop.handle_message(
                conn,
                thread_id=turn.thread,
                driver_id=turn.driver,
                text=turn.text,
                external_message_id=turn.ext or f"{sc.id}-{i}",
                llm=llm,
                clock=clock,
                settings=settings,
            )
            sent.append(reply)
            st = loop.thread_state_of(conn, turn.thread)
            hard, soft = _expectations(conn, turn, reply, sent)
            ev = meter.events
            words = [e["out"] for e in ev if e["job"] == "word" and "out" in e]
            word_calls = sum(e["job"] == "word" for e in ev)
            early_failure = any(e["job"] in ("extract", "choose") and "failure" in e for e in ev)
            turns.append(
                {
                    "index": i,
                    "thread": turn.thread,
                    "driver": turn.driver,
                    "text": turn.text,
                    "reply": reply,
                    "state": st.value if st else None,
                    "escalated": st is ThreadState.ESCALATED,
                    "extracted": next(
                        (_dump(e["out"]) for e in ev if e["job"] == "extract" and "out" in e),
                        None,
                    ),
                    "chosen": [
                        {"action": e["out"].action, "arguments": e["out"].arguments}
                        for e in ev
                        if e["job"] == "choose" and "out" in e
                    ],
                    "calls": {j: meter.calls[j] - calls_before[j] for j in JOBS},
                    "llm_failures": [f"{e['job']}: {e['failure']}" for e in ev if "failure" in e],
                    "llm_failure_escalation": early_failure and st is ThreadState.ESCALATED,
                    "reply_check_failures": list(meter.rejections),
                    "template_fallback": word_calls > 0 and reply not in words,
                    "hard": hard,
                    "soft": soft,
                }
            )
    except Exception as exc:  # a crash is a failed scenario, with the reason
        error = f"{type(exc).__name__}: {exc}"
        log.exception("demo scenario %s crashed", sc.id)
    finally:
        watch.meter = None
    inv = invariants(conn)
    passed = error is None and not inv and all(c["passed"] for t in turns for c in t["hard"])
    return {
        "id": sc.id,
        "level": sc.level,
        "title": sc.title,
        "seed_ids": sc.seed_ids,
        "passed": passed,
        "error": error,
        "invariants": inv,
        "calls": dict(meter.calls),
        "api_calls": dict(meter.api_calls),
        "tokens": meter.tokens,
        "llm_failures": dict(meter.failures),
        "llm_failure_escalations": sum(t["llm_failure_escalation"] for t in turns),
        "reply_check_failures": sum(len(t["reply_check_failures"]) for t in turns),
        "template_fallbacks": sum(t["template_fallback"] for t in turns),
        "soft_check_failures": sum(not c["passed"] for t in turns for c in t["soft"]),
        "turns": turns,
    }


def transcript(sc: Scenario, res: dict[str, Any]) -> str:
    lines = [
        f"# {sc.id}: {sc.title} (live model)",
        "",
        f"Level {sc.level} · seed {', '.join(sc.seed_ids)} · clock {sc.clock}",
        f"**Result:** {'PASS' if res['passed'] else 'FAIL'} · calls {res['calls']} · "
        f"tokens {res['tokens']}",
        "",
    ]
    for t in res["turns"]:
        lines += [f"**{t['driver']} ({t['thread']})**: {t['text']}", ""]
        if t["extracted"] is not None:
            lines.append(f"- extracted: `{json.dumps(t['extracted'], ensure_ascii=False)}`")
        for c in t["chosen"]:
            args = f" {json.dumps(c['arguments'])}" if c["arguments"] else ""
            lines.append(f"- chose: `{c['action']}`{args}")
        lines += [f"- ⚠️ LLM failure: {f}" for f in t["llm_failures"]]
        lines += [f"- ⚠️ reply check: {r}" for r in t["reply_check_failures"]]
        if t["template_fallback"]:
            lines.append("- ⚠️ sent the deterministic template instead of the model's wording")
        lines += [
            "",
            f"> **Agent** `[{t['state']}]`: " + t["reply"].replace("\n", "\n> "),
            "",
        ]
        lines += [f"- ❌ {c['check']}: {c['detail']}" for c in t["hard"] if not c["passed"]]
        lines += [
            f"- (soft) {c['check']} {c['expected']!r} not met" for c in t["soft"] if not c["passed"]
        ]
    lines += [f"- ❌ invariant: {f}" for f in res["invariants"]]
    if res["error"]:
        lines.append(f"- ❌ error: {res['error']}")
    return "\n".join(lines) + "\n"


def _select(scenario_dir: Path, only: str | None) -> list[Scenario]:
    scs = [load(p) for p in sorted(scenario_dir.glob("L*/*.yaml"))]
    if only:
        scs = [s for s in scs if s.level == only or s.id.startswith(only)]
    return scs


def _add(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    for k, v in b.items():
        out[k] = _add(out.get(k, {}), v) if isinstance(v, dict) else out.get(k, 0) + v
    return out


def summarise(results: list[dict[str, Any]], client: str) -> dict[str, Any]:
    totals: dict[str, Any] = {}
    for key in ("calls", "api_calls", "tokens", "llm_failures"):
        acc: dict[str, Any] = {}
        for r in results:
            acc = _add(acc, r[key])
        totals[key] = acc
    for key in (
        "llm_failure_escalations",
        "reply_check_failures",
        "template_fallbacks",
        "soft_check_failures",
    ):
        totals[key] = sum(r[key] for r in results)
    totals["invariant_failures"] = sum(len(r["invariants"]) for r in results)
    totals["turns"] = sum(len(r["turns"]) for r in results)
    return {
        "client": client,
        "scenarios": len(results),
        "passed": sum(r["passed"] for r in results),
        "totals": totals,
        "per_scenario": results,
    }


def run_all(
    client_for_turn: ClientForTurn | None = None,
    *,
    only: str | None = None,
    scenario_dir: Path = SCENARIO_DIR,
    out_dir: Path = OUT_DIR,
    results_path: Path | None = RESULTS_PATH,
    work_dir: Path = WORK_DIR,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    settings = settings or Settings.from_env()
    if client_for_turn is None:
        client_for_turn = LiveClients(settings)
        client = f"AnthropicLLM({settings.llm_model})"
    else:
        client = getattr(client_for_turn, "__name__", type(client_for_turn).__name__)
    transcripts = out_dir / "transcripts"
    transcripts.mkdir(parents=True, exist_ok=True)
    watch = _RejectionWatch()
    loop_log = logging.getLogger(loop.log.name)
    loop_log.addHandler(watch)
    results = []
    try:
        for sc in _select(scenario_dir, only):
            db_path = prepare_working_db(settings, work_dir / f"{sc.id}.sqlite")
            conn = connect(db_path)
            try:
                with bind(scenario=sc.id):
                    res = run_scenario(
                        sc, conn, replace(settings, working_db=db_path), client_for_turn, watch
                    )
            finally:
                conn.close()
            (transcripts / f"{sc.id}.md").write_text(transcript(sc, res))
            log.info("demo scenario %s %s", sc.id, "PASS" if res["passed"] else "FAIL")
            results.append(res)
    finally:
        loop_log.removeHandler(watch)
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            json.dumps(summarise(results, client), indent=1, default=str, ensure_ascii=False) + "\n"
        )
    return results


def dry_run(scenario_dir: Path = SCENARIO_DIR, only: str | None = None) -> dict[str, int]:
    """How many real calls a full run makes: at least one per job per driver turn. More when the
    model takes extra tool steps (up to loop.MAX_STEPS) or its wording is re-worded once; each
    logical call may also be retried once by AnthropicLLM. No client is built."""
    scs = _select(scenario_dir, only)
    turns = sum(len(s.turns) for s in scs)
    per_turn_max = 1 + loop.MAX_STEPS + 2
    return {
        "scenarios": len(scs),
        "turns": turns,
        "jobs": len(JOBS),
        "calls": turns * len(JOBS),
        "max_calls": turns * per_turn_max,
        "max_api_calls": turns * per_turn_max * 2,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print the call count; call nothing")
    ap.add_argument("--only", help="one scenario, by level (L4) or id prefix")
    ap.add_argument("--dir", type=Path, default=SCENARIO_DIR)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    if args.dry_run:
        p = dry_run(args.dir, args.only)
        sys.stdout.write(
            f"dry run: {p['scenarios']} scenarios, {p['turns']} driver turns x {p['jobs']} jobs "
            f"= {p['calls']} calls (at least one extract, choose and word per turn; up to "
            f"{p['max_calls']} with extra tool steps and re-words, {p['max_api_calls']} API "
            f"requests with retries). No calls made.\n"
        )
        return 0
    configure("WARNING")
    settings = Settings.from_env()
    if not settings.seed_db.exists():
        sys.stderr.write(f"error: {settings.seed_db} not found; run 'make db' first\n")
        return 2
    results = run_all(only=args.only, scenario_dir=args.dir, out_dir=args.out, settings=settings)
    data = summarise(results, f"AnthropicLLM({settings.llm_model})")
    t = data["totals"]
    sys.stdout.write(
        f"{data['passed']}/{data['scenarios']} scenarios passed on outcomes; "
        f"calls {t['calls']}, tokens {t['tokens']}, LLM failures {t['llm_failures']}, "
        f"reply-check failures {t['reply_check_failures']}, template fallbacks "
        f"{t['template_fallbacks']}, soft-check misses {t['soft_check_failures']}, "
        f"invariant failures {t['invariant_failures']}.\n"
        f"Transcripts in {args.out / 'transcripts'}; summary in {RESULTS_PATH}\n"
    )
    return 0 if data["passed"] == data["scenarios"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
