"""The only writer of claims, holds and bookings. Every call is one BEGIN IMMEDIATE transaction
that (1) expires due holds, (2) re-checks feasibility against fresh rows, (3) writes with the
partial unique indexes as the final guard. Idempotent by key. Track A owns it.

State model: docs/state-model.md §1-2."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from setuhaul import repo
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.contracts import (
    Confidence,
    ConfirmOutcome,
    ConfirmResult,
    EtaEstimate,
    EtaSource,
    HoldOutcome,
    HoldResult,
    Reason,
    ShipmentContext,
    SlotOption,
    Verdict,
)
from setuhaul.db import transaction
from setuhaul.domain import booking, holds
from setuhaul.domain.feasibility import APPROVAL_REASONS, evaluate_options
from setuhaul.log import get_logger

log = get_logger(__name__)

LOCK_RETRIES = 6
LOCK_BACKOFF_S = 0.02
_LIVE = ",".join(f"'{s}'" for s in sorted(booking.LIVE_APPOINTMENT_STATUSES))


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def _with_retry[T](fn: Callable[[], T]) -> T:
    """Retry `fn` when SQLite reports a lock/busy error (beyond busy_timeout). Nothing else."""
    for attempt in range(LOCK_RETRIES):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            msg = str(e).lower()
            if ("locked" not in msg and "busy" not in msg) or attempt == LOCK_RETRIES - 1:
                raise
            log.warning("sqlite lock, retrying", extra={"attempt": attempt + 1})
            time.sleep(LOCK_BACKOFF_S * 2**attempt)
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------- idempotency


def _idem_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT result_json FROM idempotency WHERE idem_key = ?", (key,)).fetchone()
    return None if row is None else row[0]


def _idem_put(conn: sqlite3.Connection, key: str, result_json: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO idempotency (idem_key, scope, result_json, created_at) "
        "VALUES (?, 'TOOL_CALL', ?, ?)",
        (key, result_json, _iso(now)),
    )


# --------------------------------------------------------------------------- internals


def _expire_due(conn: sqlite3.Connection, now: datetime) -> int:
    due = [
        r[0]
        for r in conn.execute(
            "SELECT hold_id FROM holds WHERE hold_status = 'ACTIVE' "
            "AND julianday(expires_at) <= julianday(?)",
            (_iso(now),),
        )
    ]
    for hold_id in due:
        conn.execute(
            "UPDATE holds SET hold_status = 'EXPIRED', updated_at = ? WHERE hold_id = ?",
            (_iso(now), hold_id),
        )
        conn.execute(
            "UPDATE slot_claims SET claim_status = 'EXPIRED', updated_at = ? "
            "WHERE hold_id = ? AND claim_status = 'ACTIVE' AND claim_kind = 'HOLD'",
            (_iso(now), hold_id),
        )
    return len(due)


def _release(conn: sqlite3.Connection, hold_id: str, now: datetime) -> bool:
    cur = conn.execute(
        "UPDATE holds SET hold_status = 'RELEASED', updated_at = ? "
        "WHERE hold_id = ? AND hold_status = 'ACTIVE'",
        (_iso(now), hold_id),
    )
    conn.execute(
        "UPDATE slot_claims SET claim_status = 'RELEASED', updated_at = ? "
        "WHERE hold_id = ? AND claim_status = 'ACTIVE' AND claim_kind = 'HOLD'",
        (_iso(now), hold_id),
    )
    return cur.rowcount > 0


def _recheck(
    conn: sqlite3.Connection,
    ctx: ShipmentContext,
    first_slot_id: str,
    arrival: datetime,
    now: datetime,
    settings: Settings,
) -> SlotOption | None:
    """Feasibility of the same start slot against fresh rows, inside the caller's transaction.
    `arrival` is the gate time the option was planned on; the shipment's own claims are free."""
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
    first = next((s for s in snap.slots if s.slot_id == first_slot_id), None)
    if first is None:
        return None
    snap = snap.model_copy(
        update={"slots": tuple(s for s in snap.slots if s.dock_id == first.dock_id)}
    )
    eta = EtaEstimate(
        shipment_id=ctx.shipment_id,
        earliest=arrival,
        latest=arrival,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="re-check at commit",
    )
    return next(
        (
            o
            for o in evaluate_options(ctx, eta, snap, now, settings)
            if o.slot_ids[0] == first_slot_id
        ),
        None,
    )


