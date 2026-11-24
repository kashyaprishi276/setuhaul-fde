"""`make demo` runner (docs/specs/demo-spec.md), offline. A fake client stands in for the model
(it returns the YAML's own facts and tool choices), so these tests never touch the network. The
real model is only used by `make demo` itself, run by hand.

Seed IDs: L1 = THR011 / SHP1017 / DRV001; L4 = DRV006 / SHP1006 and DRV013 / SHP1013 (both
compete for the same noon capacity); L6 = DRV015 / SHP1015 (reefer, no feasible slot)."""

import json
from collections import Counter
from types import SimpleNamespace

import pytest

from setuhaul import demo, scenarios
from setuhaul.agent.errors import LLMFailure
from setuhaul.agent.llm import FakeLLM
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ThreadState, ToolChoice

pytestmark = pytest.mark.integration


def _facts(ctx: demo.TurnContext) -> list[DriverFacts]:
    return [DriverFacts.model_validate(ctx.turn.facts)]


def _choices(ctx: demo.TurnContext) -> list[ToolChoice]:
    return [scenarios._resolve_choice(ctx.conn, ch, ctx.turn.thread) for ch in ctx.turn.choices]


def mimic(created: list | None = None):
    """A FakeLLM that does what a well-behaved model would: the YAML's facts and choices, and
    the production template as wording."""

    def make(ctx: demo.TurnContext):
        llm = scenarios.TemplateLLM(facts=_facts(ctx), choices=_choices(ctx))
        if created is not None:
            created.append(llm)
        return llm

    return make


def run(tmp_path, factory, only=None):
    return demo.run_all(
        client_for_turn=factory,
        only=only,
        out_dir=tmp_path / "out",
        results_path=tmp_path / "demo.json",
        work_dir=tmp_path / "work",
        settings=Settings.from_env(),
    )


def test_every_scenario_runs_end_to_end_and_demo_json_has_the_right_shape(tmp_path):
    results = run(tmp_path, mimic())
    assert [r["id"][:2] for r in results] == ["L1", "L2", "L3", "L4", "L5", "L6"]
    assert all(r["passed"] for r in results), [
        (r["id"], r["error"], [t["hard"] for t in r["turns"]]) for r in results if not r["passed"]
    ]
    data = json.loads((tmp_path / "demo.json").read_text())
    assert data["scenarios"] == 6 and data["passed"] == 6
    assert sum(len(s["turns"]) for s in data["per_scenario"]) == 24
    assert set(data["totals"]) >= {
        "calls",
        "tokens",
        "llm_failures",
        "llm_failure_escalations",
        "reply_check_failures",
        "template_fallbacks",
        "soft_check_failures",
        "invariant_failures",
    }
    l1 = data["per_scenario"][0]
    assert set(l1) >= {"id", "passed", "turns", "invariants", "calls", "tokens", "llm_failures"}
    assert l1["invariants"] == []
    t1 = l1["turns"][0]
    assert set(t1) >= {"thread", "driver", "text", "reply", "state", "extracted", "chosen"}
    assert {c["check"] for c in t1["hard"]} == {"state", "min_options", "hold", "booked"}
    assert all(c["passed"] for c in t1["hard"])
    assert t1["soft"] == [
        {"check": "reply_contains", "expected": "reach the gate by", "passed": True}
    ]
    assert t1["extracted"]["eta_time"] == "12:45"
    assert [c["action"] for c in t1["chosen"]] == ["identify_shipment", "search_options"]
    md = (tmp_path / "out" / "transcripts" / "L1-options-only.md").read_text()
    assert "THR011" in md and "DRV001" in md and "SHP1017" in md and "PASS" in md
    assert "identify_shipment" in md  # what the model chose is in the transcript


def test_a_wrong_model_is_reported_as_a_failure_not_a_crash(tmp_path):
    # L1 / THR011 / DRV001: the "model" never calls a tool, so no options are ever shown.
    def lazy(ctx):
        return scenarios.TemplateLLM(facts=_facts(ctx), choices=[ToolChoice(action="reply")])

    (res,) = run(tmp_path, lazy, only="L1")
    assert not res["passed"] and res["error"] is None
    failed = {c["check"] for c in res["turns"][0]["hard"] if not c["passed"]}
    assert "state" in failed and "min_options" in failed
    data = json.loads((tmp_path / "demo.json").read_text())
    assert data["passed"] == 0


def test_reply_wording_is_a_soft_check(tmp_path):
    # FakeLLM's own wording lists every fact but not the template phrase "reach the gate by":
    # reported as a soft failure, the scenario still passes on outcomes.
    def plain(ctx):
        return FakeLLM(facts=_facts(ctx), choices=_choices(ctx))

    (res,) = run(tmp_path, plain, only="L1")
    assert res["passed"]
    assert res["turns"][0]["soft"][0]["passed"] is False
    assert res["soft_check_failures"] == 1
    assert res["reply_check_failures"] == 0


