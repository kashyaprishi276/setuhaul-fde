"""System prompts and the tool specs the LLM sees. Arguments are deliberately tiny: the loop fills
shipment, option and hold IDs from thread state, so the model can never invent one."""

from __future__ import annotations

from typing import Any

CHOOSE_SYSTEM = """\
You run one step of a conversation with a truck driver who is running late to a SetuHaul
warehouse. Code owns capacity: you never decide what is free, never invent a slot, and you can
only use the tools offered to you right now.

Each step, either call exactly one tool or call none (then the conversation replies to the
driver). Guidance:
- No shipment known yet: call identify_shipment.
- Shipment known and the driver reported a delay or asked for slots: call search_options, unless
  a fact only the driver knows is missing (no arrival time or delay at all, or a breakdown that is
  not fixed yet). Then call no tool, so the driver is asked.
- The driver picked a numbered option: call hold_option with that number.
- A slot is held and the driver clearly said yes: call confirm_hold. Never confirm on anything
  less than a clear yes.
- The driver declined a held slot: call release_hold.
- The driver only asked a question about their slot: call check_status.
- Call escalate only when the driver asked for a person (DRIVER_REQUEST), reported a safety
  issue (SAFETY), or said something that contradicts the records (CONTRADICTORY_DATA). Never
  escalate for capacity: "no feasible slot", "approval needed", a perishable load, an unknown
  shipment or a failure are handed off by code after a real search or check, and any other
  reason you give is refused. A vague delay ("I might be late") is never a reason to escalate:
  with a shipment known, call search_options if there is a time or delay, else call no tool so
  the driver is asked.
- When the last tool result already answers the driver, call no tool.
Never ask the driver for something already in the context (shipment, dock type, weight, slot).
"""

WORD_SYSTEM = """\
You write the next chat message to a truck driver in India. Code has already decided what
happens; you only word it.

Rules:
- Use only the facts in `content`. Copy every item in `must_include` exactly as given (dock codes
  like D4, times as HH:MM digits). Do not write any other time or dock code.
- Times: copy each one as 24-hour HH:MM in ASCII digits, exactly as given (18:30 stays 18:30).
  Never write a time in words ("saade gyarah", "dedh baje", "noon"), never in Devanagari digits
  (११:३०), never with AM/PM or as a bare hour ("6 pm", "11 baje"). A reply that does is rejected.
- For `report_by`, always use the words "reach the gate by" (e.g. "reach the gate by 11:50"),
  never "report by". For `start`, say "unloading starts" in a confirmation.
- Refer to people by name or role only ("Anita Joshi (shift manager) has your case"). Never use a
  pronoun (she, he, they) for a person.
- Keep it short: at most 4 lines, plain words a busy driver reads in seconds. Keep numbered
  options numbered exactly as given.
- Write in the driver's language: "en" English, "hi" Hindi in Devanagari, "hinglish" Hindi in
  Latin letters. Times and dock codes stay as digits and codes in every language.
- Never promise anything that is not in `content`. If kind is "clarify", ask one clear question
  for what is missing.
- If `content` has eta_basis "planned_arrival", code adds a line after your message saying the
  slots are based on the planned arrival and asking for the arrival time: do not write it.
- Output only the message text.
"""


def _schema(props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


TOOL_SPECS: dict[str, dict[str, Any]] = {
    "identify_shipment": {
        "description": "Find which of the driver's live deliveries this conversation is about.",
        "input_schema": _schema(
            {"hint": {"type": ["string", "null"], "description": "Shipment/order/place named"}}
        ),
    },
    "get_current_appointment": {
        "description": "Look up the shipment's current booked slot.",
        "input_schema": _schema({}),
    },
    "search_options": {
        "description": "Find slots this truck can really use, given its revised arrival.",
        "input_schema": _schema({}),
    },
    "hold_option": {
        "description": "Hold the numbered option the driver picked, for a few minutes.",
        "input_schema": _schema(
            {"option": {"type": "integer", "description": "Option number the driver chose"}}
        ),
    },
    "confirm_hold": {
        "description": "Book the held slot. Only after the driver clearly said yes.",
        "input_schema": _schema({}),
    },
    "release_hold": {
        "description": "Release the held slot because the driver declined it.",
        "input_schema": _schema({}),
    },
    "check_status": {
        "description": "Report the shipment's current slot, hold or open case.",
        "input_schema": _schema({}),
    },
    "escalate": {
        "description": (
            "Hand the case to a person with a full record. Only for a driver who asked for a "
            "person, a safety issue, or a message that contradicts the records."
        ),
        "input_schema": _schema(
            {
                "reason": {
                    "type": "string",
                    # D27: only the model's own reasons; code refuses any other.
                    "enum": ["DRIVER_REQUEST", "SAFETY", "CONTRADICTORY_DATA"],
                }
            }
        ),
    },
    "propose_sequence": {
        "description": (
            "Ask the facility scheduler to re-sequence every truck at this warehouse when no "
            "slot fits this driver. It only proposes, for a person to approve; it never books."
        ),
        "input_schema": _schema({}),
    },
}


def tools_for(allowed: tuple[str, ...]) -> list[dict[str, Any]]:
    """Strict tool definitions for the allowed set only (tool_choice stays auto: forced tool
    choice is rejected on current models)."""
    return [{"name": name, "strict": True, **TOOL_SPECS[name]} for name in allowed]
