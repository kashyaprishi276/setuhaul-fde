"""Facility-level scheduling tool (brief p. 10, decision 8). Reads structured data only, never
free text; proposes a sequence, never books. Track A · Fri."""

from __future__ import annotations

from datetime import datetime

from setuhaul.config import Settings
from setuhaul.contracts import EtaEstimate, FacilitySnapshot, SequenceProposal, ShipmentContext


def propose_sequence(
    snapshot: FacilitySnapshot,
    trucks: list[tuple[ShipmentContext, EtaEstimate]],
    now: datetime,
    settings: Settings,
    rule: str = "SCORED_DISPATCH",
) -> SequenceProposal:
    raise NotImplementedError("Track A · P11")
