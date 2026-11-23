"""Read-only queries that turn DB rows into contract models. No decisions here. Track A owns it."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from setuhaul.contracts import EtaUpdateView, FacilitySnapshot, ShipmentContext


def load_shipment_context(conn: sqlite3.Connection, shipment_id: str) -> ShipmentContext | None:
    """Shipment, facility, latest ETA, gate-in and current live appointment, or None."""
    raise NotImplementedError("Track A · P2")


def live_shipments_for_driver(conn: sqlite3.Connection, driver_id: str) -> list[ShipmentContext]:
    """Shipments not COMPLETED/CANCELLED for this driver (A18: there can be two)."""
    raise NotImplementedError("Track A · P2")


def latest_eta_update(conn: sqlite3.Connection, shipment_id: str) -> EtaUpdateView | None:
    """Newest eta_updates row by created_at. Do not use v_latest_eta (A07 misreports)."""
    raise NotImplementedError("Track A · P2")


def load_facility_snapshot(
    conn: sqlite3.Connection, facility_id: str, as_of: datetime
) -> FacilitySnapshot:
    """Docks, slot grid with ACTIVE claims, outages (dock_status_events) and rules at `as_of`.
    Do not build availability from v_slot_availability (A14)."""
    raise NotImplementedError("Track A · P2")
