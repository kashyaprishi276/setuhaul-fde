"""Which options to offer, in what order (decision 7, U2 working policy). Pure.

Booking is first-confirm-wins (enforced by the DB). Offers protect scarce capacity: a reefer or
heavy slot is not offered to a truck that has a feasible standard option."""

from __future__ import annotations

from setuhaul.contracts import FacilitySnapshot, ShipmentContext, SlotOption

MAX_OPTIONS_SHOWN = 3


def rank_options(
    ctx: ShipmentContext, options: list[SlotOption], snapshot: FacilitySnapshot
) -> list[SlotOption]:
    """FEASIBLE options only, scarce ones dropped when a standard one exists, earliest first,
    rank 1..n, at most MAX_OPTIONS_SHOWN."""
    raise NotImplementedError("Track A · P2")
