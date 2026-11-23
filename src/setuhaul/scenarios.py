"""Scripted driver conversations (scenarios/L1…L6/*.yaml) replayed offline and deterministically.

Each turn sends one driver message through `agent.loop.handle_message` with a per-turn FakeLLM
script (the facts the model would extract and the tools it would pick). Everything else is real:
repo, domain, capacity, escalation and the working-copy DB. After every turn the runner checks the
turn's expectations; after every scenario it checks the integrity invariants.

    python -m setuhaul.scenarios [--dir scenarios] [--out eval/out]   (make scenarios)
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from setuhaul.agent import loop, replies
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import DriverFacts, SlotOption, ThreadState, ToolChoice
from setuhaul.db import connect, prepare_working_db, transaction
from setuhaul.evaluation import metrics
from setuhaul.log import get_logger

log = get_logger(__name__)

SCENARIO_DIR = REPO_ROOT / "scenarios"
OUT_DIR = REPO_ROOT / "eval" / "out"
RESULTS_PATH = REPO_ROOT / "eval" / "results" / "metrics.json"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SlotRef(_M):
    thread: str
    option: int = Field(ge=1)


class Choice(_M):
    action: str
    arguments: dict[str, str | int | bool | None] = Field(default_factory=dict)
    # Pick, in this thread's shown options, the option on the same first slot as another
    # thread's option N: forces two drivers onto the same capacity (brief p. 5 item 4).
    same_slot_as: SlotRef | None = None


class Event(_M):
    kind: Literal["outage", "advance"]
    thread: str | None = None  # outage: the thread whose shown option is hit
    option: int | None = None  # outage: which shown option's dock and window fails
    minutes: int = 0  # advance: move the clock


class Expect(_M):
    state: str | list[str] | None = None
    reply_contains: list[str] = Field(default_factory=list)
    reply_not_contains: list[str] = Field(default_factory=list)
    hold: bool | None = None  # the thread holds an ACTIVE hold after the turn
    booked: bool | None = None  # the shipment has a current DRIVER_CHAT appointment
    same_reply_as_turn: int | None = None  # 1-based turn index (duplicate replay)
    handoff_reason: str | None = None
    urgency: str | None = None
    min_options: int | None = None  # options shown in thread state after the turn


class Turn(_M):
    thread: str
    driver: str
    text: str
    ext: str | None = None
    facts: dict[str, Any] = Field(default_factory=dict)
    choices: list[Choice] = Field(default_factory=list)
    words: list[str] = Field(default_factory=list)
    before: list[Event] = Field(default_factory=list)
    expect: Expect = Field(default_factory=Expect)


class Scenario(_M):
    id: str
    level: str
    title: str
    brief_items: list[int] = Field(default_factory=list)
    seed_ids: list[str] = Field(default_factory=list)
    clock: str = "snapshot"
    turns: list[Turn]


class TurnResult(_M):
    index: int
    thread: str
    driver: str
    text: str
    reply: str
    state: str | None
    failures: list[str]


class ScenarioResult(_M):
    id: str
    level: str
    title: str
    brief_items: list[int]
    passed: bool
    turns: list[TurnResult]
    invariant_failures: list[str]
    error: str | None = None


class TemplateLLM(FakeLLM):
    """Scripted FakeLLM whose default wording is the production template, so offline transcripts
    read like real replies."""

    def word(self, *, state, language, content, must_include):  # type: ignore[override]
        if self._words:
            return super().word(
                state=state, language=language, content=content, must_include=must_include
            )
        self.calls.append(("word", {"state": state, "must_include": must_include}))
        return replies.template(content, language)


def load(path: Path) -> Scenario:
    return Scenario.model_validate(yaml.safe_load(path.read_text()))


def _start(clock: str) -> datetime:
    if clock == "snapshot":
        return SNAPSHOT_TS
    if clock == "evening":
        return EVENING_TS
    return datetime.fromisoformat(clock)


def _options(conn: sqlite3.Connection, thread: str) -> list[SlotOption]:
    row = conn.execute(
        "SELECT options_json FROM thread_state WHERE thread_id = ?", (thread,)
    ).fetchone()
    return [SlotOption.model_validate(o) for o in json.loads(row[0])] if row else []


def _resolve_choice(conn: sqlite3.Connection, ch: Choice, thread: str) -> ToolChoice:
    args = dict(ch.arguments)
    if ch.same_slot_as is not None:
        theirs = _options(conn, ch.same_slot_as.thread)
        if len(theirs) < ch.same_slot_as.option:
            raise AssertionError(f"{ch.same_slot_as.thread} has no option {ch.same_slot_as.option}")
        target = theirs[ch.same_slot_as.option - 1].slot_ids[0]
        mine = _options(conn, thread)
        idx = next((i for i, o in enumerate(mine) if target in o.slot_ids), None)
        if idx is None:
            raise AssertionError(f"{thread} was not offered slot {target}: no competition")
        args["option"] = idx + 1
    return ToolChoice(action=ch.action, arguments=args)


def _apply_event(conn: sqlite3.Connection, ev: Event, clock: FixedClock, n: int) -> None:
    if ev.kind == "advance":
        clock.advance(timedelta(minutes=ev.minutes))
        return
    opts = _options(conn, ev.thread or "")
    if ev.option is None or len(opts) < ev.option:
        raise AssertionError(f"outage: {ev.thread} has no option {ev.option}")
    o = opts[ev.option - 1]
    with transaction(conn):
        conn.execute(
            "INSERT INTO dock_status_events (dock_event_id, dock_id, event_type, event_start_ts, "
            "event_end_ts, reason, created_at) VALUES (?, ?, 'BREAKDOWN', ?, ?, ?, ?)",
            (
                f"SCN-DEVT-{n}",
                o.dock_id,
                (o.slot_start - timedelta(minutes=30)).isoformat(),
                (o.unload_end + timedelta(hours=1)).isoformat(),
                "Scenario: dock leveller failure mid-conversation (L5)",
                clock.now().isoformat(),
            ),
        )


def _shipment_of(conn: sqlite3.Connection, thread: str) -> str | None:
    row = conn.execute(
        "SELECT shipment_id FROM thread_state WHERE thread_id = ?", (thread,)
    ).fetchone()
    return row[0] if row else None


def _check_turn(
    conn: sqlite3.Connection, turn: Turn, reply: str, replies_so_far: list[str]
) -> list[str]:
    e, fails = turn.expect, []
    st = loop.thread_state_of(conn, turn.thread)
    if e.state is not None:
        wanted = [e.state] if isinstance(e.state, str) else e.state
        if st is None or st.value not in wanted:
            fails.append(f"state {st} not in {wanted}")
    fails += [f"reply lacks {s!r}" for s in e.reply_contains if s not in reply]
    fails += [f"reply has {s!r}" for s in e.reply_not_contains if s in reply]
    shipment = _shipment_of(conn, turn.thread)
    if e.hold is not None:
        (n,) = conn.execute(
            "SELECT COUNT(*) FROM holds WHERE thread_id = ? AND hold_status = 'ACTIVE'",
            (turn.thread,),
        ).fetchone()
        if bool(n) != e.hold:
            fails.append(f"active hold {bool(n)} != {e.hold}")
    if e.booked is not None:
        (n,) = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE shipment_id = ? AND is_current = 1 "
            "AND booking_source = 'DRIVER_CHAT' AND appointment_status = 'CONFIRMED'",
            (shipment,),
        ).fetchone()
        if bool(n) != e.booked:
            fails.append(f"booked {bool(n)} != {e.booked}")
    if e.same_reply_as_turn is not None and reply != replies_so_far[e.same_reply_as_turn - 1]:
        fails.append(f"reply differs from turn {e.same_reply_as_turn}")
    if e.handoff_reason or e.urgency:
        row = conn.execute(
            "SELECT reason_code, urgency FROM handoffs WHERE thread_id = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (turn.thread,),
        ).fetchone()
        if row is None:
            fails.append("no handoff")
        else:
            if e.handoff_reason and row[0] != e.handoff_reason:
                fails.append(f"handoff {row[0]} != {e.handoff_reason}")
            if e.urgency and row[1] != e.urgency:
                fails.append(f"urgency {row[1]} != {e.urgency}")
    if e.min_options is not None and len(_options(conn, turn.thread)) < e.min_options:
        fails.append(f"fewer than {e.min_options} options shown")
    return fails


def invariants(conn: sqlite3.Connection) -> list[str]:
    """Integrity checks that must hold after any scenario (decision 13)."""
    fails = []
    for slot, n in conn.execute(
        "SELECT slot_id, COUNT(*) FROM slot_claims WHERE claim_status = 'ACTIVE' "
        "GROUP BY slot_id HAVING COUNT(*) > 1"
    ):
        fails.append(f"slot {slot} has {n} active claims")
    for slot, n in conn.execute(
        "SELECT slot_id, COUNT(*) FROM appointments WHERE appointment_status IN "
        "('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS') GROUP BY slot_id HAVING COUNT(*) > 1"
    ):
        fails.append(f"slot {slot} has {n} live appointments")
    for thread, shipment in conn.execute(
        "SELECT ts.thread_id, ts.shipment_id FROM thread_state ts WHERE ts.state = 'CONFIRMED' "
        "AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.shipment_id = ts.shipment_id "
        "AND a.is_current = 1 AND a.booking_source = 'DRIVER_CHAT')"
    ):
        fails.append(f"{thread} says CONFIRMED but {shipment} has no chat booking")
    for (hid,) in conn.execute(
        "SELECT handoff_id FROM handoffs WHERE recipient_contact_id IS NULL "
        "AND delivery_status <> 'OPS_QUEUE'"
    ):
        fails.append(f"handoff {hid} delivered to nobody")
    return fails


def run_scenario(sc: Scenario, conn: sqlite3.Connection, settings: Settings) -> ScenarioResult:
    clock = FixedClock(_start(sc.clock))
    results: list[TurnResult] = []
    sent: list[str] = []
    error = None
    try:
        for i, turn in enumerate(sc.turns, start=1):
            for j, ev in enumerate(turn.before):
                _apply_event(conn, ev, clock, i * 10 + j)
            choices = [_resolve_choice(conn, ch, turn.thread) for ch in turn.choices]
            llm = TemplateLLM(
                facts=[DriverFacts.model_validate(turn.facts)], choices=choices, words=turn.words
            )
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
            results.append(
                TurnResult(
                    index=i,
                    thread=turn.thread,
                    driver=turn.driver,
                    text=turn.text,
                    reply=reply,
                    state=st.value if isinstance(st, ThreadState) else None,
                    failures=_check_turn(conn, turn, reply, sent),
                )
            )
    except NotImplementedError:
        raise
    except Exception as exc:  # a scenario that crashes is a failed scenario, with the reason
        error = f"{type(exc).__name__}: {exc}"
        log.exception("scenario %s crashed", sc.id)
    inv = invariants(conn)
    passed = error is None and not inv and all(not t.failures for t in results)
    return ScenarioResult(
        id=sc.id,
        level=sc.level,
        title=sc.title,
        brief_items=sc.brief_items,
        passed=passed,
        turns=results,
        invariant_failures=inv,
        error=error,
    )


def transcript(sc: Scenario, res: ScenarioResult) -> str:
    lines = [
        f"# {sc.id}: {sc.title}",
        "",
        f"Level {sc.level} · brief p. 5 items {', '.join(map(str, sc.brief_items)) or '-'} · "
        f"seed {', '.join(sc.seed_ids)} · clock {sc.clock}",
        f"**Result:** {'PASS' if res.passed else 'FAIL'}",
        "",
    ]
    for t in res.turns:
        lines += [
            f"**{t.driver} ({t.thread})**: {t.text}",
            "",
            f"> **Agent** `[{t.state}]`: " + t.reply.replace("\n", "\n> "),
            "",
        ]
        lines += [f"- ❌ {f}" for f in t.failures]
    lines += [f"- ❌ invariant: {f}" for f in res.invariant_failures]
    if res.error:
        lines.append(f"- ❌ error: {res.error}")
    return "\n".join(lines) + "\n"


def run_all(
    scenario_dir: Path = SCENARIO_DIR,
    out_dir: Path = OUT_DIR,
    settings: Settings | None = None,
    results_path: Path | None = RESULTS_PATH,
) -> list[ScenarioResult]:
    settings = settings or Settings.from_env()
    out = out_dir / "transcripts"
    out.mkdir(parents=True, exist_ok=True)
    results = []
    per_scenario: dict[str, dict[str, Any]] = {}
    for path in sorted(scenario_dir.glob("L*/*.yaml")):
        sc = load(path)
        db_path = prepare_working_db(settings, REPO_ROOT / "var" / "scenarios" / f"{sc.id}.sqlite")
        conn = connect(db_path)
        try:
            s = replace(settings, working_db=db_path)
            res = run_scenario(sc, conn, s)
            per_scenario[sc.id] = metrics.report(conn, _start(sc.clock), s)
        finally:
            conn.close()
        (out / f"{sc.id}.md").write_text(transcript(sc, res))
        results.append(res)
    (out_dir / "scenarios.json").write_text(
        json.dumps([r.model_dump() for r in results], indent=2, default=str)
    )
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            json.dumps(summarise(results, per_scenario), indent=1, default=str) + "\n"
        )
    return results


def summarise(
    results: list[ScenarioResult], per_scenario: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """The scenario run's measures (brief p. 9), totalled across scenarios. Each scenario runs
    on its own copy of the seed, so counts add up and turns pool across threads."""
    threads = [t for r in per_scenario.values() for t in r["conversations"]["per_thread"]]
    usable = [t for t in threads if t["usable_outcome"]]

    def median(xs: list[Any]) -> float | None:
        vals = sorted(x for x in xs if x is not None)
        if not vals:
            return None
        mid = len(vals) // 2
        return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2

    esc = [r["escalations"] for r in per_scenario.values()]
    return {
        "scenarios": len(results),
        "passed": sum(r.passed for r in results),
        "totals": {
            "allocation_conflicts": sum(
                sum(r["allocation_integrity"].values()) for r in per_scenario.values()
            ),
            "confirmed_bookings": sum(
                r["booking_rule_breaks"]["chat_bookings"] for r in per_scenario.values()
            ),
            "bookings_breaking_a_rule": sum(
                r["booking_rule_breaks"]["rule_breaks"] for r in per_scenario.values()
            ),
            "priority_policy_violations": sum(
                r["priority_violations"]["violations"] for r in per_scenario.values()
            ),
            "escalations": sum(e["handoffs"] for e in esc),
            "escalations_handled_correctly": sum(e["handled_correctly"] for e in esc),
            "threads": len(threads),
            "threads_with_usable_outcome": len(usable),
            "median_driver_turns_to_outcome": median([t["driver_turns"] for t in usable]),
            "median_clarifications": median([t["clarifications"] for t in threads]),
            "max_clarifications": max((t["clarifications"] for t in threads), default=None),
            "resolved_without_takeover": sum(t["final_state"] != "ESCALATED" for t in usable),
        },
        "per_scenario": per_scenario,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=SCENARIO_DIR)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    try:
        results = run_all(args.dir, args.out)
    except NotImplementedError as exc:
        sys.stderr.write(f"scenarios need Track A's repo/domain/capacity (stub hit: {exc})\n")
        return 2
    failed = [r for r in results if not r.passed]
    for r in results:
        log.info("scenario %s %s", r.id, "PASS" if r.passed else "FAIL")
    sys.stderr.write(
        f"{len(results) - len(failed)}/{len(results)} scenarios passed; "
        f"transcripts in {args.out / 'transcripts'}\n"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
