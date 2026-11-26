/* Driver app (round 4, D24): the driver's trip in one view plus the floating dispatch assistant.
   Reads only:
     GET /api/drivers                     → the "Viewing as" picker (seed drivers with live loads)
     GET /api/shipments?driver_id=        → trip card, appointment strip (confirmed / held / none),
                                            read-only journey stepper, KPI tiles (stored rows)
     GET /api/feasibility?shipment_id=    → dock slots with code's verdicts (never computed here)
     GET /api/board?facility_id=          → dock types for the slot cards
   Round 5 (D25): `?shipment=SHPnnnn` selects that load (the timeline's "Open the driver app for
   this load"). A load the driver selected (that link or a "Your loads" button) goes with each chat
   message as `shipment_id`; code uses it only to tell this driver's own live loads apart (D15).
   The default first load is not sent, so a driver with two loads and no choice is still asked.
   Writes only through the assistant: POST /api/chat (SH.Phone). "Talk to a person" sends a normal
   chat message, so code's existing escalation path decides; a booking still needs the driver's YES.
   Every time shown comes from the server (`now` on each response, interpolated by SH.clock). */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), E = SH.esc, T = SH.time, I = SH.icon;
  const q = new URLSearchParams(location.search);
  const LENS = q.get('lens') === '1';
  const STAGE = { ASSIGNED: 'Assigned', IN_TRANSIT: 'In transit', AT_GATE: 'At the gate', IN_YARD: 'In the yard', UNLOADING: 'Unloading', DONE: 'Trip done', CANCELLED: 'Cancelled' };
  const STEP_IC = { IN_TRANSIT: 'nav', AT_GATE: 'pin', IN_YARD: 'yard', UNLOADING: 'truck', DONE: 'file' };
  const QUEUE = {
    NOT_QUEUED: 'Checked in, not in the queue yet.', WAITING_EARLY: 'Waiting in the yard: you arrived early.',
    WAITING_LATE: 'Waiting in the yard: you arrived after your slot, a new slot is needed.',
    WAITING_DOCK_UNAVAILABLE: 'Waiting in the yard: your assigned dock is out of service.',
    CALLED_TO_DOCK: 'Called to the dock.', IN_DOCK: 'At the dock, unloading.', COMPLETED: 'Unloading complete.',
  };
  const DOCK_TYPE = { STANDARD: 'Standard', REEFER: 'Reefer', HEAVY: 'Heavy' };
  // Plain words beside code's own Reason names (display only, never a decision).
  const WORDS = {
    SLOT_TAKEN: 'taken by another booking or hold', SLOT_BLOCKED: 'blocked by the warehouse',
    SLOT_ALREADY_STARTED: 'starts before you can reach the dock', NEXT_SLOT_UNAVAILABLE: 'your unload runs into a slot that is not free',
    DOCK_UNAVAILABLE: 'dock out of service', DOCK_TYPE_MISMATCH: 'wrong dock type for your load', OVERWEIGHT: 'load too heavy for this dock',
    REEFER_REQUIRED: 'a chilled load needs a reefer dock', OUTSIDE_OPENING_HOURS: 'outside gate hours',
    AFTER_DRIVER_DEADLINE: 'finishes after you must leave', STARTS_AFTER_LAST_START: 'starts after the last start time: a person must approve',
    FINISHES_AFTER_CLOSE: 'finishes after close: a person must approve', WRONG_FACILITY: 'another facility',
  };
  // Quick replies are built from the server clock and name the destination city, so they never point
  // at a past time or at the driver's other load (DRV006 also drives SHP1021 to Gurugram).
  function chipsFor(s) {
    const n = SH.clock.now();
    if (!s || n == null) return [];
    const city = s.facility.city;
    const at = T.hhmm(T.iso(Math.ceil((n + 65 * 60e3) / 300e3) * 300e3)); // now + 65 min, next 5 min
    return [
      { label: `Reaching ${city} by ${at}`, text: `Running late. Reaching ${city} by ${at}. Which slots can I get?` },
      { label: 'Which slots can I get?', text: `Which dock slots can I get at ${city}?` },
      { label: 'My appointment', text: `What is my dock appointment at ${city}?` },
    ];
  }
  let chipKey = '';
  function updateChips() {
    const c = chipsFor(ship());
    const key = c.map((x) => x.text).join('|');
    if (key !== chipKey) { chipKey = key; phone.setChips(c); }
  }

  let drivers = [], driver = null, ships = [], shipId = null, lensData = null, docksByFac = {}, mode = 'fit', lastNow = null, fails = 0;
  let wantShip = q.get('shipment'), chosen = false; // chosen: the driver (or the link) picked this load

  /* ---------- assistant widget ---------- */
  $('fab-ic').outerHTML = I('chat');
  $('aw-av').innerHTML = I('bot');
  $('hu-ic').outerHTML = I('headset');
  $('awx').innerHTML = I('x');
  $('ri').outerHTML = I('refresh');
  $('ro').innerHTML = `${I('lock')}Read-only · updated by the gate team`;
  const phone = new SH.Phone($('phone'), {
    voiceLang: 'en-IN',
    shipment: () => (chosen && shipId ? shipId : null),
    onturn: (t) => { $('down').hidden = true; if (trace) trace.render(t); refresh(); loadLens(); },
    onerror: (k) => {
      if (k === 'auth') $('auth').hidden = false;
      if (k === 'down') banner('<b>Can’t reach the service.</b> The message wasn’t delivered and nothing changed. Tap “retry” on the message: it resends with the same message id, so it can’t run twice.');
    },
  });
  const trace = LENS ? new SH.Trace($('trace')) : null;
  $('tracebox').hidden = !LENS;
  function openAw(on) {
    $('aw').hidden = !on;
    document.body.classList.toggle('aw-open', on);
    $('fab').setAttribute('aria-expanded', String(on));
    $('fab').setAttribute('aria-label', on ? 'Close the dispatch assistant' : 'Open the dispatch assistant');
    $('fab').innerHTML = (on ? I('x') : I('chat')) + (on ? '' : '<span class="badge-dot" aria-hidden="true"></span>');
    if (on) setTimeout(() => { const i = $('phone').querySelector('input'); if (i && innerWidth > 640) i.focus(); }, 50);
  }
  $('fab').onclick = () => openAw($('aw').hidden);
  $('awx').onclick = () => openAw(false);
  $('human').onclick = () => { openAw(true); phone.send('I want to talk to a person.', null, 'text'); };
  const chatQ = q.get('chat');
  openAw(chatQ === '1' || (chatQ !== '0' && innerWidth >= 1680));
  // Empty-state card in the chat: page copy, not a model reply (nothing is sent until the driver types).
  function hello() {
    const log = $('phone').querySelector('.wd-log');
    if (!log || log.children.length || !driver) return;
    log.innerHTML = `<div class="aw-hello"><div class="hi">${I('bot')}</div><b>Hi ${E(first(driver.name))}, how can we help?</b>Tell us when you will reach the gate, or ask about your dock slot. Code checks every slot against the live dock plan, and a person can take over at any time.</div>`;
  }
  function ask(text) { openAw(true); const i = $('phone').querySelector('input'); i.value = text; i.focus(); } // pre-filled, never sent

  /* ---------- helpers ---------- */
  const hhmm = (iso) => (iso ? T.hhmm(iso) : '--:--');
  const first = (name) => String(name || '').split(' ')[0];
  const ship = () => ships.find((s) => s.shipment_id === shipId) || ships[0] || null;
  function banner(html) { const d = $('down'); d.hidden = false; d.innerHTML = `<span class="g">!</span><div>${html}</div>`; }
  async function getJSON(url) {
    const r = await SH.api(url);
    if (r.status === 401) { $('auth').hidden = false; throw new Error('401'); }
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  }

  /* ---------- drivers ---------- */
  async function loadDrivers() {
    try { drivers = await getJSON('/api/drivers'); } catch (e) { banner('<b>Can’t load drivers.</b> Retrying…'); setTimeout(loadDrivers, 3000); return; }
    const sel = $('drv');
    sel.innerHTML = drivers.map((d) => `<option value="${E(d.driver_id)}">${E(d.name)} · ${E(d.driver_id)}</option>`).join('');
    const want = q.get('driver') || 'DRV006';
    const found = drivers.find((d) => d.driver_id === want);
    if (!found) wantShip = null; // the link's load belongs to the link's driver only
    pick((found || drivers[0] || {}).driver_id, true);
  }
  function pick(id, initial) {
    driver = drivers.find((d) => d.driver_id === id) || null;
    if (!driver) return;
    $('drv').value = id;
    if (!initial) wantShip = null;
    chosen = false;
    const u = new URL(location.href); u.searchParams.set('driver', id); if (!wantShip) u.searchParams.delete('shipment'); history.replaceState(null, '', u);
    SH.Shell.setTitle(`{greet}, ${first(driver.name)}`);
    document.title = `${driver.name} · Driver · SetuHaul`;
    ships = []; shipId = null; lensData = null;
    phone.setDriver(driver);
    hello();
    refresh();
  }
  $('drv').onchange = (e) => pick(e.target.value, false);
  $('refresh').onclick = () => { refresh(); loadLens(); };

  /* ---------- trip, appointment, journey (GET /api/shipments) ---------- */
  async function refresh() {
    if (!driver) return;
    const id = driver.driver_id;
    let body;
    try { body = await getJSON('/api/shipments?driver_id=' + encodeURIComponent(id)); }
    catch (e) {
      fails++; SH.Shell.live(false);
      if (fails >= 2 && e.message !== '401') banner(`<b>Can’t reach the service.</b> ${lastNow ? `Showing what was true at ${T.hms(lastNow)}.` : ''} Retrying every 3 s; nothing is booked from this screen.`);
      return;
    }
    if (!driver || driver.driver_id !== id) return; // the picker moved on
    fails = 0; lastNow = body.now; SH.clock.sync(body.now); SH.Shell.live(true, body.now);
    if ($('down').textContent.includes('Can’t reach')) $('down').hidden = true;
    const had = shipId;
    ships = body.shipments;
    if (wantShip && ships.find((s) => s.shipment_id === wantShip)) { shipId = wantShip; chosen = true; }
    wantShip = null;
    if (!ships.find((s) => s.shipment_id === shipId)) { shipId = ships.length ? ships[0].shipment_id : null; chosen = false; }
    render();
    updateChips();
    if (had !== shipId) loadLens();
  }

  function render() {
    const s = ship();
    renderLoads();
    if (!s) {
      $('trip').innerHTML = `<div><span class="ti">${I('truck')}</span><div class="tx"><div class="big">No live trip</div><div class="ln">${E(driver ? driver.name : '')} has no shipment in progress today.</div></div></div>`;
      $('appt').innerHTML = ''; $('steps').innerHTML = ''; $('queue').hidden = true; kpis(null); return;
    }
    const late = s.delay_min;
    const lateChip = late == null ? '' : late > 5 ? `<span class="chip-late">+${late} min late</span>` : late < -5 ? `<span class="chip-late ok">${-late} min early</span>` : '<span class="chip-late ok">On time</span>';
    $('trip').innerHTML = `
      <div><span class="ti app">${I('user')}</span><div class="tx"><div class="big">${E(s.driver.name)} <span class="tag">${E(s.driver.driver_id)}</span></div><div class="ln">${E(s.driver.home_base_city || '')}</div><div class="ln">${E(s.driver.phone)}</div></div></div>
      <div><span class="ti blue">${I('truck')}</span><div class="tx"><div class="big">${E(s.vehicle.registration)} <span class="tag blue">${E(s.vehicle.type)}</span></div><div class="ln">Cargo: <b>${E(s.cargo.product_category)}</b></div><div class="ln">${(s.cargo.load_weight_kg / 1000).toFixed(1)} t${s.cargo.pallet_count ? ` · ${s.cargo.pallet_count} pallets` : ''}${s.cargo.temperature_control_required ? ' · cold chain' : ''}</div></div></div>
      <div><span class="ti green">${I('pin')}</span><div class="tx"><div class="ln"><span class="tag grey">${E(s.shipment_id)}</span></div><div class="fac" title="${E(s.facility.name)}">${E(s.facility.name)}</div><div class="ln">Gate hours: <b>${E(s.facility.open_time)} – ${E(s.facility.close_time)}</b></div></div></div>
      <div><div class="eta"><span class="k">Planned ETA</span><span class="v">${hhmm(s.planned_eta)}</span><span class="s">Latest: <b>${hhmm(s.latest_eta || s.planned_eta)}</b></span><span class="s" style="text-align:right">Unload ~${E(s.expected_unload_min)} min</span><span class="chips">${lateChip}<span class="chip-soft">${E(s.priority)} priority</span></span></div></div>`;
    renderAppt(s);
    renderJourney(s);
    kpis(s);
  }

  function renderLoads() {
    const box = $('loads');
    box.hidden = ships.length < 2;
    if (ships.length < 2) return;
    box.innerHTML = `<span class="lbl">Your loads today</span><div class="seg" role="group" aria-label="Your loads">${ships.map((s) => `<button type="button" data-id="${E(s.shipment_id)}" aria-pressed="${s.shipment_id === shipId}">${E(s.shipment_id)} · ${E(s.facility.city)}</button>`).join('')}</div>`;
    box.querySelectorAll('button').forEach((b) => { b.onclick = () => { shipId = b.dataset.id; chosen = true; lensData = null; const u = new URL(location.href); u.searchParams.set('shipment', shipId); history.replaceState(null, '', u); render(); updateChips(); loadLens(); }; });
  }

  function renderAppt(s) {
    const a = s.appointment, h = s.hold, el = $('appt');
    const eta = s.latest_eta || s.planned_eta;
    const moving = s.journey.stage === 'IN_TRANSIT' || s.journey.stage === 'ASSIGNED';
    if (h) {
      el.innerHTML = `<div class="appt HELD"><span class="ai">${I('clock')}</span><div class="at"><b>Slot held for you · ${E(h.dock_code)} at ${hhmm(h.start)}</b><div class="w">Not booked yet. Reply <b>YES</b> in the assistant to book it · held until ${hhmm(h.expires_at)} <span class="ttl" data-exp="${E(h.expires_at)}">–:––</span></div>${a ? `<div class="sec">Current booking: ${E(a.dock_code)} ${hhmm(a.start)} (${E(a.status.replace(/_/g, ' ').toLowerCase())}) stays until you say YES.</div>` : ''}</div><span class="as">HELD · NOT BOOKED</span></div>`;
      tick(); return;
    }
    if (a) {
      const pending = a.status === 'PENDING_CONFIRMATION';
      const n = SH.clock.now();
      const gone = moving && n != null && T.ms(a.end) <= n;
      const after = !gone && moving && eta && T.ms(eta) > T.ms(a.start);
      el.innerHTML = `<div class="appt ${pending ? 'PENDING' : 'CONFIRMED'}"><span class="ai">${I(pending ? 'clock' : 'check')}</span><div class="at"><b>Dock appointment ${pending ? 'pending confirmation' : 'confirmed'} · ${E(a.dock_code)}</b><div class="w">${I('clock')}${hhmm(a.start)} – ${hhmm(a.end)} · ${E(a.appointment_id)}</div>${gone ? '<div class="note">This slot has already ended and you have not checked in. Ask the assistant for a new slot.</div>' : ''}${after ? `<div class="note">Your latest ETA (${hhmm(eta)}) is after this slot starts (${hhmm(a.start)}). Ask the assistant for a new slot.</div>` : ''}</div><span class="as">${pending ? 'PENDING' : 'CONFIRMED'}</span></div>`;
      return;
    }
    el.innerHTML = `<div class="appt NONE"><span class="ai">${I('cal')}</span><div class="at"><b>No dock appointment yet</b><div class="w">Tell the assistant when you will reach the gate and it will find a slot that fits.</div></div><button class="btn sm" type="button" id="askslot">Ask the assistant</button></div>`;
    $('askslot').onclick = () => { openAw(true); };
  }

  function renderJourney(s) {
    $('jsub').textContent = `Destination hub: ${s.facility.name}`;
    const j = s.journey, order = j.steps.map((x) => x.key);
    const idx = order.indexOf(j.stage);
    const steps = j.steps.map((st, i) => {
      const cls = j.stage === 'CANCELLED' ? '' : (j.stage === 'DONE' || i < idx) ? 'done' : i === idx ? 'now' : '';
      return `<div class="step ${cls}"><span class="si">${I(STEP_IC[st.key])}</span><span class="sl">${E(st.label)}</span><span class="st">${st.at ? hhmm(st.at) : cls === 'now' ? 'now' : ''}</span></div>`;
    }).join('');
    const pct = j.stage === 'DONE' ? 80 : idx > 0 ? idx * 20 : 0;
    $('steps').innerHTML = `<span class="bar" style="--done:${pct}%"></span>${steps}`;
    const c = s.checkin, qd = $('queue');
    qd.hidden = false;
    if (j.stage === 'CANCELLED') qd.innerHTML = `${I('alert')}<span><b>Shipment cancelled.</b> No dock is needed for this load.</span>`;
    else if (c && c.queue_state) qd.innerHTML = `${I('yard')}<span><b>Queue status:</b> ${E(QUEUE[c.queue_state] || c.queue_state)}${c.queue_position ? ` Position <b>${E(c.queue_position)}</b>.` : ''}</span>`;
    else if (j.stage === 'ASSIGNED') qd.innerHTML = `${I('cal')}<span><b>Queue status:</b> Not departed yet. Planned arrival ${hhmm(s.planned_eta)}.</span>`;
    else qd.innerHTML = `${I('nav')}<span><b>Queue status:</b> On the road. Gate open ${E(s.facility.open_time)} – ${E(s.facility.close_time)}.</span>`;
  }

  function kpis(s) {
    const tile = (value, label, foot, cls) => `<div class="kpi"><div class="value ${cls || ''}">${value}</div><div class="label">${E(label)}</div>${foot ? `<div class="foot">${E(foot)}</div>` : ''}</div>`;
    if (!s) { $('kpis').innerHTML = tile('–', 'Trip status', 'no live trip') + tile('–', 'ETA vs plan') + tile('–', 'Dock appointment') + tile('–', 'Slots that fit'); return; }
    const late = s.delay_min;
    const eta = late == null ? tile('–', 'ETA vs plan') : late > 5 ? tile(`+${late}<small>min</small>`, 'ETA vs plan', `latest ${hhmm(s.latest_eta)} · planned ${hhmm(s.planned_eta)}`, 'late') : tile('On time', 'ETA vs plan', `latest ${hhmm(s.latest_eta || s.planned_eta)}`, 'ok');
    const appt = s.hold ? tile(`${E(s.hold.dock_code)} · ${hhmm(s.hold.start)}`, 'Dock appointment', `held until ${hhmm(s.hold.expires_at)}, not booked`, 'warn')
      : s.appointment ? tile(`${E(s.appointment.dock_code)} · ${hhmm(s.appointment.start)}`, 'Dock appointment', s.appointment.status.replace(/_/g, ' ').toLowerCase())
      : tile('None', 'Dock appointment', 'ask the assistant for a slot');
    const c = lensData && lensData.shipment_id === s.shipment_id ? lensData.counts : null;
    const fit = c ? tile(String(c.feasible), 'Slots that fit', `code checked ${c.checked} slots${c.needs_approval ? ` · ${c.needs_approval} need a person` : ''}`) : tile('–', 'Slots that fit', 'loading code’s verdicts');
    $('kpis').innerHTML = tile(E(STAGE[s.journey.stage] || s.journey.stage), 'Trip status', `${s.status.replace(/_/g, ' ').toLowerCase()} · ${s.shipment_id}`) + eta + appt + fit;
  }

  /* ---------- slots (GET /api/feasibility, code's verdicts) ---------- */
  async function loadLens() {
    const s = ship();
    if (!s) { $('slots').innerHTML = ''; $('hours').hidden = true; return; }
    const id = s.shipment_id;
    try {
      const [lens, docks] = await Promise.all([
        getJSON('/api/feasibility?shipment_id=' + encodeURIComponent(id)),
        docksByFac[s.facility.facility_id] ? Promise.resolve(docksByFac[s.facility.facility_id]) : getJSON('/api/board?facility_id=' + encodeURIComponent(s.facility.facility_id)).then((b) => b.docks),
      ]);
      if (!ship() || ship().shipment_id !== id) return;
      docksByFac[s.facility.facility_id] = docks;
      lensData = lens;
    } catch (e) {
      if (e.message !== '401') $('slots').innerHTML = '<p class="muted">Code’s verdicts are not available right now. Your appointment above is unchanged.</p>';
      return;
    }
    renderSlots(); kpis(ship());
  }

  function renderSlots() {
    const s = ship(), L = lensData;
    if (!s || !L) return;
    const docks = docksByFac[s.facility.facility_id] || [];
    const type = Object.fromEntries(docks.map((d) => [d.dock_code, DOCK_TYPE[d.dock_type] || d.dock_type]));
    const e = L.eta_used || {};
    $('hours').hidden = false;
    $('hours').innerHTML = `${I('clock')}<span>Open hours <b>${E(s.facility.open_time)} – ${E(s.facility.close_time)}</b></span><span class="sep"></span><span>Your ETA <b>${E(e.time || '--:--')}</b> (${e.source === 'thread' ? 'from your chat' : 'from your latest update'})</span><span class="sep"></span><span><b>${L.counts.feasible}</b> fit · <b>${L.counts.needs_approval}</b> need a person · <b>${L.counts.refused}</b> refused · <b>${L.counts.past}</b> past</span>`;
    const why = (v) => (v.reasons || []).map((r) => WORDS[r] || r.replace(/_/g, ' ').toLowerCase()).join('; ');
    if (mode === 'fit') {
      const fit = L.slots.filter((v) => !v.past && (v.verdict === 'FEASIBLE' || v.verdict === 'NEEDS_APPROVAL')).sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : a.dock_code < b.dock_code ? -1 : 1));
      if (!fit.length) { $('slots').innerHTML = '<p class="muted">No open slot fits your truck right now. Ask the assistant: when code finds nothing safe, it hands you to a person at the facility.</p>'; return; }
      const shown = fit.slice(0, 8);
      $('slots').innerHTML = `<div class="slots">${shown.map((v) => `<div class="sc${v.offered_rank ? ' offered' : ''}">${v.offered_rank ? `<span class="rank">Option ${v.offered_rank} in your chat</span>` : ''}
        <div class="r1"><div><div class="dk">${E(v.dock_code)}</div><div class="ty">${E(type[v.dock_code] || '')}</div></div>${v.verdict === 'FEASIBLE' ? '<span class="pill sm ok">Fits</span>' : '<span class="pill sm warn">Needs a person</span>'}</div>
        <div class="tm">${hhmm(v.start)} – ${hhmm(v.end)}</div>
        <div class="gb">Reach the gate by <b>${hhmm(v.report_by)}</b></div>
        <button class="btn sm ask" type="button" data-ask="${E(v.dock_code)} ${hhmm(v.start)}">Ask for this slot</button></div>`).join('')}</div>${fit.length > shown.length ? `<p class="muted" style="margin-top:12px">${fit.length - shown.length} more later today. Switch to “All docks” to see every slot.</p>` : ''}`;
      $('slots').querySelectorAll('[data-ask]').forEach((b) => { b.onclick = () => ask(`Can I get ${b.dataset.ask} at ${s.facility.city}?`); });
      return;
    }
    const by = new Map();
    for (const v of L.slots) { if (!by.has(v.dock_code)) by.set(v.dock_code, []); by.get(v.dock_code).push(v); }
    $('slots').innerHTML = `<div class="docks-grid">${[...by.entries()].sort().map(([dk, list]) => `<div class="dg"><div class="r1"><b>${E(dk)}</b><span class="faint" style="font-size:12px;font-weight:600;letter-spacing:.06em">${E((type[dk] || '').toUpperCase())}</span></div><div class="chips">${list.sort((a, b) => (a.start < b.start ? -1 : 1)).map((v) => `<span class="vchip ${v.past ? 'PAST' : E(v.verdict)}" title="${E(`${dk} ${hhmm(v.start)}: ${v.past ? 'past' : v.verdict === 'FEASIBLE' ? 'fits your truck' : v.verdict === 'NEEDS_APPROVAL' ? 'needs a person to approve' : why(v)}`)}">${hhmm(v.start)}</span>`).join('')}</div></div>`).join('')}</div><div class="legend" style="margin-top:14px"><span class="vchip FEASIBLE">fits</span><span class="vchip NEEDS_APPROVAL">needs a person</span><span class="vchip INFEASIBLE">refused (hover for why)</span><span class="vchip PAST">past</span></div>`;
  }
  document.querySelectorAll('[data-mode]').forEach((b) => { b.onclick = () => { mode = b.dataset.mode; document.querySelectorAll('[data-mode]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); renderSlots(); }; });

  /* ---------- hold countdown (code expires the hold, this only counts) ---------- */
  function tick() {
    const n = SH.clock.now(); if (n == null) return;
    for (const t of document.querySelectorAll('.appt .ttl[data-exp]')) { const left = T.ms(t.dataset.exp) - n; t.textContent = left > 0 ? T.mmss(left) : '0:00…'; }
  }
  setInterval(tick, 250);

  /* ---------- coordinator messages (D26, GET /api/driver/messages) ----------
     A person on /cases may message the driver or book a slot for them; code's confirmation and any
     coordinator message appear in the assistant within a few seconds, read-only. */
  async function pollCoordinator() {
    if (!driver) return;
    const id = driver.driver_id;
    let b;
    try { b = await getJSON('/api/driver/messages?driver_id=' + encodeURIComponent(id)); } catch (e) { return; }
    if (!driver || driver.driver_id !== id) return; // switched driver meanwhile
    if (phone.coordinator(b.messages)) { openAw(true); refresh(); loadLens(); }
  }

  let n = 0;
  setInterval(() => { refresh(); pollCoordinator(); if (++n % 2 === 0) loadLens(); }, 3000);
  loadDrivers();
})();