def _claimed_by_other(
    conn: sqlite3.Connection, slot_ids: tuple[str, ...], shipment_id: str
) -> bool:
    marks = ",".join("?" * len(slot_ids))
    row = conn.execute(
        f"SELECT 1 FROM slot_claims WHERE claim_status = 'ACTIVE' AND slot_id IN ({marks}) "
        "AND shipment_id <> ? LIMIT 1",
        (*slot_ids, shipment_id),
    ).fetchone()
    return row is not None


def _own_booked_slots(conn: sqlite3.Connection, shipment_id: str) -> set[str]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT slot_id FROM slot_claims WHERE shipment_id = ? AND claim_status = 'ACTIVE' "
            "AND claim_kind = 'BOOKING'",
            (shipment_id,),
        )
    }


def _movable(ctx: ShipmentContext) -> bool:
    cur = ctx.current_appointment
    return cur is None or booking.can_be_replaced_by_chat(cur.status)


def _bookable(option: SlotOption, approved: frozenset[Reason] | None) -> bool:
    """FEASIBLE, or (D26) NEEDS_APPROVAL where a person approved every one of code's reasons and
    each is a reason a person may approve (APPROVAL_REASONS). Nothing else, whatever is approved."""
    if option.verdict is Verdict.FEASIBLE:
        return True
    if approved is None or option.verdict is not Verdict.NEEDS_APPROVAL or not option.reasons:
        return False
    return all(r in APPROVAL_REASONS and r in approved for r in option.reasons)


def _approved_text(approved: frozenset[Reason] | None) -> str | None:
    return None if approved is None else ",".join(sorted(r.value for r in approved))


def _approved_parse(text: str | None) -> frozenset[Reason] | None:
    if text is None:
        return None
    return frozenset(Reason(x) for x in text.split(",") if x)


# --------------------------------------------------------------------------- hold


def _hold(
    conn: sqlite3.Connection,
    option: SlotOption,
    key: str,
    thread_id: str | None,
    now: datetime,
    settings: Settings,
    approved: frozenset[Reason] | None = None,
) -> HoldResult:
    ctx = repo.load_shipment_context(conn, option.shipment_id)
    if ctx is None or not _movable(ctx):
        return HoldResult(outcome=HoldOutcome.NO_LONGER_FEASIBLE, option=option)

    fresh = _recheck(conn, ctx, option.slot_ids[0], option.report_by, now, settings)
    if fresh is None:
        return HoldResult(outcome=HoldOutcome.NO_LONGER_FEASIBLE, option=option)

    existing = conn.execute(
        "SELECT * FROM holds WHERE shipment_id = ? AND hold_status = 'ACTIVE'", (ctx.shipment_id,)
    ).fetchone()
    if existing is not None and existing["first_slot_id"] == fresh.slot_ids[0]:
        # A20: the same choice again (a resent message under a new id) keeps the same hold.
        return HoldResult(
            outcome=HoldOutcome.HELD,
            hold_id=existing["hold_id"],
            option=fresh,
            expires_at=repo.ts(existing["expires_at"]),
        )

    if not _bookable(fresh, approved):
        taken = _claimed_by_other(conn, fresh.slot_ids, ctx.shipment_id)
        return HoldResult(
            outcome=HoldOutcome.TAKEN_BY_OTHER if taken else HoldOutcome.NO_LONGER_FEASIBLE,
            option=fresh,
            reasons=fresh.reasons,
        )

    hold_id = _new_id("HLD")
    expires = holds.expires_at(now, settings.hold_ttl_seconds)
    own_booked = _own_booked_slots(conn, ctx.shipment_id)
    conn.execute("SAVEPOINT hold_write")
    try:
        if existing is not None:
            _release(conn, existing["hold_id"], now)
        conn.execute(
            "INSERT INTO holds (hold_id, shipment_id, thread_id, dock_id, first_slot_id, "
            "unload_start_ts, unload_end_ts, hold_status, expires_at, idempotency_key, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,'ACTIVE',?,?,?,?)",
            (
                hold_id,
                ctx.shipment_id,
                thread_id,
                fresh.dock_id,
                fresh.slot_ids[0],
                _iso(fresh.unload_start),
                _iso(fresh.unload_end),
                _iso(expires),
                key,
                _iso(now),
                _iso(now),
            ),
        )
        if approved is not None:  # D26: the approval this hold was taken under (migration 004)
            conn.execute(
                "UPDATE holds SET approved_reasons = ? WHERE hold_id = ?",
                (_approved_text(approved), hold_id),
            )
        for seq, slot_id in enumerate(fresh.slot_ids):
            if slot_id in own_booked:
                continue  # already protected by this shipment's own booking claim
            conn.execute(
                "INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, "
                "claim_status, hold_id, seq, created_at, updated_at) "
                "VALUES (?, ?, ?, 'HOLD', 'ACTIVE', ?, ?, ?, ?)",
                (_new_id("CLM"), slot_id, ctx.shipment_id, hold_id, seq, _iso(now), _iso(now)),
            )
    except sqlite3.IntegrityError:
        # The partial unique index caught a claim the re-check did not see: never two promises.
        conn.execute("ROLLBACK TO hold_write")
        conn.execute("RELEASE hold_write")
        return HoldResult(
            outcome=HoldOutcome.TAKEN_BY_OTHER, option=fresh, reasons=(Reason.SLOT_TAKEN,)
        )
    conn.execute("RELEASE hold_write")
    return HoldResult(outcome=HoldOutcome.HELD, hold_id=hold_id, option=fresh, expires_at=expires)


