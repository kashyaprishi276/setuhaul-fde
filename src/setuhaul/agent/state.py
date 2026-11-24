"""The thread state machine is code (D7, docs/state-model.md §3). The LLM may only pick a tool that
the current state allows; anything else is refused and logged."""

from __future__ import annotations

from setuhaul.contracts import ThreadState

ALLOWED_TOOLS: dict[ThreadState, tuple[str, ...]] = {
    ThreadState.NEW: ("identify_shipment", "check_status", "escalate"),
    ThreadState.IDENTIFIED: (
        "get_current_appointment",
        "search_options",
        "check_status",
        "escalate",
        "propose_sequence",
    ),
    ThreadState.OPTIONS_SHOWN: (
        "search_options",
        "hold_option",
        "check_status",
        "escalate",
        "propose_sequence",
    ),
    ThreadState.HELD: ("confirm_hold", "release_hold", "search_options", "escalate"),
    ThreadState.CONFIRMED: ("check_status", "search_options"),
    ThreadState.ESCALATED: ("check_status",),
    ThreadState.CLOSED: (),
}

# chat_threads.thread_status for each of our states (seed enum).
THREAD_STATUS: dict[ThreadState, str] = {
    ThreadState.NEW: "WAITING_FOR_DRIVER",
    ThreadState.IDENTIFIED: "OPEN",
    ThreadState.OPTIONS_SHOWN: "WAITING_FOR_DRIVER",
    ThreadState.HELD: "WAITING_FOR_DRIVER",
    ThreadState.CONFIRMED: "RESOLVED",
    ThreadState.ESCALATED: "ESCALATED",
    ThreadState.CLOSED: "CLOSED",
}


def allowed(state: ThreadState) -> tuple[str, ...]:
    return ALLOWED_TOOLS[state]


def is_allowed(state: ThreadState, tool: str) -> bool:
    return tool in ALLOWED_TOOLS[state]
