"""Is a start slot feasible for this shipment, and why not (decision 4)? Pure.

Timing rule (STATUS.md I2 + I4 + I6 + I7):
  unload_start  = max(slot start, eta.latest + gate_to_dock_min)
  unload_end    = unload_start + expected_unload_min + dock_turnover_min
  slots needed  = consecutive slots on the same dock from the start slot until unload_end (I5)
  INFEASIBLE    if a needed slot is blocked, claimed or under an outage; dock type, reefer or weight
                fail; unload_start > slot start + no-show grace; outside opening hours; after the
                driver's latest finish
  NEEDS_APPROVAL if unload_start > last new start (RULE005) or unload_end > close (assumed)
"""

from __future__ import annotations

from datetime import datetime

from setuhaul.config import Settings
from setuhaul.contracts import EtaEstimate, FacilitySnapshot, ShipmentContext, SlotOption


def evaluate_options(
    ctx: ShipmentContext,
    eta: EtaEstimate,
    snapshot: FacilitySnapshot,
    now: datetime,
    settings: Settings,
    latest_finish: datetime | None = None,
) -> list[SlotOption]:
    """One SlotOption per candidate start slot at the shipment's facility, each with a verdict
    and reasons, sorted by unload_start. Callers filter by verdict."""
    raise NotImplementedError("Track A · P2")