def hold_option(
    conn: sqlite3.Connection,
    option: SlotOption,
    *,
    key: str,
    thread_id: str | None,
    clock: Clock,
    settings: Settings,
    approved_reasons: frozenset[Reason] | None = None,
) -> HoldResult:
    """Claim every slot in option.slot_ids for settings.hold_ttl_seconds. Releases the shipment's
    previous ACTIVE hold in the same transaction (a driver switching choice).

    `approved_reasons` (D26, a person on /cases): a NEEDS_APPROVAL option may be held only if the
    fresh re-check gives NEEDS_APPROVAL and every one of its reasons is an approval reason and is
    approved here. None (every caller but /cases) keeps the FEASIBLE-only rule."""
    idem = f"hold_option:{key}"

    def run() -> HoldResult:
        with transaction(conn):
            stored = _idem_get(conn, idem)
            if stored is not None:
                return HoldResult.model_validate_json(stored)
            now = clock.now()
            _expire_due(conn, now)
            result = _hold(conn, option, key, thread_id, now, settings, approved_reasons)
            _idem_put(conn, idem, result.model_dump_json(), now)
            return result

    return _with_retry(run)


# --------------------------------------------------------------------------- confirm


def _confirm(
    conn: sqlite3.Connection,
    hold_id: str,
    now: datetime,
    settings: Settings,
    approved: frozenset[Reason] | None = None,
    source: str = "DRIVER_CHAT",
    replaced_by: str = "driver chat booking",
    replaced_note: str | None = None,
) -> ConfirmResult:
    h = conn.execute("SELECT * FROM holds WHERE hold_id = ?", (hold_id,)).fetchone()
    if h is None:
        return ConfirmResult(outcome=ConfirmOutcome.NOT_FOUND)
    if h["hold_status"] == "EXPIRED":
        return ConfirmResult(outcome=ConfirmOutcome.EXPIRED)
    if h["hold_status"] != "ACTIVE":
        return ConfirmResult(outcome=ConfirmOutcome.NOT_FOUND)

    ctx = repo.load_shipment_context(conn, h["shipment_id"])
    if ctx is None or not _movable(ctx):
        _release(conn, hold_id, now)
        return ConfirmResult(outcome=ConfirmOutcome.NO_LONGER_FEASIBLE)

    arrival = repo.ts(h["unload_start_ts"]) - timedelta(minutes=settings.gate_to_dock_min)
    fresh = _recheck(conn, ctx, h["first_slot_id"], arrival, now, settings)
    held = {
        r[0]
        for r in conn.execute(
            "SELECT slot_id FROM slot_claims WHERE hold_id = ? AND claim_status = 'ACTIVE'",
            (hold_id,),
        )
    } | _own_booked_slots(conn, ctx.shipment_id)
    # D26: an approval counts only if it was given both when the hold was taken and now.
    stored = _approved_parse(h["approved_reasons"])
    approval = approved & stored if approved is not None and stored is not None else None
    if fresh is None or not _bookable(fresh, approval) or not set(fresh.slot_ids) <= held:
        # Rule 3: the option changed since it was shown. Free the dead hold.
        _release(conn, hold_id, now)
        return ConfirmResult(
            outcome=ConfirmOutcome.NO_LONGER_FEASIBLE,
            option=fresh,
            reasons=fresh.reasons if fresh is not None else (),
        )

    appointment_id = _new_id("APT")
    old = ctx.current_appointment
    conn.execute("SAVEPOINT confirm_write")
    try:
        if old is not None:
            conn.execute(
                "UPDATE appointments SET appointment_status = 'CANCELLED', is_current = 0, "
                "cancelled_at = ?, cancellation_reason = ?, updated_at = ? "
                "WHERE appointment_id = ?",
                (
                    _iso(now),
                    f"Replaced by {replaced_by} {appointment_id}"
                    + (f" ({replaced_note})" if replaced_note else ""),
                    _iso(now),
                    old.appointment_id,
                ),
            )
            conn.execute(
                "UPDATE slot_claims SET claim_status = 'CANCELLED', updated_at = ? "
                "WHERE appointment_id = ? AND claim_status = 'ACTIVE'",
                (_iso(now), old.appointment_id),
            )
        conn.execute(
            "INSERT INTO appointments (appointment_id, shipment_id, slot_id, appointment_status, "
            "booking_source, is_current, booked_at, confirmed_at, replaced_appointment_id, "
            "updated_at) VALUES (?, ?, ?, 'CONFIRMED', ?, 1, ?, ?, ?, ?)",
            (
                appointment_id,
                ctx.shipment_id,
                fresh.slot_ids[0],
                source,
                _iso(now),
                _iso(now),
                old.appointment_id if old else None,
                _iso(now),
            ),
        )
        conn.execute(
            "UPDATE slot_claims SET claim_kind = 'BOOKING', appointment_id = ?, updated_at = ? "
            "WHERE hold_id = ? AND claim_status = 'ACTIVE'",
            (appointment_id, _iso(now), hold_id),
        )
        covered = {
            r[0]
            for r in conn.execute(
                "SELECT slot_id FROM slot_claims "
                "WHERE appointment_id = ? AND claim_status = 'ACTIVE'",
                (appointment_id,),
            )
        }
        for seq, slot_id in enumerate(fresh.slot_ids):
            if slot_id not in covered:  # was protected by the old booking's own claim
                conn.execute(
                    "INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, "
                    "claim_status, appointment_id, seq, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'BOOKING', 'ACTIVE', ?, ?, ?, ?)",
                    (
                        _new_id("CLM"),
                        slot_id,
                        ctx.shipment_id,
                        appointment_id,
                        seq,
                        _iso(now),
                        _iso(now),
                    ),
                )
        conn.execute(
            "UPDATE holds SET hold_status = 'CONFIRMED', updated_at = ? WHERE hold_id = ?",
            (_iso(now), hold_id),
        )
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK TO confirm_write")
        conn.execute("RELEASE confirm_write")
        _release(conn, hold_id, now)
        return ConfirmResult(
            outcome=ConfirmOutcome.NO_LONGER_FEASIBLE, option=fresh, reasons=(Reason.SLOT_TAKEN,)
        )
    conn.execute("RELEASE confirm_write")
    return ConfirmResult(
        outcome=ConfirmOutcome.CONFIRMED,
        appointment_id=appointment_id,
        replaced_appointment_id=old.appointment_id if old else None,
        option=fresh,
    )


