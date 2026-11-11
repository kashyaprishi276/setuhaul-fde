# Mentor Q&A: weak points in the Problem Definition Sheet

These are the eleven places where `docs/problem-definition.md` is most likely to be challenged, each with a
prepared answer. The answers concede what is weak and say what would fix it. Items 9–11 cannot be closed
in the Frame phase. Each is marked with the brief's phase (Frame → Design → Build → Break → Defend, brief
p.4) that resolves it.

---

### 1. The coordinator-overload estimate rests on invented numbers

**Likely attack:** "Where did 6 minutes per exception come from?"

**Answer:** Nowhere yet. It is AS1, and the sheet says so. That is why E1 is a sensitivity table, not a
single number: 3, 6 or 9 minutes per exception, with coordinators fully or half on exceptions. At the top
of a spike (35 messages), five of the six cases overload them. The one that copes is 3 minutes with
coordinators doing nothing else. So the conclusion holds across the range unless handling is very fast
**and** coordinators are free. HO-S1, HO-I3 and coordinator logs replace the assumption with a measured
figure.

### 2. The cost has no money in it

**Likely attack:** "What's the business case? How many rupees?"

**Answer:** We don't have SetuHaul's cost data, and the brief says the ATRI figures are US context, not
SetuHaul data. So the cost is stated in operational units that the data supports: about 9 dock-hours (11% of
Jaipur's dock time) tied up on the snapshot day (E2), 9 missed appointments plus 3 trucks with no booking
(A27, A24). Detention hours need gate-in to dock-in times we don't have (U7). Converting to money is one
question to the head of ops (U1, asked in HO-I1 and HO-I2). Putting a rupee figure on it now would mean
inventing one.

### 3. The Key Forces box is all assumption

**Likely attack:** "Who told you the planner fears losing control?"

**Answer:** Nobody did. There was no interview, and every row is tagged [A]. The fears are inferred from
evidence, not invented: the previous assistant proposed an overweight booking (APT1014A, A15), and that is
exactly what a planner would fear. `docs/discovery-script.md` has a question for each key force, and
the coverage table marks which answers will only be second-hand (drivers, customers, coordinators).

### 4. The availability view shows unusable slots as available (A14)

**Likely attack:** "So what? Does anyone actually use that view?"

**Answer:** A14 proves the view is wrong: 17 past, started or no-show slots are marked AVAILABLE at 10:15.
Whether planners book from it is not proven, so it is listed as unknown U12 ("Do planners book from
`v_slot_availability`?"), asked in PL-S1 and PL-P1. Either answer matters. If they use it, they are booking
from a wrong list. If they don't, we need to know what they book from. Either way, our service never builds
offers from that view.

### 5. A26 is history, and the database rule holds today

**Likely attack:** "The partial unique index already stops double booking (C08). What do you add?"

**Answer:** The index stops one thing: two live bookings on the *identical* slot row. findings.md lists 9
gaps it doesn't cover, and two of them are live today: a confirmed booking on a dock that has broken down
(A10), and loads on docks rated below their weight (A15). It also has no idea of time (A14, A27) or holds
(A23). A26 shows the business has already been burned once, and the history can't prove it was the only
time. Our integrity proof covers the index **and** the gaps.

### 6. "No after-hours owner at Jaipur" (A22)

**Likely attack:** "One failed email is an anecdote. And findings.md says the vacant post is a night
contact, so Jaipur has one?"

**Answer:** The claim is deliberately narrow: no after-hours owner **at Jaipur**. The vacant night post
(CON005) belongs to Gurugram. Jaipur has no contact with a night or after-hours role on file at all, only a
warehouse coordinator, a gate supervisor and a shift manager (F6a, from `facility_contacts`). The failed
email (OM004) went to an address that doesn't exist. We don't claim *all* escalations fail. One daytime
escalation (OM003) was delivered. Whether Jaipur's shift manager covers evenings is U3.

### 7. The snapshot is small and partly synthetic

**Likely attack:** "21 shipments. You can't generalise from that."

**Answer:** Agreed, and the sheet doesn't. Counts like 9, 17 and "5 trucks for 2 slots" are examples
that prove each issue *can* happen, not daily rates (AS6, E2 and E4 say so). A03 shows some timestamps are
seed artifacts. The test is to re-run the same audit queries on 2–4 weeks of production data, which is in
the data request at the end of the head-of-ops interview.

### 8. "The planner holds D for routine rebooking" looks like the code deciding

**Likely attack:** "If the code books without asking the planner, the code is the decision maker."

**Answer:** The code applies a policy. It does not make one. The planner agrees the rule set
(compatibility, weight, hours, priority), can override any booking, and every change to a rule needs the
planner's sign-off. That makes routine bookings a *delegated* decision, the same as an approved standard
operating procedure. Anything outside the rules (no slot, after 21:00, contradictory data) goes back to a
person. PL-N1 asks the planner which changes may go through on the rules (U11). Their answer, not ours,
sets the boundary.

### 9. Waiting time and slot utilisation can't be measured on this snapshot

**Resolved in: Defend.** The scenario run and its metrics (`make scenarios` → `eval/out/`).

**Likely attack:** "Your success criteria include average waiting. How will you measure it on a frozen
snapshot?"

**Answer:** Not on the snapshot alone. Gate-in to dock-in needs time to move. The scenario run replays the
ladder cases on a clock and records gate-in, slot start and dock-in for each truck, so waiting and
utilisation are measured per scenario. The comparison is against the original plan, because SetuHaul's
real baseline is unknown (U7). The sheet's target says "no worse than the original plan" for that reason.

### 10. The allocation policy is named but not decided

**Resolved in: Design.** The decision register, brief decision 7 ("How do you order simultaneous requests
when capacity runs short?").

**Likely attack:** "Five trucks, two noon slots. Who gets them?"

**Answer:** The Frame phase has to name the conflict (customer priority against first-come fairness,
KF16). It shouldn't settle it before asking the person who owns the decision (U2, HO-S3). In Design we
propose a transparent default: compatibility first, then priority code, then whoever stands to lose most
waiting time. We test it on the L4 trucks (SHP1006, SHP1012, SHP1013, SHP1014, SHP1009) and record it in
`docs/decision-register.md` as a recommendation that the head of ops signs off.

### 11. The LLM's message-understanding accuracy has no number

**Resolved in: Break.** Failure tests on a labelled message set.

**Likely attack:** "You set strict tolerances everywhere except the one part that's probabilistic."

**Answer:** Correct. The current safeguard is structural: the LLM fills a fixed schema, ambiguity triggers
a question, and nothing is booked without an explicit "yes" to one option. So a misread costs one extra
turn, not a bad booking. In Break we label every driver message in the seed (THR001–THR012), add
deliberately messy variants (two shipments, "around 2 hours", retries), and measure extraction accuracy per
field. Any field below its bar is routed to a question or to escalation.
