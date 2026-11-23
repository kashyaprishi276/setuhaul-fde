"""What the driver is told. Code builds the content (every dock, time and "reach the gate by"),
the LLM only words it, and `check` rejects a reply that drops a supplied fact or states a dock
or time code did not supply (D8). `template` is the deterministic fallback."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

_TIME = re.compile(r"(?<![\d:])(\d{1,2})[:.](\d{2})(?!\d)")
_DOCK = re.compile(r"\bD\d{1,2}\b")


def _minutes_mod12(h: int, m: int) -> int:
    return (h % 12) * 60 + m


def _time_keys(tokens: Iterable[str]) -> set[int]:
    keys = set()
    for tok in tokens:
        for h, m in _TIME.findall(tok):
            keys.add(_minutes_mod12(int(h), int(m)))
    return keys


def _docks(tokens: Iterable[str]) -> set[str]:
    return {d for tok in tokens for d in _DOCK.findall(tok)}


def required_facts(content: dict[str, Any]) -> tuple[str, ...]:
    """The facts a reply of this kind must contain, in order."""
    kind = content.get("kind")
    out: list[str] = []
    if kind == "options" or (kind == "taken" and content.get("options")):
        for o in content.get("options", []):
            out += [o["dock"], o["start"], o["report_by"]]
    if kind in ("held",):
        out += [content["dock"], content["start"], content["expires"]]
    if kind in ("confirmed",):
        out += [content["dock"], content["report_by"], content["start"]]
    if kind in ("taken", "status") and content.get("dock"):
        out += [content["dock"], content["start"]]
    if kind == "ask_shipment":
        for c in content.get("candidates", []):
            out += [c["shipment_id"], c["eta"]]
    return tuple(dict.fromkeys(out))


def check(text: str, must_include: Iterable[str], allowed_extra: Iterable[str] = ()) -> list[str]:
    """Problems with a worded reply; [] means it may be sent."""
    must = tuple(must_include)
    problems: list[str] = []
    text_times = {_minutes_mod12(int(h), int(m)) for h, m in _TIME.findall(text)}
    text_docks = set(_DOCK.findall(text))
    for tok in must:
        tk = _time_keys([tok])
        if tk:
            if not tk <= text_times:
                problems.append(f"missing time {tok}")
        elif tok not in text:
            problems.append(f"missing {tok}")
    allowed_times = _time_keys(must) | _time_keys(allowed_extra)
    allowed_docks = _docks(must) | _docks(allowed_extra)
    for h, m in _TIME.findall(text):
        if _minutes_mod12(int(h), int(m)) not in allowed_times:
            problems.append(f"unsupplied time {h}:{m}")
    for d in sorted(text_docks - allowed_docks):
        problems.append(f"unsupplied dock {d}")
    return problems


def _options_lines(options: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{o['n']}) Dock {o['dock']} at {o['start']}, reach the gate by {o['report_by']}"
        for o in options
    )


def template(content: dict[str, Any], language: str) -> str:
    """Deterministic English reply for every kind. Used when the LLM is unavailable or its
    wording fails the check twice; always passes `check` with `required_facts(content)`."""
    kind = content.get("kind")
    if kind == "options":
        return (
            "These slots are free for you:\n"
            + _options_lines(content["options"])
            + "\nReply with the number to hold one."
        )
    if kind == "held":
        return (
            f"Dock {content['dock']} at {content['start']} is held for you until "
            f"{content['expires']}. Reply YES to book it."
        )
    if kind == "confirmed":
        return (
            f"Booked: Dock {content['dock']}. Reach the gate by {content['report_by']}. "
            f"Unloading starts {content['start']}."
        )
    if kind == "taken":
        head = (
            f"Sorry, Dock {content['dock']} at {content['start']} is no longer available: "
            f"{content.get('reason', 'it changed')}."
            if content.get("dock")
            else "Sorry, that slot is no longer available."
        )
        if content.get("options"):
            return head + "\nNext free:\n" + _options_lines(content["options"])
        return head + " I'm checking what else is free."
    if kind == "escalated":
        urgent = " It is marked urgent." if content.get("urgent") else ""
        return (
            f"I can't find a safe slot automatically. {content['recipient']} has your case and "
            f"will contact you.{urgent}"
        )
    if kind == "ask_shipment":
        lines = "\n".join(
            f"{c['n']}) {c['shipment_id']} to {c['facility']}, planned {c['eta']}"
            for c in content["candidates"]
        )
        return "You have more than one delivery today. Which one is this about?\n" + lines
    if kind == "status":
        if content.get("dock"):
            return (
                f"Your slot is Dock {content['dock']} at {content['start']} "
                f"({str(content.get('status', '')).lower()})."
            )
        return "I can't see a booked slot for this delivery right now."
    if kind == "limit":
        return "This chat has reached its message limit. Our operations team will help you."
    return content.get(
        "question",
        "Could you tell me what time you expect to reach the warehouse gate?",
    )