def confirm_hold(
    conn: sqlite3.Connection,
    hold_id: str,
    *,
    key: str,
    clock: Clock,
    settings: Settings,
    approved_reasons: frozenset[Reason] | None = None,
    source: str = "DRIVER_CHAT",
    replaced_by: str = "driver chat booking",
    replaced_note: str | None = None,
) -> ConfirmResult:
    """Re-check, then write the appointment (DRIVER_CHAT, CONFIRMED), turn HOLD claims into
    BOOKING claims, and cancel + unclaim the shipment's previous appointment, atomically.

    D26 (/cases): `approved_reasons` must repeat the approval the hold was taken under (both are
    required, re-checked against fresh rows here); `source` is the appointment's booking_source
    (MANUAL_OVERRIDE for a coordinator) and the old appointment's cancellation reason reads
    "Replaced by {replaced_by} {new id} ({replaced_note})". Defaults leave the driver flow as is."""
    idem = f"confirm_hold:{key}"

    def run() -> ConfirmResult:
        with transaction(conn):
            stored = _idem_get(conn, idem)
            if stored is not None:
                return ConfirmResult.model_validate_json(stored)
            now = clock.now()
            _expire_due(conn, now)
            result = _confirm(
                conn,
                hold_id,
                now,
                settings,
                approved_reasons,
                source,
                replaced_by,
                replaced_note,
            )
            _idem_put(conn, idem, result.model_dump_json(), now)
            return result

    return _with_retry(run)


