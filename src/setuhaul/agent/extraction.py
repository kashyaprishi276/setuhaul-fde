"""Fact extraction: the prompt and JSON schema the LLM fills, and the code that turns its local
"HH:MM" strings into timezone-aware datetimes. Nothing extracted is trusted over the DB."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Any

from setuhaul.contracts import DriverFacts

# Times up to this far in the past still mean "today" ("reaching 10:10" said at 10:15).
PAST_TOLERANCE = timedelta(minutes=15)
_HHMM = re.compile(r"^\s*(\d{1,2})[:.](\d{2})\s*$")

EXTRACTION_SYSTEM = """\
You read one message from a truck driver who is delivering to a SetuHaul warehouse in India and
pull out facts. You never decide slots, docks or bookings; code does that.

Rules:
- Only extract what the driver actually said in this message. Use null when they did not say it.
  Never guess a shipment, a time or a delay.
- Times are local. Write them as 24-hour "HH:MM". If the driver uses a 12-hour time without am/pm
  ("ETA 6:30" said in the afternoon), write the time as they said it ("06:30"); code resolves it.
- eta_time: a single arrival time at the warehouse ("reaching 11:20" -> "11:20").
- eta_window_from / eta_window_to: when they give a range ("between 12:30 and 1").
- delay_minutes: when they give a delay instead of a time ("late by one hour" -> 60,
  "dedh ghanta" -> 90). A repair time is not an arrival delay: if they say the truck is still being
  repaired, set cause_resolved=false and do not invent a delay.
- vague_time: true for "around", "about", "late by an hour", "shaam ko", or any estimate without
  an exact clock time.
- cause_resolved: true when the cause is clearly over ("tyre repaired"), false when it is still
  going on ("tyre burst, mechanic coming"), null when unknown.
- latest_finish: the latest time they can leave the warehouse ("I must leave before 1:30").
- earliest_wanted: "anything after 12", "slots after 1 PM".
- intent: REPORT_DELAY, ASK_OPTIONS (wants to see slots), CHOOSE_OPTION (picks one of the numbered
  options shown), CONFIRM (says yes/book it/haan to a held slot), DECLINE, CHECK_STATUS,
  EARLY_ARRIVAL, TALK_TO_PERSON (asks for a human/manager/call), OTHER.
- chosen_option: the option number they picked ("the second one", "2", "doosra" -> 2).
- shipment_hint: a shipment id, order number, destination, product or load type they name
  ("heavy trailer", "frozen load", "reefer"); else null.
- safety_concern: true for accidents, injury, threats, feeling unsafe, fire, medical emergency.
- language: "en" for English, "hi" for Hindi in Devanagari, "hinglish" for Hindi in Latin letters.
"""

_NULLABLE_STR = {"type": ["string", "null"]}


def _nullable_enum(values: list[str]) -> dict[str, Any]:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}]}


EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "shipment_hint": _NULLABLE_STR,
        "eta_time": _NULLABLE_STR,
        "eta_window_from": _NULLABLE_STR,
        "eta_window_to": _NULLABLE_STR,
        "delay_minutes": {"type": ["integer", "null"]},
        "delay_reason": _nullable_enum(
            ["TRAFFIC", "BREAKDOWN", "WEATHER", "LATE_DEPARTURE", "LOADING_DELAY", "ROUTE_ISSUE"]
        ),
        "cause_resolved": {"type": ["boolean", "null"]},
        "vague_time": {"type": "boolean"},
        "latest_finish": _NULLABLE_STR,
        "earliest_wanted": _NULLABLE_STR,
        "intent": {
            "type": "string",
            "enum": [
                "REPORT_DELAY",
                "ASK_OPTIONS",
                "CHOOSE_OPTION",
                "CONFIRM",
                "DECLINE",
                "CHECK_STATUS",
                "EARLY_ARRIVAL",
                "TALK_TO_PERSON",
                "OTHER",
            ],
        },
        "chosen_option": {"type": ["integer", "null"]},
        "safety_concern": {"type": "boolean"},
        "language": {"type": "string", "enum": ["en", "hi", "hinglish"]},
    },
    "required": [
        "shipment_hint",
        "eta_time",
        "eta_window_from",
        "eta_window_to",
        "delay_minutes",
        "delay_reason",
        "cause_resolved",
        "vague_time",
        "latest_finish",
        "earliest_wanted",
        "intent",
        "chosen_option",
        "safety_concern",
        "language",
    ],
    "additionalProperties": False,
}


def facts_from_json(raw: dict[str, Any]) -> DriverFacts:
    """Map the model's flat JSON (EXTRACTION_SCHEMA) onto DriverFacts; validation is pydantic's."""
    data = dict(raw)
    lo, hi = data.pop("eta_window_from", None), data.pop("eta_window_to", None)
    data["eta_window"] = (lo, hi) if lo and hi else None
    if data.get("delay_minutes") is not None and data["delay_minutes"] < 0:
        data["delay_minutes"] = None
    if data.get("chosen_option") is not None and data["chosen_option"] < 1:
        data["chosen_option"] = None
    return DriverFacts.model_validate(data)


_ALWAYS_NEW = {"intent", "chosen_option", "safety_concern", "language"}
_ETA_FIELDS = {"eta_time", "eta_window", "delay_minutes"}


def merge(prev: DriverFacts | None, new: DriverFacts) -> DriverFacts:
    """Facts accumulate across turns (an answer to "what time?" keeps the earlier delay cause), but
    intent, choice, safety and language always come from the newest message."""
    if prev is None:
        return new
    data = prev.model_dump()
    new_data = new.model_dump()
    gave_eta = any(new_data[f] is not None for f in _ETA_FIELDS)
    for field, value in new_data.items():
        if field in _ALWAYS_NEW:
            data[field] = value
        elif field == "vague_time":
            if gave_eta:
                data[field] = value
        elif value is not None:
            data[field] = value
    return DriverFacts.model_validate(data)


def parse_hhmm(hhmm: str | None) -> time | None:
    if not hhmm:
        return None
    m = _HHMM.match(hhmm)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return time(h, mi)


def to_local_datetime(hhmm: str | None, now: datetime) -> datetime | None:
    """The next sensible occurrence of a local "HH:MM" at or after `now` (minus a small
    tolerance). A 12-hour reading wins when the morning reading has already passed today
    ("ETA 6:30" said at 16:24 means 18:30)."""
    t = parse_hhmm(hhmm)
    if t is None:
        return None
    today = now.date()
    hours = [t.hour]
    if 1 <= t.hour < 12:
        hours.append(t.hour + 12)
    candidates = [
        datetime.combine(today, time(h, t.minute), tzinfo=now.tzinfo) for h in sorted(hours)
    ]
    for c in candidates:
        if c >= now - PAST_TOLERANCE:
            return c
    return candidates[0] + timedelta(days=1)
