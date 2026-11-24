"""Fact-extraction accuracy per field and language (I8, mentor weak point #11).

Scores an LLMClient's `extract` against eval/datasets/extraction_gold.json. Only the fields in
each item's `expected` are scored, plus `intent` against `intent_any`. Run against the real model:

    python -m setuhaul.evaluation.extraction --out eval/results/multilingual.json

That calls the paid API once per item (36 calls); the test suite uses FakeLLM instead.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from setuhaul.agent.extraction import to_local_datetime
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import DriverFacts, LLMClient
from setuhaul.log import get_logger

log = get_logger("evaluation.extraction")

GOLD_PATH = REPO_ROOT / "eval" / "datasets" / "extraction_gold.json"


@dataclass(frozen=True)
class GoldItem:
    id: str
    source_message_id: str
    language: str
    text: str
    now: datetime
    expected: dict[str, Any]
    intent_any: tuple[str, ...]


def load_gold(path: Path = GOLD_PATH) -> list[GoldItem]:
    doc = json.loads(path.read_text())
    return [
        GoldItem(
            id=i["id"],
            source_message_id=i["source_message_id"],
            language=i["language"],
            text=i["text"],
            now=datetime.fromisoformat(i["now"]),
            expected=i["expected"],
            intent_any=tuple(i["intent_any"]),
        )
        for i in doc["items"]
    ]


TIME_FIELDS = ("eta_time", "latest_finish", "earliest_wanted")
SCORING = (
    "time fields compared after code resolves them (agent.extraction.to_local_datetime at the "
    "message's time), as the service uses them; raw_accuracy compares the model's strings"
)


def _resolved(hhmm: Any, now: datetime) -> Any:
    dt = to_local_datetime(hhmm, now) if isinstance(hhmm, str) else None
    return dt.strftime("%H:%M") if dt is not None else hhmm


def score_item(pred: DriverFacts, item: GoldItem, *, resolve_times: bool = True) -> dict[str, bool]:
    """Field → correct? for every scored field of one item. By default a time field is compared
    after code resolves it ("06:30" said at 16:24 is 18:30), because that is what the service
    acts on; `resolve_times=False` compares the model's raw strings."""
    got = pred.model_dump()
    result = {}
    for field, want in item.expected.items():
        have = got.get(field)
        if resolve_times and field in TIME_FIELDS:
            have, want = _resolved(have, item.now), _resolved(want, item.now)
        result[field] = have == want
    result["intent"] = pred.intent in item.intent_any
    return result


def evaluate(llm: LLMClient, items: list[GoldItem]) -> dict[str, Any]:
    """Accuracy overall, per language and per field, plus every miss with what was extracted."""
    per_lang: dict[str, list[bool]] = defaultdict(list)
    per_field: dict[str, list[bool]] = defaultdict(list)
    per_lang_field: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    misses: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    raw: list[bool] = []
    for item in items:
        try:
            pred = llm.extract(message=item.text, history=[], now=item.now)
        except Exception as exc:  # a failed call is a miss on every field, not a crash
            log.warning("extraction failed", extra={"item": item.id})
            errors.append({"id": item.id, "error": f"{type(exc).__name__}: {exc}"})
            scores = {f: False for f in item.expected} | {"intent": False}
            raw += list(scores.values())
            pred = None
        else:
            scores = score_item(pred, item)
            raw += list(score_item(pred, item, resolve_times=False).values())
        for field, ok in scores.items():
            per_lang[item.language].append(ok)
            per_field[field].append(ok)
            per_lang_field[item.language][field].append(ok)
            if not ok:
                misses.append(
                    {
                        "id": item.id,
                        "field": field,
                        "expected": item.intent_any if field == "intent" else item.expected[field],
                        "got": None if pred is None else pred.model_dump().get(field),
                    }
                )

    def rate(xs: list[bool]) -> float:
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    every = [ok for xs in per_field.values() for ok in xs]
    return {
        "items": len(items),
        "fields_scored": len(every),
        "accuracy": rate(every),
        "raw_accuracy": rate(raw),
        "scoring": SCORING,
        "by_language": {k: rate(v) for k, v in sorted(per_lang.items())},
        "by_field": {k: rate(v) for k, v in sorted(per_field.items())},
        "by_language_field": {
            lang: {f: rate(v) for f, v in sorted(fields.items())}
            for lang, fields in sorted(per_lang_field.items())
        },
        "misses": misses,
        "errors": errors,
    }


def rescore(report: dict[str, Any], items: list[GoldItem]) -> dict[str, Any]:
    """Re-score a stored report offline, with no model calls: a time-field miss whose value code
    resolves to the expected time (\"06:30\" said at 16:24 is 18:30) stops being a miss. Used for
    the 2026-11-24 baseline, which was scored on raw strings. Every other miss stays."""
    by_id = {i.id: i for i in items if i.id in _report_ids(report, items)}

    def still_wrong(m: dict[str, Any]) -> bool:
        if m["field"] not in TIME_FIELDS:
            return True
        now = by_id[m["id"]].now
        return _resolved(m["got"], now) != _resolved(m["expected"], now)

    def rate(ok: int, n: int) -> float:
        return round(ok / n, 4) if n else 0.0

    misses = [m for m in report["misses"] if still_wrong(m)]
    total = {lang: 0 for lang in sorted({i.language for i in by_id.values()})}
    for i in by_id.values():
        total[i.language] += len(i.expected) + 1  # + intent
    lang_of = {i.id: i.language for i in by_id.values()}
    n = sum(total.values())
    out = {k: v for k, v in report.items() if k not in ("by_field", "by_language_field")}
    out.update(
        {
            "fields_scored": n,
            "accuracy": rate(n - len(misses), n),
            "raw_accuracy": rate(n - len(report["misses"]), n),
            "scoring": SCORING + " (re-scored offline from the stored misses: rescore())",
            "by_language": {
                lang: rate(t - sum(lang_of[m["id"]] == lang for m in misses), t)
                for lang, t in total.items()
            },
            "misses": misses,
        }
    )
    return out


def _report_ids(report: dict[str, Any], items: list[GoldItem]) -> set[str]:
    """The items a report covers: all of them when it scored the full set, else those named."""
    if report.get("items") == len(items):
        return {i.id for i in items}
    return {m["id"] for m in report["misses"]} | {e["id"] for e in report.get("errors", [])}


def main() -> None:  # pragma: no cover - calls the paid API
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "eval/results/multilingual.json")
    parser.add_argument("--rescore", type=Path, help="re-score a stored report offline (free)")
    args = parser.parse_args()
    if args.rescore:
        report = rescore(json.loads(args.rescore.read_text()), load_gold())
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
        log.info("rescored report written", extra={"path": str(args.out)})
        return
    from setuhaul.agent.anthropic_llm import AnthropicLLM

    settings = Settings.from_env()
    report = evaluate(AnthropicLLM(settings), load_gold())
    report["model"] = settings.llm_model
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    log.info("extraction accuracy written", extra={"path": str(args.out)})


if __name__ == "__main__":  # pragma: no cover
    main()
