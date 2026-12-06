"""What the driver is told. Code builds the content (every dock, time and "reach the gate by"),
the LLM only words it, and `check` rejects a reply that drops a supplied fact or states a dock
or time code did not supply (D8). `template` is the deterministic fallback."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

# ASCII digits only: `\d` would also match Devanagari (and other scripts') digits.
_TIME = re.compile(r"(?<![0-9:])([0-9]{1,2})[:.]([0-9]{2})(?![0-9])")
_DOCK = re.compile(r"\bD[0-9]{1,2}\b")

# --- times not written as 24h ASCII HH:MM (D8, P9). We require digits by design, so these are
# rejected even when they mean a supplied time.
_DEV = "\u0900-\u097f"  # Devanagari block; its matras aren't \w, so \b is unreliable there.
_D_START = f"(?<![{_DEV}])"
_D_END = f"(?![{_DEV}])"
# Any non-ASCII decimal digit (Devanagari ०-९ and other scripts), as a run like ११:३०.
_NON_ASCII_DIGITS = re.compile(r"[^\x00-\x7f\D](?:[:.]?[^\x00-\x7f\D])*")
_HI_NUM = (
    r"(?:ek|do|teen|tin|char|chaar|paanch|panch|chhe|chhah|che|saat|aath|nau|das|"
    r"gyarah|gyaarah|gyara|barah|baarah|bara)"
)
_HI_FRAC = r"(?:dedh|derh|dhai|dhaai|adhai|dhaayi)"
_HI_MOD = r"(?:saade|sade|saadhe|sadhe|sawa|sava|savva|paune|pone|paun)"
_HI_BAJE = r"(?:baje|bajey|bajay|bajkar|baj\s?ke)"
# ढ़ is written precomposed (U+095D) or as ढ + nukta (U+0922 U+093C); accept both, and plain ढ.
_RH = "(?:\u095d|\u0922\u093c|\u0922)"
_DV_NUM = f"(?:एक|दो|तीन|चार|पांच|पाँच|छह|छः|छे|सात|आठ|नौ|दस|ग्यारह|बारह|डे{_RH}|ढाई|अ{_RH}ाई)"
_DV_MOD = f"(?:सा{_RH}े|सवा|पौने)"
_DV_BAJE = "(?:बजे|बजकर|बज\\s?के)"
_EN_NUM = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_WORD_TIMES = [
    # Hinglish: "saade gyarah", "sawa do", "paune ek"
    re.compile(rf"\b{_HI_MOD}\s+{_HI_NUM}\b", re.I),
    # Hinglish: "gyarah baje", "dedh baje", "11 baje" (not "11:30 baje": that is digits)
    re.compile(rf"(?:\b(?:{_HI_NUM}|{_HI_FRAC})|(?<![0-9:])[0-9]{{1,2}})\s*{_HI_BAJE}\b", re.I),
    # Devanagari words: "साढ़े ग्यारह", "ग्यारह बजे", "११ बजे" is caught as digits too
    re.compile(f"{_D_START}{_DV_MOD}\\s+{_DV_NUM}{_D_END}"),
    re.compile(f"(?:{_D_START}{_DV_NUM}|(?<![0-9:])[0-9]{{1,2}})\\s*{_DV_BAJE}{_D_END}"),
    # English AM/PM, bare or on HH:MM: "11 am", "6 pm", "1:00 PM", "six p.m."
    re.compile(
        rf"(?:(?<![\w:])[0-9]{{1,2}}(?:[:.][0-9]{{2}})?|\b{_EN_NUM})\s*[ap]\.?\s?m\b\.?", re.I
    ),
    # English words: "noon", "midnight", "one o'clock", "11 o'clock", "half past", "quarter to"
    re.compile(r"\b(?:noon|midnight|mid-night|midday|mid-day)\b", re.I),
    re.compile(rf"(?:\b{_EN_NUM}|(?<![0-9:])[0-9]{{1,2}})\s*o['\u2019]?\s?clock\b", re.I),
    re.compile(r"\b(?:half|quarter)\s+(?:past|to)\b", re.I),
]


def _minutes(h: int, m: int) -> int:
    """Exact 24-hour minutes: 06:30 and 18:30 are different times."""
    return h * 60 + m


def _time_keys(tokens: Iterable[str]) -> set[int]:
    keys = set()
    for tok in tokens:
        for h, m in _TIME.findall(tok):
            keys.add(_minutes(int(h), int(m)))
    return keys


def non_digit_times(text: str) -> list[str]:
    """Time expressions not written as 24h ASCII HH:MM: non-ASCII digits anywhere, Hindi /
    Hinglish number-word times, and English bare-hour / AM-PM / word times."""
    found = [m.group(0).rstrip(":.") for m in _NON_ASCII_DIGITS.finditer(text)]
    for pat in _WORD_TIMES:
        found += [m.group(0).strip() for m in pat.finditer(text)]
    return list(dict.fromkeys(found))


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
    for expr in non_digit_times(text):
        problems.append(f"time not in HH:MM digits: {expr}")
    text_times = {_minutes(int(h), int(m)) for h, m in _TIME.findall(text)}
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
        if _minutes(int(h), int(m)) not in allowed_times:
            problems.append(f"unsupplied time {h}:{m}")
    for d in sorted(text_docks - allowed_docks):
        problems.append(f"unsupplied dock {d}")
    return problems


def _options_lines(options: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{o['n']}) Dock {o['dock']} at {o['start']}, reach the gate by {o['report_by']}"
        for o in options
    )


_PLANNED_NOTE = {
    "en": "These slots are based on your planned arrival. What time will you reach the gate?",
    "hi": "ये स्लॉट आपके तय पहुँचने के समय पर आधारित हैं। आप गेट पर कितने बजे पहुँचेंगे?",
    "hinglish": "Ye slots aapke planned arrival ke hisaab se hain. Aap gate par kitne baje "
    "pahunchoge?",
}


def planned_arrival_note(language: str) -> str:
    """Code's line under options searched without a time from the driver (D27): they are based
    on the planned arrival, and the driver is asked for theirs. No time or dock in it."""
    return _PLANNED_NOTE.get(language, _PLANNED_NOTE["en"])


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