def test_call_counter_counts_per_job(tmp_path):
    # L4: DRV013/SHP1013 (THR003) holds and confirms; DRV006/SHP1006 (THR001) loses the race.
    created: list = []
    (res,) = run(tmp_path, mimic(created), only="L4")
    assert res["passed"]
    expected = Counter(job for llm in created for job, _ in llm.calls)
    assert res["calls"] == {j: expected[j] for j in demo.JOBS}
    assert res["calls"]["extract"] == 8 and res["calls"]["word"] == 8
    assert res["calls"]["choose"] == sum(
        len(t.choices)
        for t in scenarios.load(scenarios.SCENARIO_DIR / "L4" / "trucks_chase_slots.yaml").turns
    )
    per_turn = [t["calls"] for t in res["turns"]]
    assert sum(c["choose"] for c in per_turn) == res["calls"]["choose"]


def test_llm_failure_escalates_and_is_counted(tmp_path):
    # L6 / DRV015 / SHP1015: extraction fails, the loop escalates (decision 12).
    class Broken(FakeLLM):
        def extract(self, **kw):
            raise LLMFailure("extract: timeout")

    (res,) = run(tmp_path, lambda ctx: Broken(), only="L6")
    assert res["llm_failures"]["extract"] == 1
    assert res["llm_failure_escalations"] == 1
    assert res["turns"][0]["state"] == ThreadState.ESCALATED.value
    assert res["invariants"] == []


def test_reply_check_failures_and_template_fallback_are_counted(tmp_path):
    # L1 / THR011: the "model" invents a dock and a time; D8 rejects it twice per turn and the
    # loop sends the deterministic template instead.
    def inventive(ctx):
        return FakeLLM(facts=_facts(ctx), choices=_choices(ctx), words=["Dock Z9 at 03:33"] * 2)

    (res,) = run(tmp_path, inventive, only="L1")
    assert res["passed"]
    assert res["reply_check_failures"] == 4  # 2 turns x (first try + re-word)
    assert res["template_fallbacks"] == 2
    t1 = res["turns"][0]
    assert t1["template_fallback"] and len(t1["reply_check_failures"]) == 2
    assert "Z9" not in t1["reply"]


def test_tokens_come_from_the_api_usage_of_the_real_client_class(tmp_path):
    # AnthropicLLM over a fake transport: no network, but the real client code path.
    class Messages:
        def __init__(self):
            self.n = 0

        def create(self, **kw):
            self.n += 1
            return SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text="Dock D4 at 12:00.")],
                usage=SimpleNamespace(input_tokens=100, output_tokens=7),
            )

    transport = SimpleNamespace(beta=SimpleNamespace(messages=Messages()))
    live = demo.LiveClients(Settings.from_env({}), raw_client=transport)
    meter = demo.Meter()
    llm = demo.CountingLLM(live(demo.TurnContext(None, 1, None, None, meter)), meter)
    llm.word(state=ThreadState.HELD, language="en", content={}, must_include=())
    llm.choose(
        state=ThreadState.NEW, allowed=("identify_shipment",), facts=DriverFacts(), context={}
    )
    assert transport.beta.messages.n == 2
    assert meter.calls == {"extract": 0, "choose": 1, "word": 1}
    assert meter.api_calls == {"extract": 0, "choose": 1, "word": 1}
    assert meter.tokens["word"] == {"input": 100, "output": 7}
    assert meter.tokens["choose"] == {"input": 100, "output": 7}


def test_tokens_are_tapped_on_the_openrouter_path(tmp_path):
    # D13: with the openrouter provider AnthropicLLM calls client.messages.create (no beta). The
    # tap must wrap that path too, or the paid demo crashes on its first call.
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text="Dock D4 at 12:00.")],
            usage=SimpleNamespace(input_tokens=50, output_tokens=5),
        )

    transport = SimpleNamespace(messages=SimpleNamespace(create=create))
    settings = Settings.from_env({"SETUHAUL_LLM_PROVIDER": "openrouter"})
    live = demo.LiveClients(settings, raw_client=transport)
    meter = demo.Meter()
    llm = demo.CountingLLM(live(demo.TurnContext(None, 1, None, None, meter)), meter)
    llm.word(state=ThreadState.HELD, language="en", content={}, must_include=())
    assert len(calls) == 1 and "fallbacks" not in calls[0]
    assert meter.tokens["word"] == {"input": 50, "output": 5}


def test_dry_run_makes_no_calls_and_prints_the_count(monkeypatch, capsys):
    def boom(*a, **kw):
        raise AssertionError("dry run built a real client")

    monkeypatch.setattr(demo, "AnthropicLLM", boom)
    monkeypatch.setattr(demo, "LiveClients", boom)
    assert demo.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "24 driver turns" in out and "72 calls" in out
    assert demo.main(["--dry-run", "--only", "L4"]) == 0
    out = capsys.readouterr().out
    assert "8 driver turns" in out and "24 calls" in out


def test_working_dbs_are_copies_and_the_seed_is_untouched(tmp_path):
    seed = Settings.from_env().seed_db
    before = seed.stat().st_mtime_ns
    run(tmp_path, mimic(), only="L4")
    assert seed.stat().st_mtime_ns == before
    work = sorted((tmp_path / "work").glob("*.sqlite"))
    assert [p.name for p in work] == ["L4-trucks-chase-slots.sqlite"]
    assert work[0].resolve() != seed.resolve()
