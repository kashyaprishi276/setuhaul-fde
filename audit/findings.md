# Data audit: findings

Deliverable 1 of the SetuHaul driver exception service. Every finding below comes with a
read-only query in this folder that proves it. Run `make audit` to regenerate the results in
`audit/out/`; `make test` checks that each query still returns exactly the rows listed here.

The snapshot is the seed database for 4 August 2026 (Asia/Kolkata). Where a finding depends on
"now", it is judged at **10:15**, the end of the main burst of activity (see
[Snapshot time](#snapshot-time)).

## Top 5 findings

Ranked by operational risk: what could go wrong for a driver, a dock or a customer first.

1. **When nothing can be done, nobody is told.** The one evening case where a refrigerated
   truck had no usable dock was "escalated" by email to an address that does not exist. The
   email failed. Jaipur, where the truck was headed, has no night or after-hours contact on file
   at all; the only night-shift post on file (Gurugram) is vacant. The record still says
   *escalated*, so it looks handled. A driver carrying chilled dairy has no answer and no human
   owner. ([A22](A22_escalation_undeliverable.sql), [A30](A30_no_after_hours_owner.sql), ladder L6)
2. **Trucks are booked onto docks that cannot take them.** Two loads are booked on docks rated
   for less than the load weighs. One of them is the slot the previous chat assistant offered
   and asked the warehouse to confirm. A third truck is still booked on dock D3 for 09:00,
   although D3 broke down at 09:15 and that hour was never blocked. The facility rules alone
   would not have caught the weight problem. ([A15](A15_dock_weight_exceeded.sql),
   [A10](A10_open_slot_in_dock_outage.sql), [A16](A16_compat_rules_incomplete.sql))
3. **"One slot, one truck" was already broken once.** Dock D1 at 10:00 was confirmed to two
   different trucks for almost three days before one booking was cancelled. The database rule
   that should prevent this exists today, but the history shows it was either not in force or
   bypassed, so past records cannot prove the dock was never double-booked.
   ([A26](A26_historic_slot_double_booking.sql))
4. **The schedule promises time that trucks can no longer use, while other trucks have none.**
   At 10:15, nine confirmed or pending bookings cannot be finished inside their window: the
   truck is late, or is already waiting in the yard after its slot has passed. Three trucks
   still on the road have no booking at all, and a confirmation request for another truck was
   never actually sent. Meanwhile five delayed trucks are all chasing the same two noon slots.
   ([A27](A27_live_appointment_unmakeable.sql), [A24](A24_live_shipment_lost_its_slot.sql),
   [A23](A23_pending_confirmation_unanswered.sql), ladder L4)
5. **A message does not always say which delivery it is about, and repeats look new.** Four
   drivers have two deliveries today, and one wrote "I will be late by 45 minutes" without saying
   which. A repeated message arrived with a new message number and opened a second, parallel
   conversation. Some drivers and trucks appear on two trips at the same time.
   ([A18](A18_driver_multiple_active_shipments.sql), [A19](A19_thread_without_shipment.sql),
   [A20](A20_duplicate_via_new_thread.sql), [A05](A05_driver_vehicle_overlap.sql))

## How to read the table

- **Severity**: *blocks booking* means no correct booking is possible until the issue is
  handled; *wrong promise* means the driver or warehouse could be told something untrue;
  *unsafe failure* means a failure goes unnoticed and leaves nobody responsible; *cosmetic*
  means the data is untidy but does not change an outcome on its own.
- **Impact**: *handle in code* means our service must work around it; *flag to client* means
  only SetuHaul can fix or explain it; *seed artifact* means it most likely comes from how the
  sample data was generated, not from operations.
- **Basis**: *fact* means the query proves the claim directly; *interpretation* means the
  claim also needs a judgement, which is stated in one line.
- **Decisions** refer to the 13 decisions in the brief (p. 8).

Totals: 30 findings. Severity: 3 blocks booking, 2 unsafe failure, 18 wrong promise, 7 cosmetic.
Impact: 21 handle in code, 8 flag to client, 1 seed artifact. Basis: 19 fact, 11 interpretation.

## Findings

| ID | Issue | Evidence | Rows | Severity | Impact | Basis | Decisions |
|---|---|---|---|---|---|---|---|
| A01 | No single snapshot time: 11 events lie after the main 04:00-10:15 cluster | [A01_snapshot_time_clusters.sql](A01_snapshot_time_clusters.sql) | 11 | wrong promise | handle in code: "now" must come from an injected clock per scenario, never from MAX(ts) in the data. | interpretation: only observed events dated 4 Aug (the snapshot date in the brief) count, not plans, slots or ETAs; a gap of more than 60 minutes starts a new cluster; the largest is the main one. | 3, 5, 9 |
| A02 | Facility hours and rule values are bare HH:MM or bare dates, not timestamps | [A02_timestamp_formats.sql](A02_timestamp_formats.sql) | 11 | cosmetic | handle in code: combine HH:MM values with the slot date and facilities.timezone before comparing. | fact | 4 |
| A03 | Appointments booked before their slot and shipment were created | [A03_booked_before_created.sql](A03_booked_before_created.sql) | 12 | cosmetic | seed artifact: created_at looks like a bulk-load time stamped on every slot and shipment, not a real creation time. | fact | 6, 13 |
| A04 | Blocked slots carry no time of blocking; their timestamp predates the dock event | [A04_block_predates_event.sql](A04_block_predates_event.sql) | 7 | cosmetic | flag to client: the scheduler should record when and why a slot is blocked; we cannot derive it. | fact | 5, 9 |
| A05 | Same driver or truck committed to two trips at the same time | [A05_driver_vehicle_overlap.sql](A05_driver_vehicle_overlap.sql) | 4 | wrong promise | flag to client: the source systems disagree about where a truck physically is; only the carrier or planner can say which record is wrong. | interpretation: a shipment occupies its driver and truck from departure (actual, else planned) until gate-out, or until effective ETA + expected unload if it has not gated out. | 2, 4 |
| A06 | Driver ETAs recorded with no driver message on or before them | [A06_eta_unsourced.sql](A06_eta_unsourced.sql) | 6 | cosmetic | flag to client: the ETAs may come from phone calls or another channel; the client must say which. | interpretation: no chat message is taken as "no traceable source"; a phone call would also explain it. | 3 |
| A07 | v_latest_eta mislabels changed ETAs as ORIGINAL_PLAN and ignores gate-in | [A07_latest_eta_view_misreports.sql](A07_latest_eta_view_misreports.sql) | 5 | wrong promise | handle in code: derive the effective ETA ourselves (gate-in first, then the latest dated source). | fact | 3 |
| A08 | Guessed or range ETAs stored as exact latest ETAs | [A08_eta_inferred_as_fact.sql](A08_eta_inferred_as_fact.sql) | 2 | wrong promise | handle in code: keep confidence and range with the ETA and ask before acting on a LOW one. | fact | 1, 3 |
| A09 | ETA or planned departure already lapsed at 10:15 with nothing newer | [A09_stale_eta.sql](A09_stale_eta.sql) | 3 | wrong promise | handle in code: an ETA in the past with no gate-in must be treated as unknown, not as on time. | interpretation: "stale" is judged at 10:15, the end of the main event cluster (A01). | 3 |
| A10 | Open slot with a confirmed booking on a broken dock (D3, 09:15-10:00 unblocked) | [A10_open_slot_in_dock_outage.sql](A10_open_slot_in_dock_outage.sql) | 1 | blocks booking | handle in code: availability must subtract dock outage events, not only BLOCKED slots. | fact | 4, 5 |
| A11 | Capacity reduction not modelled; truck still unloading into the next booked slot | [A11_capacity_reduction_unmodelled.sql](A11_capacity_reduction_unmodelled.sql) | 2 | wrong promise | flag to client: the client must say what a capacity reduction means (fewer slots? longer ones?). | fact | 4, 5, 8 |
| A12 | D3 still ACTIVE in docks during its breakdown | [A12_dock_status_stale.sql](A12_dock_status_stale.sql) | 1 | wrong promise | handle in code: compute dock availability from dock_status_events for the requested time. | interpretation: judged at 10:15 (A01); at any time between 09:16 and 13:00 the result is the same. | 4 |
| A13 | Unload time longer than the booked slot | [A13_unload_exceeds_slot.sql](A13_unload_exceeds_slot.sql) | 4 | wrong promise | handle in code: feasibility must check arrival + unload time against the slot end. | fact | 4 |
| A14 | v_slot_availability shows past, started and no-show slots as AVAILABLE | [A14_view_shows_unusable_as_available.sql](A14_view_shows_unusable_as_available.sql) | 17 | wrong promise | handle in code: do not build offers from v_slot_availability; add time and dock-state checks. | interpretation: "ended" and "already started" are judged at 10:15 (A01). | 5 |
| A15 | Load heavier than the dock's limit, including the agent-proposed APT1014A | [A15_dock_weight_exceeded.sql](A15_dock_weight_exceeded.sql) | 2 | blocks booking | handle in code: dock weight limit is a hard feasibility rule checked before any offer. | fact | 4 |
| A16 | Facility rules are an incomplete statement of dock compatibility | [A16_compat_rules_incomplete.sql](A16_compat_rules_incomplete.sql) | 4 | wrong promise | handle in code: derive compatibility from dock attributes (type, reefer, weight) and treat facility rules as extra constraints, never as the full list. | fact | 4 |
| A17 | Open slots start at or run past the 21:00 last-start rule | [A17_last_start_rule_vs_slots.sql](A17_last_start_rule_vs_slots.sql) | 5 | wrong promise | handle in code: apply RULE005 to the expected start time (max of slot start and arrival), and route any later start to manual approval. | interpretation: "after 21:00" is read as a start strictly later than 21:00 local; a slot is at risk when any part of it lies after 21:00. | 4, 12 |
| A18 | Four drivers each have two live shipments | [A18_driver_multiple_active_shipments.sql](A18_driver_multiple_active_shipments.sql) | 4 | wrong promise | handle in code: when a driver has more than one live shipment, ask which one before acting. | fact | 2 |
| A19 | Thread linked to no shipment; driver's records contradict the message | [A19_thread_without_shipment.sql](A19_thread_without_shipment.sql) | 1 | blocks booking | handle in code: resolve the shipment from backend facts first, then ask only what remains open. | fact | 1, 2 |
| A20 | Retry arrived with a new channel id and opened a second open thread | [A20_duplicate_via_new_thread.sql](A20_duplicate_via_new_thread.sql) | 1 | wrong promise | handle in code: idempotency must key on sender + content + time window, not only the channel id. | fact | 9 |
| A21 | Message IDs are not in time order across threads | [A21_message_ids_not_chronological.sql](A21_message_ids_not_chronological.sql) | 5 | cosmetic | handle in code: order by message_ts with the id only as a tie-breaker. | fact | 9 |
| A22 | Escalation FAILED to an unknown address; the only night contact is vacant | [A22_escalation_undeliverable.sql](A22_escalation_undeliverable.sql) | 2 | unsafe failure | flag to client: the client must name a reachable after-hours owner per facility; code can only detect the failure and retry or fall back. | fact | 10, 12 |
| A23 | Pending requests hold slots with no expiry; one was never sent | [A23_pending_confirmation_unanswered.sql](A23_pending_confirmation_unanswered.sql) | 2 | wrong promise | handle in code: holds need an explicit TTL and a release path; a request is not a booking. | fact | 5, 6 |
| A24 | Shipments still coming have no live appointment | [A24_live_shipment_lost_its_slot.sql](A24_live_shipment_lost_its_slot.sql) | 3 | wrong promise | handle in code: cancelling a slot for a shipment that is still coming must start a rebooking or an escalation, never end silently. | fact | 6, 9 |
| A25 | Replacement appointments have no link and no predecessor | [A25_broken_replacement_chain.sql](A25_broken_replacement_chain.sql) | 5 | cosmetic | flag to client: only the scheduler's history can say what these appointments replaced. | interpretation: the "A" suffix is read as "replacement"; the schema documents no ID convention. | 6, 9 |
| A26 | One slot held by two confirmed bookings for almost three days | [A26_historic_slot_double_booking.sql](A26_historic_slot_double_booking.sql) | 1 | wrong promise | flag to client: the client's scheduler produced or allowed this; only they can say how. | interpretation: an appointment is taken as live from confirmed_at (else booked_at) until cancelled_at; there is no status history to confirm what happened in between. | 13 |
| A27 | Live appointments the truck can no longer complete inside the slot | [A27_live_appointment_unmakeable.sql](A27_live_appointment_unmakeable.sql) | 9 | wrong promise | handle in code: re-check every shown or held option against arrival + unload at commit time. | interpretation: judged at 10:15 (A01) using effective ETAs; APT1015A's ETA (18:30) is from the later 16:24 cluster. | 4, 9 |
| A28 | Status fields that contradict the underlying records | [A28_status_contradictions.sql](A28_status_contradictions.sql) | 4 | wrong promise | handle in code: derive waiting states from the underlying records instead of trusting the field. | interpretation: status meanings are inferred from their names and sibling rows; CHK1003 is judged at 10:15 (A01). | 6 |
| A29 | Live shipment that has never had an appointment | [A29_shipment_without_appointment.sql](A29_shipment_without_appointment.sql) | 1 | cosmetic | handle in code: treat "no appointment yet" as a normal state with its own path. | fact | 2 |
| A30 | No after-hours owner on file at Jaipur: no active night, after-hours or on-call contact | [A30_no_after_hours_owner.sql](A30_no_after_hours_owner.sql) | 1 | unsafe failure | flag to client: the client must name an after-hours owner for Jaipur; until then code can only route evening no-slot cases to a fallback contact and keep the record open. | fact | 10, 12 |

## Snapshot time

The seed has no "as of" field; only the SQL header gives the date. Taking every observed event
dated 4 August (bookings, messages, check-ins, departures, dock events; not plans, slots or
ETAs) and splitting wherever two consecutive events are more than 60 minutes apart gives
([A01](A01_snapshot_time_clusters.sql)):

| Cluster | Window | Events | What is in it |
|---|---|---|---|
| main | 04:00-10:15 | 131 | almost everything; last event THR012 closed at 10:15 |
| +1 | 12:20-12:35 | 3 | SHP1015 departs; APT1018 marked NO_SHOW (12:00 slot + 30 min grace) |
| +2 | 16:24-16:30 | 8 | the THR005 reefer case (L6) |

No single time is consistent with all rows. At 10:15, 11 events (in 10 rows) lie in the future; at 16:30
most of the yard is frozen in the morning (SHP1003 still waiting for a 09:00 slot, SHP1002
unloading since 08:08). The audit therefore judges staleness at 10:15 and walks L6 at 16:30.
`SNAPSHOT_TS` in `src/setuhaul/clock.py` is left unchanged, with a pointer to this section,
until the scenario clock is registered as a decision.

## What the two partial unique indexes do not prevent

The database enforces two rules: one live appointment per slot
(`ux_active_appointment_per_slot`) and one *current* live appointment per shipment
(`ux_current_active_appointment_per_shipment`), where live means PENDING_CONFIRMATION,
CONFIRMED or IN_PROGRESS. `tests/integration/test_index_gaps.py` shows on a throwaway working
copy that SQLite accepts each of the following, and that the matching clean check then catches
it.

| # | Not prevented | Seen in this data | Proof on a working copy |
|---|---|---|---|
| 1 | Two different slots on one dock that overlap in time (only identical start/end is unique) | no ([C01](C01_slot_overlap_same_dock.sql)) | `test_gap1_overlapping_slot_on_same_dock` |
| 2 | A booking on a BLOCKED or CLOSED slot, or on a dock under an outage | outage: yes ([A10](A10_open_slot_in_dock_outage.sql)); blocked: no ([C06](C06_live_appointment_on_unavailable_slot.sql)) | `test_gap2_booking_on_blocked_slot` |
| 3 | A booking on an incompatible dock (type, refrigeration, weight) | weight: yes ([A15](A15_dock_weight_exceeded.sql)); type: no ([C13](C13_live_appointment_dock_type.sql)) | `test_gap3_booking_on_incompatible_dock` |
| 4 | A second live appointment for a shipment marked `is_current = 0` | no ([C07](C07_live_appointment_not_current.sql)) | `test_gap4_second_live_appointment_with_is_current_0` |
| 5 | A booking at a facility other than the shipment's destination | no ([C03](C03_appointment_at_destination.sql)) | `test_gap5_cross_facility_booking` |
| 6 | One driver or truck in two overlapping slots | trips: yes ([A05](A05_driver_vehicle_overlap.sql)) | `test_gap6_same_driver_in_two_simultaneous_slots` |
| 7 | A pending request holding a slot forever (no hold state, expiry or TTL) | yes ([A23](A23_pending_confirmation_unanswered.sql)) | `test_gap7_pending_never_expires` |
| 8 | Booking a slot that has passed or cannot be finished in time (no notion of time) | yes ([A14](A14_view_shows_unusable_as_available.sql), [A27](A27_live_appointment_unmakeable.sql)) | none needed: the indexes have no time column |
| 9 | Past double-booking: the indexes check current rows only and keep no history | yes ([A26](A26_historic_slot_double_booking.sql)) | none possible: there is no status history |

The positive controls `test_index_blocks_second_live_booking_on_same_slot` and
`test_index_blocks_second_current_live_booking_for_shipment` show what the indexes do stop.

## Checked and clean

Each of these returns no rows today. The index-gap tests show that the ones tied to a gap do
return rows once a bad record is added.

| Check | What it confirms |
|---|---|
| [C01](C01_slot_overlap_same_dock.sql) | No two slots on one dock overlap |
| [C02](C02_slot_facility_matches_dock.sql) | Every slot's facility matches its dock's facility |
| [C03](C03_appointment_at_destination.sql) | Every appointment is at the shipment's destination |
| [C04](C04_carrier_consistency.sql) | Shipment, driver and vehicle belong to the same carrier |
| [C05](C05_load_fits_vehicle.sql) | Every load fits its vehicle (weight, refrigeration, type) |
| [C06](C06_live_appointment_on_unavailable_slot.sql) | No live appointment sits on a BLOCKED or CLOSED slot |
| [C07](C07_live_appointment_not_current.sql) | `is_current` agrees with the appointment status |
| [C08](C08_unique_indexes_hold.sql) | Both unique rules hold in today's rows |
| [C09](C09_slots_within_opening_hours.sql) | Every slot lies within facility opening hours |
| [C10](C10_no_orphan_references.sql) | No reference points at a missing row |
| [C11](C11_identity_links_agree.sql) | Threads, exceptions, ETAs and messages name the shipment's own driver |
| [C12](C12_thread_message_order.sql) | Within a thread, message IDs follow time |
| [C13](C13_live_appointment_dock_type.sql) | Live appointments are on the right dock type and refrigeration |

## Ladder walk

One query per level of the brief's ladder (p. 7), in `audit/ladder/`. Each returns
`(level, seed_id, fact, value)` rows for the listed seed IDs. "Candidate" slots in these files
are open, unbooked, dock-compatible and not under an outage: a starting list, not a feasibility
decision.

| Level | File | Seed IDs | What the data shows |
|---|---|---|---|
| L1 | [L1_options_only.sql](ladder/L1_options_only.sql) | THR011, SHP1017 | A question about options, no exception raised; 35 candidate slots from 13:00 |
| L2 | [L2_missing_facts.sql](ladder/L2_missing_facts.sql) | THR003, SHP1013, THR010, DRV004 | "One hour late" with no ETA, yet 11:00 stored; DRV004's message names no shipment while one truck is already in the yard |
| L3 | [L3_rules_narrow_choices.sql](ladder/L3_rules_narrow_choices.sql) | SHP1010, SHP1015, SHP1016, RULE005 | One compatible dock each (D5, D5, D6); D5 is under maintenance from 18:00; five slots run past 21:00 |
| L4 | [L4_trucks_chase_slots.sql](ladder/L4_trucks_chase_slots.sql) | SHP1006, SHP1012, SHP1013, SHP1014, SHP1009 | All five want D2 12:00 and D4 12:00; SHP1014's weight rules out D1 and D3 |
| L5 | [L5_world_changes.sql](ladder/L5_world_changes.sql) | SHP1005, APT1008, THR001, THR009, SHP1002 | Dock breaks under a booking; a cancellation frees a slot; a retry opens a second thread; an unload overruns |
| L6 | [L6_no_feasible_slot.sql](ladder/L6_no_feasible_slot.sql) | SHP1015, THR005, OM004 | Zero candidate reefer slots after 18:30; the escalation email failed |
| L7 (optional) | [L7_optional_shared_facility.sql](ladder/L7_optional_shared_facility.sql) | SHP1002, SHP1003, SHP1004, SHP1006 | Work in progress on D2, an early and a late truck in the yard, a late truck on the road |

## Observations (not issues)

- RULE002 (no-show grace) repeats `facilities.checkin_grace_min`; both say 30 minutes for
  Jaipur and 20 for Gurugram today, but two copies can drift apart.
- `eta_updates` holds only DRIVER_DECLARED rows; no warehouse estimate or operations override
  exists to test source precedence against.
- All nine docks are ACTIVE in `docks`; dock state lives only in `dock_status_events`.
- Gurugram has 27 open slots and no appointments; its only shipment (SHP1021) has none (A29).
- Vehicles VEH008 and VEH012 serve two drivers on trips that do not overlap; that is normal.
- `audit/profile.md` has row counts, null counts, enum values and time ranges for all 18 tables.

## What the snapshot cannot tell us

- Where a truck is: there is no GPS, only declared ETAs and gate check-ins.
- What happened between states: appointments keep only their current status and a few
  timestamps, so holds, re-confirmations and status changes cannot be replayed (A25, A26).
- When a slot was blocked, or what a capacity reduction means in slots (A04, A11).
- Whether the warehouse ever answers: no message has a reply (A23).
- Which hours Jaipur's shift manager (CON003) covers, so whether anyone owns the evening (A30).
- How an ETA without a chat message was received, e.g. by phone (A06).
- Whether `max_vehicle_weight_kg` limits the load or the loaded truck; only load weight is
  stored (A15 holds either way).

## Open questions for the decision register

1. Scenario clock: one "now" per scenario (10:15 for L1-L5 and L7, 16:30 for L6) or another rule? (A01)
2. ETA precedence: gate-in, operations override, warehouse estimate, driver, plan; and how a LOW
   or range ETA is shown to the driver. (A06, A07, A08)
3. Does "no new unloading after 21:00" apply to the slot start or to the actual start? (A17)
4. What does a CAPACITY_REDUCTION event remove from the schedule? (A11)
5. Who owns an escalation after hours at each facility, and how do we know it was received? (A22, A30)
6. Hold time-to-live, and what happens to a pending request the warehouse never answers. (A23)
