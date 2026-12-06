"""Revised ETA as a range with a confidence level (decision 3, STATUS.md I2). Pure."""

from __future__ import annotations

from datetime import datetime, timedelta

from setuhaul.config import Settings
from setuhaul.contracts import (
    Confidence,
    DriverFacts,
    EtaEstimate,
    EtaSource,
    EtaUpdateView,
    ShipmentContext,
)

# A "HH:MM" that lands more than this far before now is taken to mean tomorrow (past midnight).
_ROLLOVER = timedelta(hours=3)


def anchor_hhmm(hhmm: str, now: datetime) -> datetime:
    """Local 24h "HH:MM" -> aware datetime on now's date (tomorrow if it is well in the past)."""
    try:
        h_s, m_s = hhmm.split(":")
        h, m = int(h_s), int(m_s)
    except ValueError:
        raise ValueError(f"expected HH:MM, got {hhmm!r}") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"expected HH:MM, got {hhmm!r}")
    dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if dt < now - _ROLLOVER:
        dt += timedelta(days=1)
    return dt


def _buffer(conf: Confidence, s: Settings) -> timedelta:
    minutes = {
        Confidence.HIGH: s.eta_buffer_high_min,
        Confidence.MEDIUM: s.eta_buffer_medium_min,
        Confidence.LOW: s.eta_buffer_low_min,
    }[conf]
    return timedelta(minutes=minutes)


def _confidence(f: DriverFacts) -> tuple[Confidence, str]:
    if f.delay_reason == "BREAKDOWN" and f.cause_resolved is not True:
        return Confidence.LOW, "breakdown not confirmed fixed: ask whether it is repaired"
    if f.vague_time:
        return Confidence.LOW, "vague time"
    if f.cause_resolved is True or f.delay_reason is None:
        return Confidence.HIGH, "exact time, cause resolved"
    return Confidence.MEDIUM, "exact time, cause unresolved"


def _from_message(
    ctx: ShipmentContext, f: DriverFacts, now: datetime, s: Settings
) -> EtaEstimate | None:
    if f.eta_window is not None:
        lo, hi = anchor_hhmm(f.eta_window[0], now), anchor_hhmm(f.eta_window[1], now)
        if hi < lo:
            lo, hi = hi, lo
        return EtaEstimate(
            shipment_id=ctx.shipment_id,
            earliest=lo,
            latest=hi,
            confidence=Confidence.LOW,
            source=EtaSource.MESSAGE,
            basis=f"driver gave a window {f.eta_window[0]}-{f.eta_window[1]}; plan on its end",
        )
    if f.eta_time is not None:
        t = anchor_hhmm(f.eta_time, now)
        conf, why = _confidence(f)
        return EtaEstimate(
            shipment_id=ctx.shipment_id,
            earliest=t,
            latest=t + _buffer(conf, s),
            confidence=conf,
            source=EtaSource.MESSAGE,
            basis=f"driver said {f.eta_time} ({why})",
        )
    if f.delay_minutes is not None:
        # "Late by one hour" is relative to the plan (the seed's ETA008 reads it the same way).
        t = ctx.original_eta + timedelta(minutes=f.delay_minutes)
        return EtaEstimate(
            shipment_id=ctx.shipment_id,
            earliest=t,
            latest=t + _buffer(Confidence.LOW, s),
            confidence=Confidence.LOW,
            source=EtaSource.MESSAGE,
            basis=f"driver said late by {f.delay_minutes} min, relative to the planned ETA",
        )
    return None


def _clamp(e: EtaEstimate, now: datetime, s: Settings) -> EtaEstimate:
    """An ETA already in the past without a gate-in is stale (A09): from now, LOW."""
    if e.latest >= now:
        return e
    return e.model_copy(
        update={
            "earliest": max(e.earliest, now),
            "latest": now + _buffer(Confidence.LOW, s),
            "confidence": Confidence.LOW,
            "basis": e.basis + "; that time has passed without a gate-in, so from now",
        }
    )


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
    if ctx.gate_in_ts is not None:
        arrived = max(ctx.gate_in_ts, now)
        return EtaEstimate(
            shipment_id=ctx.shipment_id,
            earliest=arrived,
            latest=arrived,
            confidence=Confidence.HIGH,
            source=EtaSource.GATE_IN,
            basis=f"gated in at {ctx.gate_in_ts:%H:%M}",
        )
    if facts is not None and (e := _from_message(ctx, facts, now, settings)) is not None:
        return _clamp(e, now, settings)
    if latest_update is not None:
        try:
            source = EtaSource(latest_update.source_type)
        except ValueError:
            source = EtaSource.DRIVER_DECLARED
        conf = latest_update.confidence
        return _clamp(
            EtaEstimate(
                shipment_id=ctx.shipment_id,
                earliest=latest_update.declared_eta,
                latest=latest_update.declared_eta + _buffer(conf, settings),
                confidence=conf,
                source=source,
                basis=f"{latest_update.eta_update_id}: {latest_update.declared_eta:%H:%M} ({conf})",
            ),
            now,
            settings,
        )
    planned = ctx.latest_eta or ctx.original_eta
    return _clamp(
        EtaEstimate(
            shipment_id=ctx.shipment_id,
            earliest=planned,
            latest=planned + _buffer(Confidence.MEDIUM, settings),
            confidence=Confidence.MEDIUM,
            source=EtaSource.ORIGINAL_PLAN,
            basis=f"plan ETA {planned:%H:%M}, nothing newer from the driver",
        ),
        now,
        settings,
    )


def backend_estimate(
    ctx: ShipmentContext,
    facts: DriverFacts | None,
    latest_update: EtaUpdateView | None,
    now: datetime,
    settings: Settings,
) -> EtaEstimate:
    """The ETA code searches from when the driver will not give a time (D27, question limit):
    the same order as `estimate_eta` (a time the driver did state, else the latest ETA update,
    else the plan), never earlier than now, and always LOW confidence with the LOW buffer."""
    e = estimate_eta(ctx, facts, latest_update, now, settings)
    if e.source is EtaSource.GATE_IN:
        return e
    earliest = max(e.earliest, now)
    return e.model_copy(
        update={
            "earliest": earliest,
            "latest": max(e.latest, earliest + _buffer(Confidence.LOW, settings)),
            "confidence": Confidence.LOW,
            "basis": e.basis + "; the driver gave no arrival time, so LOW",
        }
    )
