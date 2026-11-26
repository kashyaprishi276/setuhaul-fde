/* Cases (round 6 WP8, D26): the human review queue and one case at a time.
     GET /api/cases?tab=&reviewer=   queue, KPI tiles, tab counts, the reviewer list (polled)
     GET /api/cases/{id}?eta=HH:MM   trip, hand-off record, chat, code's ranked slots, history (polled)
     POST /api/cases/{id}/{take|release|book|message|resolve|reescalate}   (checkpoint 2)
   Every number, verdict and time on screen comes from those responses: the ranking is
   domain/review.rank_slots over domain/feasibility verdicts, never computed here. The only clock is
   the server's `now`. A person picks a slot; code books it (capacity.hold_option → confirm_hold,
   re-checked at commit). Each action sends an Idempotency-Key that stays the same for the same
   request until the server answers, so a double click or a retry can never act twice. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), E = SH.esc, T = SH.time, I = SH.icon;
  const QUEUE_MS = 3000, CASE_MS = 4000, FIT_FIRST = 8;
  const params = new URLSearchParams(location.search);
  let tab = 'open', reviewer = 'DESK', selected = params.get('case'), eta = null, showAll = false, moreFit = false;
  let reviewersLoaded = false, lastQueue = null, lastCase = null, shownCase = null, fails = 0, canBook = false;
  try { reviewer = localStorage.getItem('sh-reviewer') || 'DESK'; } catch (e) { /* private mode */ }
  $('ri').outerHTML = I('refresh');

  const hhmm = (iso) => (iso ? T.hhmm(iso) : '--:--');
  const mins = (m) => (m == null ? '–' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min`);
  const pillU = (u) => `<span class="pill sm ${u === 'URGENT' ? 'bad' : ''}">${E(u)}</span>`;
  const STATUS = { OPEN: ['Waiting for a person', 'warn'], TAKEN: ['Taken', 'info'], RESOLVED: ['Resolved', 'ok'] };
  const pillS = (s) => `<span class="pill sm ${STATUS[s][1]}">${E(STATUS[s][0])}</span>`;

  /* ---------- the queue ---------- */
  function tile(v, label, foot, cls) {
    return `<div class="kpi"><div class="value${cls ? ' ' + cls : ''}">${v}</div><div class="label">${E(label)}</div>${foot ? `<div class="foot">${E(foot)}</div>` : ''}</div>`;
  }
  function kpis(k) {
    $('kpis').innerHTML =
      tile(k.open, 'Open', `${k.unassigned} not taken yet`, k.open ? 'warn' : '') +
      tile(k.urgent, 'Urgent', 'perishable, safety or re-escalated', k.urgent ? 'late' : '') +
      tile(k.taken_by_me, 'Taken by me', reviewerName(reviewer)) +
      tile(k.resolved_today, 'Resolved today', 'on the server clock’s date', k.resolved_today ? 'ok' : '') +
      tile(k.median_pickup_min == null ? '–' : `${k.median_pickup_min}<small>min</small>`, 'Median minutes to pick up', k.picked_up ? `over ${k.picked_up} case${k.picked_up === 1 ? '' : 's'} taken` : 'no case taken yet');
  }
  let reviewers = [];
  function reviewerName(id) { const r = reviewers.find((x) => x.id === id); return r ? r.name : id; }
  function fillReviewers(list) {
    reviewers = list;
    if (!list.some((r) => r.id === reviewer)) reviewer = 'DESK';
    $('reviewer').innerHTML = list.map((r) => `<option value="${E(r.id)}">${E(r.name)}${r.id === 'DESK' ? '' : ` · ${E(r.role)}${r.facility_id ? ` · ${E(r.facility_id)}` : ''}`}</option>`).join('');
    $('reviewer').value = reviewer;
    reviewersLoaded = true;
  }
  function row(c) {
    const who = c.status === 'RESOLVED'
      ? `Resolved <b>${E(c.resolution.outcome.replace(/_/g, ' ').toLowerCase())}</b> by ${E(c.resolution.resolved_by_name)} at ${hhmm(c.resolution.resolved_at)}`
      : c.taken_by ? `Taken by <b>${E(c.taken_by_name)}</b> at ${hhmm(c.taken_at)}` : 'Nobody has taken it yet';
    const w = c.status === 'RESOLVED' ? `${mins(c.resolution.minutes_to_resolve)}<small>to resolve</small>` : `${mins(c.waiting_min)}<small>waiting</small>`;
    return `<li role="option" tabindex="0" data-id="${E(c.handoff_id)}" aria-selected="${c.handoff_id === selected}" class="${c.urgency === 'URGENT' ? 'urgent' : ''}">
      <span class="r">${E(c.reason_text)}</span><span class="w">${w}</span>
      <span class="m">${pillU(c.urgency)}${c.shipment_id ? `<span class="id">${E(c.shipment_id)}</span>` : '<span class="faint">no shipment</span>'}${c.driver ? `<span>${E(c.driver.name)} · ${E(c.driver.driver_id)}</span>` : ''}${c.facility ? `<span>${E((c.facility.name || '').replace(/^SetuHaul /, ''))}</span>` : ''}</span>
      <span class="who">${who}</span></li>`;
  }
  function renderQueue(body) {
    for (const t of ['open', 'mine', 'resolved']) $('n-' + t).textContent = body.tabs[t];
    const list = body.cases;
    if (!list.length) {
      const msg = { open: 'No open case. When the assistant hands a driver to a person, the case appears here within a few seconds.', mine: `${reviewerName(reviewer)} has no case taken.`, resolved: 'No case resolved yet.' }[tab];
      $('queue').innerHTML = `<li class="empty" aria-disabled="true">${E(msg)}</li>`;
      return;
    }
    $('queue').innerHTML = list.map(row).join('');
  }
  async function loadQueue() {
    const r = await SH.api(`/api/cases?tab=${encodeURIComponent(tab)}&reviewer=${encodeURIComponent(reviewer)}`);
    if (r.status === 401) { $('auth').hidden = false; throw new Error('401'); }
    if (r.status === 422 && reviewer !== 'DESK') { reviewer = 'DESK'; return loadQueue(); } // a stale saved name
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const body = await r.json();
    lastQueue = body; SH.Shell.live(true, body.now);
    if (!reviewersLoaded) fillReviewers(body.reviewers);
    kpis(body.kpis); renderQueue(body);
    SH.Shell.setCaseCount({ open: body.kpis.open, urgent: body.kpis.urgent, unassigned: body.kpis.unassigned });
    if (!selected && body.cases.length) select(body.cases[0].handoff_id);
  }

  /* ---------- one case ---------- */
  function select(id) {
    if (id === selected && shownCase === id) return;
    selected = id; eta = null; showAll = false; moreFit = false; shownCase = null;
    const u = new URL(location.href); u.searchParams.set('case', id); history.replaceState(null, '', u);
    document.querySelectorAll('#queue li[data-id]').forEach((li) => li.setAttribute('aria-selected', String(li.dataset.id === id)));
    $('case').innerHTML = '<div class="cs-empty">Loading the case…</div>';
    casePoller.tick();
  }
  function skeleton(c) {
    $('case').innerHTML = `
      <div class="cs-head" id="c-head"></div>
      <div class="cs-sec cs-acts" id="c-acts"></div>
      <div class="cs-sec"><h3>${I('truck')}Trip</h3><dl class="facts" id="c-trip"></dl></div>
      <div class="cs-sec rec"><h3>${I('file')}Hand-off record</h3><div id="c-rec"></div></div>
      <div class="cs-sec"><h3>${I('chat')}Chat so far <span class="faint" id="c-chat-n"></span></h3><div class="chat" id="c-chat"></div></div>
      <div class="cs-sec"><h3>${I('docks')}Suggested slots, ranked by code</h3>
        <form class="rerun" id="c-rerun"><span id="c-eta-used"></span>
          <label for="c-eta">Re-run for gate time</label><input id="c-eta" placeholder="HH:MM" inputmode="numeric" pattern="[0-2][0-9]:[0-5][0-9]" maxlength="5" autocomplete="off">
          <button class="btn sm" type="submit">Re-run</button><button class="btn sm ghost" type="button" id="c-eta-clear" hidden>Back to code’s ETA</button>
          <span class="banner err" id="c-eta-err" hidden></span></form>
        <div id="c-slots"></div></div>
      <div class="cs-sec"><h3>${I('history')}What people did</h3><ul class="hist" id="c-hist"></ul></div>`;
    $('c-rerun').onsubmit = (e) => {
      e.preventDefault();
      const v = $('c-eta').value.trim();
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(v)) { $('c-eta-err').hidden = false; $('c-eta-err').textContent = 'Type a 24-hour time, like 19:40.'; return; }
      $('c-eta-err').hidden = true; eta = v; casePoller.tick();
    };
    $('c-eta-clear').onclick = () => { eta = null; $('c-eta').value = ''; casePoller.tick(); };
    shownCase = c.case.handoff_id; actsSig = null;
  }

  /* ---------- actions ---------- */
  const OUTCOMES = [['BOOKED', 'Booked a slot'], ['DRIVER_WILL_CALL', 'Driver will call'], ['NO_SLOT_TODAY', 'No slot today'], ['CANCELLED_LOAD', 'Load cancelled'], ['OTHER', 'Other (write a note)']];
  const keys = new Map();
  const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : 'k-' + String(Math.random()).slice(2) + String(performance.now()).replace('.', ''));
  const keyFor = (sig) => { if (!keys.has(sig)) keys.set(sig, newKey()); return keys.get(sig); };
  let actsSig = null, toastT = null;
  const mine = (c) => c.status === 'TAKEN' && c.taken_by === reviewer;
  function toast(text, bad) {
    const t = $('toast'); t.hidden = false; t.className = 'toast' + (bad ? ' bad' : ''); t.innerHTML = `${I(bad ? 'alert' : 'check')}<span></span>`;
    t.querySelector('span').textContent = text;
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, bad ? 7000 : 4500);
  }
  const DONE = {
    take: () => 'You have the case. Nobody else can act on it until you release it.',
    release: () => 'Released: the case is back in the queue.',
    reescalate: () => 'Re-escalated as URGENT: back at the top of the queue for someone else.',
    message: () => 'Sent to the driver’s chat.',
    resolve: (j) => `Resolved: ${j.result.outcome.replace(/_/g, ' ').toLowerCase()}.`,
    book: (j) => `Booked ${j.result.dock_code} ${hhmm(j.result.slot_start)} (${j.result.appointment_id}). Code re-checked it at commit; ${j.result.message_id ? 'the driver has the confirmation in the chat.' : 'no chat thread on this case: call the driver.'}`,
  };
  async function act(action, body, btn) {
    if (!selected) return null;
    const payload = Object.assign({ reviewer }, body || {});
    const sig = `${selected}|${action}|${JSON.stringify(payload)}`;
    if (btn) btn.disabled = true;
    let r, j;
    try {
      r = await SH.api(`/api/cases/${encodeURIComponent(selected)}/${action}`, { method: 'POST', headers: { 'content-type': 'application/json', 'Idempotency-Key': keyFor(sig) }, body: JSON.stringify(payload) });
      j = await r.json();
    } catch (e) {
      if (btn) btn.disabled = false;
      toast('Can’t reach the service. Press again to retry: it resends the same request, so it cannot act twice.', true);
      return null;
    }
    if (btn) btn.disabled = false;
    if (r.status === 401) { $('auth').hidden = false; return null; }
    keys.delete(sig); // answered: pressing again is a new request
    actsSig = null; queuePoller.tick(); casePoller.tick();
    if (!r.ok) { toast(j.error || `Refused (HTTP ${r.status}).`, true); return null; }
    toast(DONE[action](j));
    return j;
  }
  function acts(b) {
    const c = b.case;
    const sig = `${c.handoff_id}|${c.status}|${c.taken_by}|${reviewer}|${b.chat.thread_id}`;
    if (sig === actsSig) return; // keep what the reviewer is typing
    actsSig = sig;
    const box = $('c-acts');
    if (c.status === 'RESOLVED') { box.innerHTML = `<p class="muted">${I('check')} Resolved. Nothing more to do on this case.</p>`; return; }
    if (c.status === 'OPEN') {
      box.innerHTML = `<div class="actrow"><button class="btn primary" type="button" id="a-take">${I('headset')}Take case</button><span class="muted">Acting as <b>${E(reviewerName(reviewer))}</b>. Taking it stops two people working on the same driver.</span></div>`;
      $('a-take').onclick = (e) => act('take', {}, e.currentTarget);
      return;
    }
    if (!mine(c)) { box.innerHTML = `<p class="muted">Taken by <b>${E(c.taken_by_name)}</b>. Only they can act on it; ask them to release it.</p>`; return; }
    box.innerHTML = `<div class="acts">
      <form id="a-msg" class="af"><label for="a-msg-t">Message the driver</label>${b.chat.thread_id ? `<textarea id="a-msg-t" maxlength="500" rows="2" placeholder="We are checking an evening slot for you. Please wait at the gate."></textarea><button class="btn sm" type="submit">Send to driver</button>` : '<p class="faint">No chat thread on this case: call the driver.</p>'}</form>
      <form id="a-res" class="af"><label for="a-res-o">Resolve with an outcome</label><div class="row"><select id="a-res-o">${OUTCOMES.map(([v, l]) => `<option value="${v}">${E(l)}</option>`).join('')}</select><input id="a-res-n" maxlength="500" placeholder="Note (needed for Other)"></div><button class="btn sm primary" type="submit">Resolve case</button></form>
      <form id="a-esc" class="af"><label for="a-esc-n">Hand it on</label><div class="row"><input id="a-esc-n" maxlength="500" placeholder="Why someone else should take it"><button class="btn sm" type="submit">Re-escalate (URGENT)</button></div><button class="btn sm ghost" type="button" id="a-rel">Release to the queue</button></form>
    </div><p class="faint">Pick a slot below to book it for the driver: code re-checks it when it books.</p>`;
    if (b.chat.thread_id) $('a-msg').onsubmit = async (e) => { e.preventDefault(); const t = $('a-msg-t').value.trim(); if (!t) return; if (await act('message', { text: t }, e.submitter)) $('a-msg-t').value = ''; };
    $('a-res').onsubmit = (e) => { e.preventDefault(); act('resolve', { outcome: $('a-res-o').value, note: $('a-res-n').value.trim() }, e.submitter); };
    $('a-esc').onsubmit = (e) => { e.preventDefault(); act('reescalate', { note: $('a-esc-n').value.trim() }, e.submitter); };
    $('a-rel').onclick = (e) => act('release', {}, e.currentTarget);
  }
  function bookBody(slotId) { const o = { slot_id: slotId }; if (eta) o.eta = eta; return o; }
  function openApproval(s) {
    const d = $('approve');
    $('ap-slot').textContent = `${s.dock_code} ${hhmm(s.start)}`;
    $('ap-why').innerHTML = s.approval_reasons.map((r, i) => `<li><b>${E(r)}</b>: ${E(s.reason_text[i] || '')}</li>`).join('');
    $('ap-ok').checked = false; $('ap-note').value = ''; $('ap-err').hidden = true;
    d.hidden = false; d.dataset.slot = s.slot_id; d.dataset.reasons = JSON.stringify(s.approval_reasons);
    $('ap-note').focus();
  }
  $('ap-cancel').onclick = () => { $('approve').hidden = true; };
  $('ap-form').onsubmit = async (e) => {
    e.preventDefault();
    const d = $('approve');
    if (!$('ap-ok').checked || !$('ap-note').value.trim()) { $('ap-err').hidden = false; $('ap-err').textContent = 'Tick the manager approval and write why it is approved.'; return; }
    const j = await act('book', Object.assign(bookBody(d.dataset.slot), { approved_reasons: JSON.parse(d.dataset.reasons), approval_note: $('ap-note').value.trim() }), e.submitter);
    if (j) d.hidden = true;
  };
  $('case').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-book]');
    if (!b || !lastCase || !lastCase.slots) return;
    const s = [...lastCase.slots.feasible, ...lastCase.slots.needs_approval].find((x) => x.slot_id === b.dataset.book);
    if (!s) return;
    if (s.verdict === 'NEEDS_APPROVAL') openApproval(s);
    else act('book', bookBody(s.slot_id), b);
  });
  function head(b) {
    const c = b.case;
    const taken = c.status === 'RESOLVED'
      ? `Resolved (${E(c.resolution.outcome)}) by ${E(c.resolution.resolved_by_name)} at ${hhmm(c.resolution.resolved_at)}${c.resolution.note ? `: “${E(c.resolution.note)}”` : ''}`
      : c.taken_by ? `Taken by ${E(c.taken_by_name)} at ${hhmm(c.taken_at)}` : 'Nobody has taken this case yet';
    $('c-head').innerHTML = `<div><h2>${E(c.reason_text)} ${pillU(c.urgency)} ${pillS(c.status)}</h2>
      <p>${E(c.handoff_id)} · escalated at ${hhmm(c.created_at)} · ${c.status === 'RESOLVED' ? '' : `waiting ${mins(c.waiting_min)} · `}${taken}</p></div>
      ${c.shipment_id ? `<a class="btn sm" href="/timeline?shipment_id=${encodeURIComponent(c.shipment_id)}">${I('history')}Timeline</a>` : ''}`;
  }
  function trip(t, slots) {
    if (!t) { $('c-trip').innerHTML = '<div><dt>Shipment</dt><dd>Not identified<small>The driver’s message did not name a load code could match.</small></dd></div>'; return; }
    const late = t.delay_min ? ` (+${t.delay_min} min)` : '';
    const appt = t.appointment ? `${E(t.appointment.dock_code)} ${hhmm(t.appointment.start)}<small>${E(t.appointment.status)} · ${E(t.appointment.appointment_id)}</small>` : t.hold ? `${E(t.hold.dock_code)} ${hhmm(t.hold.start)}<small>held until ${T.hms(t.hold.expires_at)}</small>` : 'None<small>no live appointment</small>';
    const eu = slots ? slots.eta_used : null;
    $('c-trip').innerHTML = `
      <div><dt>Driver</dt><dd>${E(t.driver.name)}<small>${E(t.driver.driver_id)} · ${E(t.driver.phone || '')}</small></dd></div>
      <div><dt>Vehicle</dt><dd>${E(t.vehicle.registration)}<small>${E(t.vehicle.type)}${t.vehicle.refrigerated ? ' · refrigerated' : ''}</small></dd></div>
      <div><dt>Cargo</dt><dd>${E(t.cargo.product_category)}<small>${E(t.cargo.load_weight_kg)} kg${t.cargo.pallet_count != null ? ` · ${E(t.cargo.pallet_count)} pallets` : ''} · unload ${E(t.expected_unload_min)} min${t.cargo.temperature_control_required ? ' · chilled' : ''}</small></dd></div>
      <div><dt>Dock type needed</dt><dd>${E(t.cargo.required_dock_type)}<small>${E(t.shipment_id)} · priority ${E(t.priority)}</small></dd></div>
      <div><dt>ETA vs plan</dt><dd>${hhmm(t.latest_eta || t.planned_eta)}${E(late)}<small>planned ${hhmm(t.planned_eta)}</small></dd></div>
      <div><dt>ETA code uses</dt><dd>${eu ? E(eu.time) : '–'}<small>${eu ? E(eu.source === 'what_if' ? 'typed by you (what-if)' : eu.source === 'thread' ? 'from the driver’s chat' : 'from the latest ETA update') : ''}</small></dd></div>
      <div><dt>Facility</dt><dd>${E(t.facility.name.replace(/^SetuHaul /, ''))}<small>open ${E(t.facility.open_time)}–${E(t.facility.close_time)}</small></dd></div>
      <div><dt>Current appointment</dt><dd>${appt}</dd></div>`;
  }
  function record(r) {
    const who = r.recipient ? `${E(r.recipient.name)} (${E(r.recipient.role.toLowerCase())}, ${E(r.recipient.contact_id)})` : 'the ops queue: no reachable contact on file';
    const tried = r.options_tried.length ? `<p class="muted">The assistant showed: ${r.options_tried.map((o) => `${E(o.dock_code)} ${E(o.start)}`).join(', ')}.</p>` : '';
    const appr = r.needs_approval_options.length ? `<p class="muted">Code found options that need approval: ${r.needs_approval_options.map((o) => `${E(o.dock_code)} ${E(o.start)}`).join(', ')}.</p>` : '';
    $('c-rec').innerHTML = `<p>${E(r.summary)}</p>${tried}${appr}<p class="act"><b>Recommended action:</b> ${E(r.recommended_action)}</p>
      <p class="muted">Notified: ${who} · ${E(r.delivery_status === 'DELIVERED' ? 'delivered' : 'ops queue')} at ${hhmm(r.created_at)}.</p>`;
  }
  function chat(ch) {
    const box = $('c-chat');
    const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
    $('c-chat-n').textContent = ch.thread_id ? `${ch.thread_id}${ch.visible ? '' : ' · words hidden: another demo session'}` : '';
    box.innerHTML = ch.messages.length
      ? ch.messages.map((m) => `<div class="b ${E(m.sender)}${m.hidden ? ' hid' : ''}"><small>${E(m.label)} · ${T.hms(m.ts)}</small>${E(m.text)}</div>`).join('')
      : `<p class="faint">${ch.thread_id ? 'No messages in this thread.' : 'This hand-off has no chat thread.'}</p>`;
    if (atEnd) box.scrollTop = box.scrollHeight;
  }
  function slotLi(s) {
    const why = s.verdict === 'FEASIBLE' ? '' : `<span class="why">${s.verdict === 'NEEDS_APPROVAL' ? 'Needs manager approval: ' : ''}${s.reason_text.map(E).join('; ')}</span>`;
    let tag = s.verdict === 'FEASIBLE' ? '<span class="pill sm ok">Fits</span>' : s.verdict === 'NEEDS_APPROVAL' ? '<span class="pill sm warn">Needs approval</span>' : '<span class="pill sm bad">Refused</span>';
    if (canBook && s.verdict !== 'INFEASIBLE') tag = `<button class="btn sm ${s.verdict === 'FEASIBLE' ? 'primary' : ''}" type="button" data-book="${E(s.slot_id)}">${s.verdict === 'FEASIBLE' ? 'Book' : 'Book with approval'}</button>`;
    return `<li class="${E(s.verdict)}"><span class="rk">${s.rank ?? '×'}</span>
      <span class="tm">${E(s.dock_code)} ${hhmm(s.start)}<small>${E(s.dock_type)}${s.dock_match ? '' : ' · not the load’s type'}</small></span>
      <span class="dt">${s.verdict === 'INFEASIBLE' ? '' : `Reach the gate by <b>${hhmm(s.report_by)}</b> · unload ${hhmm(s.unload_start)}–${hhmm(s.unload_end)}${s.slot_ids.length > 1 ? ` · ${s.slot_ids.length} slots` : ''}`}${why}</span>
      ${tag}</li>`;
  }
  function slots(s) {
    if (!s) { $('c-slots').innerHTML = '<p class="faint">No shipment, so no slots to rank. Contact the driver first.</p>'; $('c-rerun').hidden = true; return; }
    const eu = s.eta_used;
    $('c-eta-used').innerHTML = `Ranked for gate time <b>${E(eu.time)}</b>${s.what_if ? ` <span class="pill sm warn">${E(s.what_if.label)}</span>` : ''}.`;
    $('c-eta-clear').hidden = !s.what_if;
    const n = s.counts;
    const reasons = Object.entries(n.by_reason).map(([k, v]) => `<span title="${E(k)}">${E((s.reason_text || {})[k] || k)}</span> (${v})`).join(' · ');
    let html = '';
    if (s.feasible.length) {
      const fit = moreFit ? s.feasible : s.feasible.slice(0, FIT_FIRST);
      html += `<ol class="sl">${fit.map(slotLi).join('')}</ol>`;
      if (s.feasible.length > FIT_FIRST) html += `<button class="btn sm ghost" type="button" id="c-more" aria-expanded="${moreFit}" style="margin-top:6px">${moreFit ? `Show the first ${FIT_FIRST} only` : `Show ${s.feasible.length - FIT_FIRST} more that fit`}</button>`;
    } else html += `<div class="notice">${I('alert')}<div><b>No slot fits at this gate time.</b> ${n.needs_approval ? 'Only slots that need a manager’s approval are left.' : 'Nothing needs approval either.'} Why the ${n.refused} other live slots were refused: ${reasons || 'none'}.</div></div>`;
    if (s.needs_approval.length) html += `<h3 style="margin-top:14px">Needs manager approval</h3><ol class="sl">${s.needs_approval.map(slotLi).join('')}</ol>`;
    html += `<p class="faint" style="margin-top:12px">${n.feasible} fit · ${n.needs_approval} need approval · ${n.refused} refused · ${n.past} already over. ${E(s.rule)}</p>`;
    if (s.infeasible.length) {
      html += `<button class="btn sm ghost" type="button" id="c-all" aria-expanded="${showAll}">${showAll ? 'Hide' : 'Show all'} ${s.infeasible.length} refused slots</button>`;
      if (showAll) html += `<ol class="sl" style="margin-top:8px">${s.infeasible.map(slotLi).join('')}</ol>`;
    }
    $('c-slots').innerHTML = html;
    const all = $('c-all'); if (all) all.onclick = () => { showAll = !showAll; slots(s); };
    const more = $('c-more'); if (more) more.onclick = () => { moreFit = !moreFit; slots(s); };
  }
  function what(a) {
    const p = a.payload || {}, r = a.result || {};
    switch (a.action) {
      case 'TAKE': return 'took the case';
      case 'RELEASE': return `released it to the queue${p.note ? `: “${E(p.note)}”` : ''}`;
      case 'REESCALATE': return `re-escalated it to URGENT: “${E(p.note)}”`;
      case 'MESSAGE': return `messaged the driver: “${E(p.text)}”`;
      case 'RESOLVE': return `resolved it: <b>${E(r.outcome)}</b>${p.note ? ` · “${E(p.note)}”` : ''}`;
      case 'BOOK': return `booked <b>${E(r.dock_code)} ${hhmm(r.slot_start)}</b> (${E(r.appointment_id)}, ${E(r.booking_source)}), gate by ${hhmm(r.report_by)}${p.eta ? ` · for typed gate time ${E(p.eta)}` : ''}${p.approved_reasons && p.approved_reasons.length ? ` · manager approval ${E(p.approved_reasons.join(', '))}: “${E(p.approval_note)}”` : ''}`;
      default: return E(a.action.toLowerCase());
    }
  }
  function renderHistory(h) {
    $('c-hist').innerHTML = h.length
      ? h.map((a) => `<li><b>${hhmm(a.created_at)}</b> ${E(a.actor_name)} ${what(a)}</li>`).join('')
      : '<li class="faint">Nobody has acted on this case yet.</li>';
  }
  async function loadCase() {
    if (!selected) return;
    const id = selected;
    const r = await SH.api(`/api/cases/${encodeURIComponent(id)}${eta ? `?eta=${encodeURIComponent(eta)}` : ''}`);
    if (r.status === 401) { $('auth').hidden = false; throw new Error('401'); }
    if (r.status === 404) { selected = null; shownCase = null; $('case').innerHTML = '<div class="cs-empty"><b>This case is gone</b>Reset demo clears every case. Pick another from the queue.</div>'; return; }
    if (r.status === 422) { const j = await r.json(); eta = null; $('c-eta-err').hidden = false; $('c-eta-err').textContent = j.detail || 'Bad time.'; return; }
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const b = await r.json();
    if (id !== selected) return; // the reviewer picked another case meanwhile
    lastCase = b;
    if (shownCase !== id) skeleton(b);
    canBook = mine(b.case);
    head(b); acts(b); trip(b.trip, b.slots); record(b.record); chat(b.chat); slots(b.slots); renderHistory(b.history);
  }

  /* ---------- wiring ---------- */
  const queuePoller = new SH.Poller(loadQueue, QUEUE_MS);
  const casePoller = new SH.Poller(loadCase, CASE_MS);
  queuePoller.onstatus = (p) => {
    if (p.fails === 0) { fails = 0; $('stale').hidden = true; return; }
    fails = p.fails; SH.Shell.live(false);
    if (fails >= 2) { $('stale').hidden = false; $('stale').innerHTML = `<span class="g">!</span><div><b>Can’t reach the service.</b> ${lastQueue ? `Showing cases as of ${T.hms(lastQueue.now)}.` : ''} Retrying every few seconds.</div>`; }
  };
  $('queue').addEventListener('click', (e) => { const li = e.target.closest('li[data-id]'); if (li) select(li.dataset.id); });
  $('queue').addEventListener('keydown', (e) => { const li = e.target.closest('li[data-id]'); if (li && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); select(li.dataset.id); } });
  document.querySelectorAll('[data-tab]').forEach((b) => { b.onclick = () => { tab = b.dataset.tab; document.querySelectorAll('[data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b))); queuePoller.tick(); }; });
  $('reviewer').onchange = () => { reviewer = $('reviewer').value; try { localStorage.setItem('sh-reviewer', reviewer); } catch (e) { /* private mode */ } queuePoller.tick(); casePoller.tick(); };
  $('refresh').onclick = () => { queuePoller.tick(); casePoller.tick(); };
  queuePoller.start();
  casePoller.start();
  SH.Cases = { get queue() { return lastQueue; }, get case() { return lastCase; } }; // for the console and screenshots
})();