# --------------------------------------------------------------------------- release / expire


def release_hold(conn: sqlite3.Connection, hold_id: str, *, key: str, clock: Clock) -> bool:
    idem = f"release_hold:{key}"

    def run() -> bool:
        with transaction(conn):
            stored = _idem_get(conn, idem)
            if stored is not None:
                return bool(json.loads(stored))
            now = clock.now()
            _expire_due(conn, now)
            changed = _release(conn, hold_id, now)
            _idem_put(conn, idem, json.dumps(changed), now)
            return changed

    return _with_retry(run)


def expire_due_holds(conn: sqlite3.Connection, clock: Clock) -> int:
    """Lazy expiry, also called at the start of hold_option/confirm_hold. Returns rows expired."""

    def run() -> int:
        with transaction(conn):
            return _expire_due(conn, clock.now())

    return _with_retry(run)


# --------------------------------------------------------------------------- invariants


def integrity_violations(conn: sqlite3.Connection) -> list[str]:
    """Every way the capacity state could promise one slot twice, as readable strings.
    Empty means the invariants hold (decision 13). Used by tests, `make integrity` and eval."""
    checks = {
        "slot with more than one ACTIVE claim": (
            "SELECT slot_id FROM slot_claims WHERE claim_status = 'ACTIVE' "
            "GROUP BY slot_id HAVING COUNT(*) > 1"
        ),
        "ACTIVE booking claim without a live appointment": (
            "SELECT c.claim_id || ' ' || COALESCE(c.appointment_id, '?') FROM slot_claims c "
            "LEFT JOIN appointments a ON a.appointment_id = c.appointment_id "
            "WHERE c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING' "
            f"AND (a.appointment_id IS NULL OR a.appointment_status NOT IN ({_LIVE}))"
        ),
        "live appointment whose slot it does not claim": (
            f"SELECT a.appointment_id FROM appointments a WHERE a.appointment_status IN ({_LIVE}) "
            "AND NOT EXISTS (SELECT 1 FROM slot_claims c WHERE c.appointment_id = a.appointment_id "
            "AND c.slot_id = a.slot_id AND c.claim_status = 'ACTIVE')"
        ),
        "slot with more than one live appointment": (
            f"SELECT slot_id FROM appointments WHERE appointment_status IN ({_LIVE}) "
            "GROUP BY slot_id HAVING COUNT(*) > 1"
        ),
        "shipment with more than one current live appointment": (
            f"SELECT shipment_id FROM appointments WHERE is_current = 1 "
            f"AND appointment_status IN ({_LIVE}) GROUP BY shipment_id HAVING COUNT(*) > 1"
        ),
        "shipment with more than one ACTIVE hold": (
            "SELECT shipment_id FROM holds WHERE hold_status = 'ACTIVE' "
            "GROUP BY shipment_id HAVING COUNT(*) > 1"
        ),
        "ACTIVE hold claim whose hold is not ACTIVE": (
            "SELECT c.claim_id FROM slot_claims c JOIN holds h ON h.hold_id = c.hold_id "
            "WHERE c.claim_status = 'ACTIVE' AND c.claim_kind = 'HOLD' "
            "AND h.hold_status <> 'ACTIVE'"
        ),
    }
    out: list[str] = []
    for label, sql in checks.items():
        out.extend(f"{label}: {r[0]}" for r in conn.execute(sql))
    return out
