"""Frozen interface contracts shared by Track A (domain, capacity, scheduling) and Track B (tools,
escalation, agent, web). Changing anything here needs both Rishi and Aakash to agree
(docs/build-plan.md §4). The state model these types encode is docs/state-model.md.

Layering (CLAUDE.md):
  repo.py         reads the DB into these models (I/O, no decisions)
  domain/*        pure functions over these models (no I/O, no LLM, no clock calls; `now` is passed)
  capacity.py     the only writer of claims, holds, bookings (BEGIN IMMEDIATE, re-check at commit)
  escalation.py   builds and stores hand-off records
  tools/*         typed tool functions the agent may call; each takes an idempotency key
  agent/*         the LLM: extract facts, choose an allowed tool, word the reply
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --------------------------------------------------------------------------- enums


class Confidence(StrEnum):
    HIGH = "HIGH"  # exact clock time and the cause is resolved ("tyre repaired, reach 11:10")
    MEDIUM = "MEDIUM"  # a time with an unresolved but ordinary cause ("traffic, ETA 10:50")
    LOW = "LOW"  # vague or relative ("late by one hour", "around 12:30-13:00")


class EtaSource(StrEnum):
    MESSAGE = "MESSAGE"  # extracted from the driver's message in this conversation
    DRIVER_DECLARED = "DRIVER_DECLARED"  # latest eta_updates row from the driver
    OPERATIONS_OVERRIDE = "OPERATIONS_OVERRIDE"
    WAREHOUSE_ESTIMATE = "WAREHOUSE_ESTIMATE"
    ORIGINAL_PLAN = "ORIGINAL_PLAN"
    GATE_IN = "GATE_IN"  # the truck has already checked in: arrival is a fact


class Verdict(StrEnum):
    FEASIBLE = "FEASIBLE"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"  # only a person may approve (RULE005, after close: I6)
    INFEASIBLE = "INFEASIBLE"


class Reason(StrEnum):
    """Why an option is not FEASIBLE. Every code maps to a test and a plain-words refusal."""

    WRONG_FACILITY = "WRONG_FACILITY"
    DOCK_TYPE_MISMATCH = "DOCK_TYPE_MISMATCH"  # A16: derived from dock attributes, not rules only
    REEFER_REQUIRED = "REEFER_REQUIRED"  # RULE003
    OVERWEIGHT = "OVERWEIGHT"  # A15, RULE004
    DOCK_UNAVAILABLE = "DOCK_UNAVAILABLE"  # outage / maintenance overlapping the window (A10)
    SLOT_BLOCKED = "SLOT_BLOCKED"  # appointment_slots.slot_status != OPEN
    SLOT_TAKEN = "SLOT_TAKEN"  # an ACTIVE claim exists on a needed slot
    NEXT_SLOT_UNAVAILABLE = "NEXT_SLOT_UNAVAILABLE"  # unload overruns into a slot not free (I5)
    SLOT_ALREADY_STARTED = "SLOT_ALREADY_STARTED"  # slot start + no-show grace is before arrival
    OUTSIDE_OPENING_HOURS = "OUTSIDE_OPENING_HOURS"
    STARTS_AFTER_LAST_START = "STARTS_AFTER_LAST_START"  # RULE005 21:00 -> NEEDS_APPROVAL
    FINISHES_AFTER_CLOSE = "FINISHES_AFTER_CLOSE"  # after 22:00 -> NEEDS_APPROVAL (assumed)
    AFTER_DRIVER_DEADLINE = "AFTER_DRIVER_DEADLINE"  # finishes after the driver's latest finish


class ThreadState(StrEnum):
    NEW = "NEW"
    IDENTIFIED = "IDENTIFIED"
    OPTIONS_SHOWN = "OPTIONS_SHOWN"
    HELD = "HELD"
    CONFIRMED = "CONFIRMED"
    ESCALATED = "ESCALATED"
    CLOSED = "CLOSED"


class HoldOutcome(StrEnum):
    HELD = "HELD"
    TAKEN_BY_OTHER = "TAKEN_BY_OTHER"
    NO_LONGER_FEASIBLE = "NO_LONGER_FEASIBLE"


class ConfirmOutcome(StrEnum):
    CONFIRMED = "CONFIRMED"
    EXPIRED = "EXPIRED"  # the hold lapsed; the slot may or may not still be free
    NO_LONGER_FEASIBLE = "NO_LONGER_FEASIBLE"  # re-check at commit failed (CLAUDE.md rule 3)
    NOT_FOUND = "NOT_FOUND"  # no such hold, or not ACTIVE (released, already confirmed by others)


class EscalationReason(StrEnum):
    NO_FEASIBLE_SLOT = "NO_FEASIBLE_SLOT"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"  # only options left need a person (I6)
    PERISHABLE_URGENT = "PERISHABLE_URGENT"  # reefer / temperature-controlled (SHP1015, L6)
    CONTRADICTORY_DATA = "CONTRADICTORY_DATA"  # A19, A28
    SHIPMENT_UNRESOLVED = "SHIPMENT_UNRESOLVED"  # still unknown after 2 questions (A18)
    SAFETY = "SAFETY"  # driver safety words: accident, injury, unsafe
    LLM_FAILURE = "LLM_FAILURE"  # refusal / timeout / invalid output after one retry
    DRIVER_REQUEST = "DRIVER_REQUEST"  # driver asked for a person


class Urgency(StrEnum):
    NORMAL = "NORMAL"
    URGENT = "URGENT"


# --------------------------------------------------------------------------- read models (repo.py)


class AppointmentView(_Model):
    appointment_id: str
    slot_id: str
    dock_id: str
    dock_code: str
    slot_start: datetime
    slot_end: datetime
    status: str


class ShipmentContext(_Model):
    """Everything the DB knows about a shipment. The agent never asks the driver for these."""

    shipment_id: str
    driver_id: str
    vehicle_id: str
    facility_id: str
    facility_name: str
    required_dock_type: Literal["ANY", "STANDARD", "REEFER", "HEAVY"]
    temperature_control_required: bool
    load_weight_kg: int
    expected_unload_min: int
    priority_code: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"]
    product_category: str
    current_status: str
    original_eta: datetime
    latest_eta: datetime | None
    gate_in_ts: datetime | None  # facility_checkins: the truck has arrived
    current_appointment: AppointmentView | None


class EtaUpdateView(_Model):
    eta_update_id: str
    source_type: str
    declared_eta: datetime
    confidence: Confidence
    created_at: datetime
    note: str | None


class DockView(_Model):
    dock_id: str
    dock_code: str
    dock_type: Literal["STANDARD", "REEFER", "HEAVY"]
    supports_refrigerated: bool
    max_vehicle_weight_kg: int
    dock_status: str


class SlotView(_Model):
    slot_id: str
    dock_id: str
    start: datetime
    end: datetime
    slot_status: Literal["OPEN", "BLOCKED", "CLOSED"]
    claimed_by_shipment: str | None  # shipment holding the ACTIVE claim, if any


class OutageView(_Model):
    dock_id: str
    start: datetime
    end: datetime | None  # None = until further notice
    kind: str


class FacilitySnapshot(_Model):
    """One facility at `as_of`: docks, the slot grid with claims, outages, hours and rules."""

    facility_id: str
    as_of: datetime
    open_time: str  # "06:00"
    close_time: str  # "22:00"
    checkin_grace_min: int
    last_new_start: str | None  # RULE005 "21:00", if the facility has one
    no_show_grace_min: int  # RULE002/RULE006
    docks: tuple[DockView, ...]
    slots: tuple[SlotView, ...]  # sorted by dock, start
    outages: tuple[OutageView, ...]


# --------------------------------------------------------------------------- domain results


class EtaEstimate(_Model):
    shipment_id: str
    earliest: datetime
    latest: datetime  # feasibility plans against this, the late end (I2)
    confidence: Confidence
    source: EtaSource
    basis: str  # one line for the hand-off record and the readout


class SlotOption(_Model):
    option_id: str  # f"{shipment_id}:{first_slot_id}", stable across re-checks
    shipment_id: str
    facility_id: str
    dock_id: str
    dock_code: str
    slot_ids: tuple[str, ...]  # consecutive slots on one dock (I5); first is the booked slot
    slot_start: datetime
    report_by: datetime  # "reach the gate by" (I7)
    unload_start: datetime
    unload_end: datetime  # includes dock turnover
    verdict: Verdict
    reasons: tuple[Reason, ...] = ()
    scarce: bool = False  # a reefer/heavy slot another truck could need (priority policy)
    rank: int | None = None


class HoldResult(_Model):
    outcome: HoldOutcome
    hold_id: str | None = None
    option: SlotOption
    expires_at: datetime | None = None
    reasons: tuple[Reason, ...] = ()


class ConfirmResult(_Model):
    outcome: ConfirmOutcome
    appointment_id: str | None = None
    replaced_appointment_id: str | None = None
    option: SlotOption | None = None
    reasons: tuple[Reason, ...] = ()


class SequenceProposal(_Model):
    """Scheduling tool output (decision 8). Proposes only; never books."""

    facility_id: str
    as_of: datetime
    objective: str
    rule: Literal["FCFS", "SCORED_DISPATCH"]
    assignments: tuple[SlotOption, ...]
    unassigned: tuple[str, ...]  # shipment ids
    score: dict[str, float]  # waiting_min, missed_appointments, changed_promises


# --------------------------------------------------------------------------- conversation models


class DriverFacts(_Model):
    """What the LLM extracts from driver text. Times are local 24h "HH:MM"; code anchors them
    to a date. Nothing here is trusted over the DB (CLAUDE.md rule 2)."""

    shipment_hint: str | None = None  # "SHP1013", an order ref, a destination name
    eta_time: str | None = None  # "11:20"
    eta_window: tuple[str, str] | None = None  # ("12:30", "13:00")
    delay_minutes: int | None = Field(default=None, ge=0)
    delay_reason: (
        Literal["TRAFFIC", "BREAKDOWN", "WEATHER", "LATE_DEPARTURE", "LOADING_DELAY", "ROUTE_ISSUE"]
        | None
    ) = None
    cause_resolved: bool | None = None  # e.g. "tyre repaired" -> True
    vague_time: bool = False  # "around", "about", "late by an hour"
    latest_finish: str | None = None  # "I must leave by 13:30"
    earliest_wanted: str | None = None  # "anything after 12"
    intent: Literal[
        "REPORT_DELAY",
        "ASK_OPTIONS",
        "CHOOSE_OPTION",
        "CONFIRM",
        "DECLINE",
        "CHECK_STATUS",
        "EARLY_ARRIVAL",
        "TALK_TO_PERSON",
        "OTHER",
    ] = "OTHER"
    chosen_option: int | None = Field(default=None, ge=1)  # "the second one" -> 2
    safety_concern: bool = False
    language: Literal["en", "hi", "hinglish"] = "en"


ToolName = Literal[
    "identify_shipment",
    "get_current_appointment",
    "search_options",
    "hold_option",
    "confirm_hold",
    "release_hold",
    "check_status",
    "escalate",
    "propose_sequence",
]


class ToolChoice(_Model):
    """The LLM's next step: one tool from the allowed set, or a reply to the driver."""

    action: ToolName | Literal["reply"]
    arguments: dict[str, str | int | bool | None] = Field(default_factory=dict)


class HandoffRecord(_Model):
    handoff_id: str
    reason: EscalationReason
    urgency: Urgency
    thread_id: str | None
    shipment_id: str | None
    facility_id: str | None
    summary: str  # one paragraph a coordinator can act on without opening the chat
    facts: dict[str, str | int | bool | None]
    options_tried: tuple[SlotOption, ...]
    needs_approval_options: tuple[SlotOption, ...]
    recommended_action: str
    recipient_contact_id: str | None
    delivery_status: Literal["DELIVERED", "OPS_QUEUE"]
    created_at: datetime


# --------------------------------------------------------------------------- LLM boundary


class LLMClient(Protocol):
    """Implemented by agent/anthropic_llm.py (real) and agent/llm.py FakeLLM (tests, replay)."""

    def extract(
        self, *, message: str, history: list[dict[str, str]], now: datetime
    ) -> DriverFacts: ...

    def choose(
        self,
        *,
        state: ThreadState,
        allowed: tuple[str, ...],
        facts: DriverFacts,
        context: dict[str, object],
    ) -> ToolChoice: ...

    def word(
        self,
        *,
        state: ThreadState,
        language: str,
        content: dict[str, object],
        must_include: tuple[str, ...],
    ) -> str: ...
