/* Shipments (round 4, D24): a read-only table of today's loads. Every cell comes from
   GET /api/shipments (stored rows); the KPI tiles count those same rows. A row opens
   /timeline?shipment_id=… No cancel, slot change or planning here: those are a later round. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), E = SH.esc, T = SH.time, I = SH.icon;
  const AT_FACILITY = new Set(['AT_GATE', 'IN_YARD', 'UNLOADING']);
  let scope = 'active', rows = [], fails = 0, lastNow = null;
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
      return `<tr tabindex="0" data-id="${E(s.shipment_id)}" aria-label="${E(s.shipment_id)}, ${E(s.status)}, open its timeline">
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
  load(); setInterval(load, 5000);
})();
