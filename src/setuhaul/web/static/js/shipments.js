/* Shipments (round 4, D24): a table of today's loads. Every cell comes from
   GET /api/shipments (stored rows); the KPI tiles count those same rows. A row opens
   /timeline?shipment_id=… Round 5 (D25): "Plan new shipment" opens a form that creates one through
   POST /api/shipments (below). No cancel or slot change here. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), E = SH.esc, T = SH.time, I = SH.icon;
  const AT_FACILITY = new Set(['AT_GATE', 'IN_YARD', 'UNLOADING']);
  let scope = 'active', rows = [], fails = 0, lastNow = null, justMade = null;
  $('ri').outerHTML = I('refresh');

  const hhmm = (iso) => (iso ? T.hhmm(iso) : '--:--');
  function appt(s) {
    if (s.hold) return `<span class="tag" style="background:var(--held-bg);color:var(--held-fg)">HELD</span>${E(s.hold.dock_code)} ${hhmm(s.hold.start)}`;
    if (s.appointment) return `<span class="tag ${s.appointment.status === 'CONFIRMED' || s.appointment.status === 'IN_PROGRESS' ? 'blue' : 'grey'}">${E(s.appointment.dock_code)}</span>${hhmm(s.appointment.start)}–${hhmm(s.appointment.end)}`;
    return '<span class="faint">none</span>';
  }
  function render() {
    const needle = $('q').value.trim().toLowerCase();
    const list = rows.filter((s) => !needle || [s.shipment_id, s.order_reference, s.driver.name, s.driver.driver_id, s.vehicle.registration, s.facility.name, s.status, s.appointment && s.appointment.dock_code].join(' ').toLowerCase().includes(needle));
    $('n').textContent = list.length;
    $('th').firstChild.textContent = scope === 'active' ? 'Active shipments ' : 'All shipments today ';
    $('tsub').textContent = scope === 'active' ? 'Live loads that are not completed or cancelled. Select a row to see how its booking happened.' : 'Every load in today’s plan, including completed and cancelled ones.';
    if (!list.length) { $('rows').innerHTML = `<tr><td colspan="8" class="empty">${needle ? 'No shipment matches that filter.' : 'No shipments.'}</td></tr>`; return; }
    $('rows').innerHTML = list.map((s) => {
      const done = s.status === 'COMPLETED';
      const alert = s.hold || (s.delay_min != null && s.delay_min > 15 && !done && s.status !== 'CANCELLED');
      const late = s.delay_min != null && s.delay_min > 5 && !done && s.status !== 'CANCELLED';
      return `<tr tabindex="0"${s.shipment_id === justMade ? ' class="just-made"' : ''} data-id="${E(s.shipment_id)}" aria-label="${E(s.shipment_id)}, ${E(s.status)}, open its timeline">
        <td class="st"><span class="sti${done ? ' ok' : ''}" title="${done ? 'completed' : late ? `running ${s.delay_min} min late` : 'on plan'}">${I(done ? 'check' : 'clock')}${alert ? '<span class="alert"></span>' : ''}</span></td>
        <td><span class="id">${E(s.shipment_id)}</span><span class="sm">${E(s.order_reference)} · ${E(s.cargo.product_category)}</span></td>
        <td class="dest hide-m">${E(s.facility.name.replace(/^SetuHaul /, ''))}<span class="sm">from ${E(s.origin.city)}</span></td>
        <td><span class="eta">${hhmm(s.latest_eta || s.planned_eta)}</span>${late ? `<span class="sm late">+${s.delay_min} min · planned ${hhmm(s.planned_eta)}</span>` : `<span class="sm">planned ${hhmm(s.planned_eta)}</span>`}</td>
        <td><span class="pill ${E(s.status)}">${E(s.status)}</span></td>
        <td>${E(s.driver.name)}<span class="sm">${E(s.driver.driver_id)}</span></td>
        <td class="hide-m">${E(s.vehicle.registration)}<span class="sm">${E(s.vehicle.type)}</span></td>
        <td class="ap">${appt(s)}</td></tr>`;
    }).join('');
  }
  function kpis(body) {
    const all = body.shipments;
    const tile = (v, label, foot) => `<div class="kpi"><div class="value">${v}</div><div class="label">${E(label)}</div><div class="foot">${E(foot)}</div></div>`;
    const road = all.filter((s) => s.journey.stage === 'IN_TRANSIT').length;
    const here = all.filter((s) => AT_FACILITY.has(s.journey.stage)).length;
    const live = all.filter((s) => s.status !== 'COMPLETED' && s.status !== 'CANCELLED');
    const booked = live.filter((s) => s.appointment).length;
    const late = live.filter((s) => s.delay_min != null && s.delay_min > 5 && s.journey.stage === 'IN_TRANSIT').length;
    $('kpis').innerHTML = tile(all.length, 'Loads today', `${live.length} active · ${all.length - live.length} completed or cancelled`) +
      tile(road, 'On the road', `${late} running late`) +
      tile(here, 'At the facility', 'at the gate, in the yard or unloading') +
      tile(live.length ? `${Math.round((booked / live.length) * 100)}%` : '–', 'With a dock appointment', `${booked} of ${live.length} active loads`);
  }
  async function load() {
    let all, body;
    try {
      const [ra, rs] = await Promise.all([SH.api('/api/shipments?scope=all'), scope === 'all' ? null : SH.api('/api/shipments?scope=active')]);
      if (ra.status === 401) { $('auth').hidden = false; return; }
      if (!ra.ok || (rs && !rs.ok)) throw new Error('HTTP');
      all = await ra.json(); body = rs ? await rs.json() : all;
    } catch (e) {
      fails++; SH.Shell.live(false);
      if (fails >= 2) { $('stale').hidden = false; $('stale').innerHTML = `<span class="g">!</span><div><b>Can’t reach the service.</b> ${lastNow ? `Showing rows as of ${T.hms(lastNow)}.` : ''} Retrying every 5 s.</div>`; }
      return;
    }
    fails = 0; $('stale').hidden = true; lastNow = body.now; SH.Shell.live(true, body.now);
    rows = body.shipments; kpis(all); render();
  }
  $('rows').addEventListener('click', (e) => { const tr = e.target.closest('tr[data-id]'); if (tr) location.href = '/timeline?shipment_id=' + encodeURIComponent(tr.dataset.id); });
  $('rows').addEventListener('keydown', (e) => { const tr = e.target.closest('tr[data-id]'); if (tr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); location.href = '/timeline?shipment_id=' + encodeURIComponent(tr.dataset.id); } });
  document.querySelectorAll('[data-scope]').forEach((b) => { b.onclick = () => { scope = b.dataset.scope; document.querySelectorAll('[data-scope]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); load(); }; });
  $('q').addEventListener('input', render);
  $('refresh').onclick = load;

  /* ---------- Plan new shipment (round 5, D25) ----------
     GET /api/shipments/form → pick lists and the server clock. POST /api/shipments with one
     Idempotency-Key per form open: a double click or a retry returns the same shipment. The
     browser only helps (vehicle filter, REEFER ↔ temperature, default times); code re-checks every
     field and answers 422 {errors: {field: message}}, shown under each field. Success: toast, the
     new row in the table, then /timeline?shipment_id=…  D29: the answer's `booking` says which slot
     code booked for the planned ETA, or that a person has the case; the toast says so. */
  let opts = null, planKey = null, busy = false;
  const OTHER = '__other__';
  const pad = (n) => String(n).padStart(2, '0');
  const fmt = (m) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
  const mins = (hhmm) => { const p = /^(\d{2}):(\d{2})$/.exec(hhmm || ''); return p ? +p[1] * 60 + +p[2] : null; };
  const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : 'k-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12));
  $('pi').outerHTML = I('plus');

  function fac() { return (opts && opts.facilities.find((f) => f.facility_id === $('f-fac').value)) || null; }
  function driver() { return (opts && opts.drivers.find((d) => d.driver_id === $('f-drv').value)) || null; }

  function fillStatic() {
    $('f-fac').innerHTML = opts.facilities.map((f) => `<option value="${E(f.facility_id)}">${E(f.facility_name)}</option>`).join('');
    $('f-fac').value = opts.facilities.some((f) => f.facility_id === 'FAC-JAI-01') ? 'FAC-JAI-01' : (opts.facilities[0] || {}).facility_id;
    $('f-origin').innerHTML = opts.origins.map((o, i) => `<option value="${i}">${E(o.name)} · ${E(o.city)}</option>`).join('') + `<option value="${OTHER}">Another origin…</option>`;
    $('dl-cust').innerHTML = opts.customers.map((c) => `<option value="${E(c)}"></option>`).join('');
    $('dl-prod').innerHTML = opts.product_categories.map((c) => `<option value="${E(c)}"></option>`).join('');
    $('f-dock').innerHTML = opts.dock_types.map((d) => `<option value="${E(d)}">${E(d)}</option>`).join('');
    $('f-prio').innerHTML = opts.priorities.map((p) => `<option value="${E(p)}">${E(p.charAt(0) + p.slice(1).toLowerCase())}</option>`).join('');
  }

  /* Driver list. D29: a REEFER load lists only drivers whose carrier has a refrigerated truck that
     carries the weight (reefer_capacity_kg from the form API); POST re-checks the vehicle. */
  function drivers() {
    const sel = $('f-drv'), was = sel.value, kg = +$('f-kg').value || 0, reefer = $('f-dock').value === 'REEFER';
    const ok = (d) => !reefer || d.reefer_capacity_kg >= kg;
    // Recommended first: a driver with no other live load is identified without a question (D15).
    const sorted = opts.drivers.slice().sort((a, b) => (a.driver_id < b.driver_id ? -1 : 1)).filter(ok);
    const free = sorted.filter((d) => d.live_loads === 0), busyD = sorted.filter((d) => d.live_loads > 0);
    const opt = (d) => `<option value="${E(d.driver_id)}">${E(d.name)} · ${E(d.driver_id)} · ${E(d.carrier_name)}${d.live_loads ? ` · ${d.live_loads} live load${d.live_loads > 1 ? 's' : ''}` : ''}</option>`;
    sel.innerHTML = `<option value="">${sorted.length ? 'Select driver…' : 'No driver’s carrier has a refrigerated truck for this weight'}</option>` +
      (free.length ? `<optgroup label="No other live load (recommended)">${free.map(opt).join('')}</optgroup>` : '') +
      (busyD.length ? `<optgroup label="Already driving a live load">${busyD.map(opt).join('')}</optgroup>` : '');
    sel.value = sorted.some((d) => d.driver_id === was) ? was : '';
    $('f-drv-n').textContent = reefer ? `Showing ${sorted.length} of ${opts.drivers.length} drivers: those whose carrier has a refrigerated truck for ${kg ? kg.toLocaleString('en-IN') + ' kg' : 'the load'}.` : '';
  }

  function reset() {
    planKey = newKey();
    $('plan-form').reset();
    fillStatic();
    $('f-ref').value = 'Generated by code';
    $('f-origin-other').hidden = true;
    $('f-kg').value = 9000; $('f-unl').value = opts.defaults.expected_unload_min;
    $('f-dock').value = opts.defaults.required_dock_type; $('f-prio').value = opts.defaults.priority_code;
    $('f-temp').checked = false;
    const now = mins(T.hhmm(opts.now));
    const day = SH.shortDate ? SH.shortDate(opts.now) : opts.now.slice(0, 10);
    $('f-day').textContent = `(today, ${day})`; $('f-day2').textContent = `(today, ${day})`;
    const f = fac(), close = f ? mins(f.close_time) : 22 * 60;
    const dep = Math.ceil((now + 15) / 15) * 15;
    const eta = Math.min(dep + 180, close);
    $('f-dep').value = fmt(Math.min(dep, 23 * 60 + 45)); $('f-eta').value = fmt(eta);
    clearErrors(); drivers(); vehicles(); hints();
  }

  function vehicles() {
    const d = driver(), sel = $('f-veh'), kg = +$('f-kg').value || 0, reefer = $('f-dock').value === 'REEFER';
    if (!d) { sel.disabled = true; sel.innerHTML = '<option value="">Select a driver first…</option>'; $('f-veh-h').textContent = ''; return; }
    const mine = opts.vehicles.filter((v) => v.carrier_id === d.carrier_id);
    const fits = mine.filter((v) => v.capacity_kg >= kg && (!reefer || v.refrigerated));
    const was = sel.value;
    sel.disabled = false;
    sel.innerHTML = fits.length
      ? fits.map((v) => `<option value="${E(v.vehicle_id)}">${E(v.registration)} · ${E(v.type)} · up to ${v.capacity_kg.toLocaleString('en-IN')} kg${v.refrigerated ? ' · reefer' : ''}</option>`).join('')
      : '<option value="">No vehicle of this carrier fits the load</option>';
    if (fits.some((v) => v.vehicle_id === was)) sel.value = was;
    $('f-veh-h').textContent = `${d.carrier_name}: ${fits.length} of ${mine.length} vehicles carry ${kg ? kg.toLocaleString('en-IN') + ' kg' : 'the load'}${reefer ? ' chilled' : ''}.`;
  }

  function hints() {
    const d = driver(), f = fac();
    $('f-drv-h').textContent = !d ? '' : d.live_loads === 0
      ? 'No other live load: the assistant finds this shipment without asking.'
      : `${d.driver_id} already has ${d.live_loads} live load${d.live_loads > 1 ? 's' : ''}. The driver app passes the load you open to the assistant; a driver with no other live load is simplest.`;
    $('f-eta-h').textContent = f ? `Gate hours ${f.open_time}–${f.close_time}; after ${T.hhmm(opts.now)} (server clock).` : '';
  }

  // REEFER ↔ temperature control, both ways (code enforces the same rule).
  const refit = () => { drivers(); vehicles(); hints(); };
  $('f-dock').addEventListener('change', () => { $('f-temp').checked = $('f-dock').value === 'REEFER'; refit(); });
  $('f-temp').addEventListener('change', () => { if ($('f-temp').checked) $('f-dock').value = 'REEFER'; else if ($('f-dock').value === 'REEFER') $('f-dock').value = 'STANDARD'; refit(); });
  $('f-drv').addEventListener('change', () => { vehicles(); hints(); });
  $('f-kg').addEventListener('input', refit);
  $('f-fac').addEventListener('change', hints);
  $('f-origin').addEventListener('change', () => { $('f-origin-other').hidden = $('f-origin').value !== OTHER; });

  function clearErrors() {
    document.querySelectorAll('#plan-form .fld').forEach((f) => { delete f.dataset.bad; const e = f.querySelector('.ferr'); if (e) e.textContent = ''; });
    $('plan-err').hidden = true;
  }
  function showErrors(errors) {
    let first = null;
    const flds = [...document.querySelectorAll('#plan-form .fld[data-f]')];
    const rest = [];
    for (const [field, msg] of Object.entries(errors)) {
      const fld = flds.find((f) => f.dataset.f.split(' ').includes(field));
      if (!fld) { rest.push(`${field}: ${msg}`); continue; }
      fld.dataset.bad = '1';
      const e = fld.querySelector('.ferr'); e.textContent = e.textContent ? e.textContent + ' ' + msg : msg;
      first = first || fld;
    }
    if (rest.length) { $('plan-err').hidden = false; $('plan-err').innerHTML = `<span class="g">!</span><div>${rest.map(E).join('<br>')}</div>`; }
    const target = first ? first.querySelector('input:not([readonly]),select') : null;
    if (target) target.focus();
  }

  function body() {
    const o = $('f-origin').value;
    const origin = o === OTHER ? { name: $('f-oname').value, city: $('f-ocity').value } : opts.origins[+o] || { name: '', city: '' };
    const pal = $('f-pal').value.trim();
    const num = (v) => (/^\d+$/.test(String(v).trim()) ? +v : v);
    return {
      customer_name: $('f-cust').value, origin_name: origin.name, origin_city: origin.city,
      destination_facility_id: $('f-fac').value, product_category: $('f-prod').value,
      load_weight_kg: num($('f-kg').value), pallet_count: pal === '' ? null : num(pal),
      required_dock_type: $('f-dock').value, temperature_control_required: $('f-temp').checked,
      priority_code: $('f-prio').value, driver_id: $('f-drv').value, vehicle_id: $('f-veh').value,
      planned_departure: $('f-dep').value, planned_eta: $('f-eta').value, expected_unload_min: num($('f-unl').value),
    };
  }

  let lastFocus = null;
  async function openPlan() {
    lastFocus = document.activeElement;
    try {
      const r = await SH.api('/api/shipments/form');
      if (r.status === 401) { $('auth').hidden = false; return; }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      opts = await r.json();
    } catch (e) { toast('Can’t load the form right now. Nothing was created.', false); return; }
    reset();
    $('plan').hidden = false; document.body.style.overflow = 'hidden';
    setTimeout(() => $('f-cust').focus(), 30);
  }
  function closePlan() { $('plan').hidden = true; document.body.style.overflow = ''; if (lastFocus) lastFocus.focus(); }
  $('plan-open').onclick = openPlan;
  $('plan-x').onclick = closePlan;
  $('plan').addEventListener('click', (e) => { if (e.target === $('plan')) closePlan(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('plan').hidden && !busy) closePlan(); });

  let toastT = null;
  function toast(text, ok = true) {
    const t = $('toast'); t.innerHTML = (ok ? I('check') : I('alert')) + `<span>${E(text)}</span>`; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 4000);
  }

  $('plan-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (busy) return;
    clearErrors();
    busy = true; $('plan-go').disabled = true; $('plan-go').textContent = 'Creating…';
    let r, out;
    try {
      r = await SH.api('/api/shipments', { method: 'POST', headers: { 'content-type': 'application/json', 'Idempotency-Key': planKey }, body: JSON.stringify(body()) });
      out = await r.json();
    } catch (err) {
      busy = false; $('plan-go').disabled = false; $('plan-go').textContent = 'Create shipment';
      $('plan-err').hidden = false; $('plan-err').innerHTML = '<span class="g">!</span><div><b>Can’t reach the service.</b> Press Create again: it resends with the same key, so it can’t create two shipments.</div>';
      return;
    }
    busy = false; $('plan-go').disabled = false; $('plan-go').textContent = 'Create shipment';
    if (r.status === 401) { $('auth').hidden = false; return; }
    if (r.status === 422) { showErrors(out.errors || {}); return; }
    if (!r.ok) { $('plan-err').hidden = false; $('plan-err').innerHTML = `<span class="g">!</span><div>${E(out.error || 'Something went wrong. Nothing was created.')}</div>`; return; }
    justMade = out.shipment_id;
    $('f-ref').value = out.order_reference;
    const b = out.booking || {};
    toast(b.status === 'BOOKED'
      ? `Shipment ${out.shipment_id} created · booked ${b.dock_code} ${T.hhmm(b.slot_start)}, gate by ${T.hhmm(b.report_by)}`
      : `Shipment ${out.shipment_id} created · no slot fits its ETA, a person has the case on /cases`, b.status === 'BOOKED');
    await load();
    closePlan();
    const tr = document.querySelector(`tr[data-id="${CSS.escape(out.shipment_id)}"]`);
    if (tr) tr.scrollIntoView({ block: 'center', behavior: 'smooth' });
    setTimeout(() => { location.href = out.timeline_url; }, 1400);
  });

  load(); setInterval(load, 5000);
})();
