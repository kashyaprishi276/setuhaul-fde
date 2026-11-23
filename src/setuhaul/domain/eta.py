"""Revised ETA as a range with a confidence level (decision 3, STATUS.md I2). Pure."""

from __future__ import annotations

from datetime import datetime

from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, EtaEstimate, EtaUpdateView, ShipmentContext


def estimate_eta(
    ctx: ShipmentContext,
    facts: DriverFacts | None,
    latest_update: EtaUpdateView | None,
    now: datetime,
    settings: Settings,
) -> EtaEstimate:
    """Gate-in beats everything; then this message; then the latest update; then the plan.
    Confidence is set by code from the facts (exact time + resolved cause = HIGH; vague = LOW),
    and the late end adds the confidence buffer from settings."""
    raise NotImplementedError("Track A · P2")
