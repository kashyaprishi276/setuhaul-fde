/* /analytics (round 3 WP2, D20): Overview and Integrity tabs, filled from
   GET /api/analytics/overview and /api/analytics/integrity. Read-only; vanilla JS, no build step.
   Rule for this page: no number is drawn without its source. Every figure comes from a metric
   object and is printed with metric.source (hover title + visible footnote); figures from a past
   test file carry the caption "recorded run". The only clock is the server's as_of. */
(function () {
  'use strict';

  const RECORDED = 'recorded run';
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const hhmm = (iso) => (iso ? iso.slice(11, 16) : '--:--');
  const fmt = (v) => (v === null || v === undefined ? '–' : String(v));
  const pct = (x) => (x === null || x === undefined ? '–' : Math.round(x * 100) + '%');
  const plural = (n, one, many) => (n === 1 ? one : many || one + 's');
  const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  // ---------------------------------------------------------------- theme (same key as SH.theme)
  (function theme() {
    const root = document.documentElement;
    const forced = new URLSearchParams(location.search).get('theme');
    if (forced === 'light' || forced === 'dark') root.dataset.theme = forced;
    else { try { const t = localStorage.getItem('sh-theme'); if (t) root.dataset.theme = t; } catch (e) { /* private mode */ } }
    // the switch itself is the portal shell's (shell.js)
  })();

  // ---------------------------------------------------------------- source-bound pieces

  // Caption for a metric: "live · working database" or "recorded run · eval/results/…".
  function kindBadge(m) {
    const word = m.kind === 'recorded' ? RECORDED : 'live';
    return `<span class="kind" title="${esc(m.label_kind)}"><span class="badge">${word}</span></span>`;
  }
  // Hover text for any figure: label, definition, and where it comes from.
  function tip(m) {
    return esc([m.label, m.definition, 'Source: ' + m.source, m.label_kind].filter(Boolean).join('\n'));
  }
  function srcLine(...ms) {
    const seen = [...new Set(ms.filter(Boolean).map((m) => m.source))];
    return `<div class="src">${seen.map((s) => `<code>${esc(s)}</code>`).join(' · ')}</div>`;
  }
  function valueOf(m, outOf) {
    if (m.value === null || m.value === undefined) return '<span title="source file not in this build">–</span>';
    const den = outOf !== false && m.denominator !== undefined && m.denominator !== null ? `<small>of ${esc(m.denominator)}</small>` : '';
    return `${esc(m.value)}${den}`;
  }
  function tile(m, note, opts) {
    const o = opts || {};
    return `<div class="kpi${o.hero ? ' hero' : ''}" title="${tip(m)}">
      <div class="label">${esc(o.label || m.label)}${kindBadge(m)}</div>
      <div class="value">${valueOf(m, o.outOf)}</div>
      ${note ? `<div class="note">${note}</div>` : ''}
      <div class="foot">${o.foot ? o.foot + ' · ' : ''}Source: <code>${esc(m.source)}</code></div>
    </div>`;
  }
  function seg(parts, label) {
    const total = parts.reduce((a, p) => a + p.n, 0) || 1;
    const spans = parts.filter((p) => p.n > 0).map((p) =>
      `<span class="${p.on ? 'on' : ''}" style="flex:${p.n}" title="${esc(p.label)}: ${p.n} (${Math.round((100 * p.n) / total)}%)"></span>`);
    return `<div class="seg" role="img" aria-label="${esc(label)}">${spans.join('')}</div>`;
  }
  function panel(title, count, inner) {
    const c = count === null || count === undefined ? '' : `<span class="count">${esc(count)}</span>`;
    return `<section class="panel"><div class="panel-head"><h2>${esc(title)}${c}</h2></div><div class="body">${inner}</div></section>`;
  }
  // "Where every number comes from": one row per metric, then the SQL itself.
  function sources(body) {
    const rows = Object.entries(body.metrics).map(([name, m]) => `<tr>
      <td>${esc(m.label)}<div class="faint"><code>${esc(name)}</code></div></td>
      <td class="n">${esc(fmt(m.value))}${m.denominator !== undefined && m.denominator !== null ? ' / ' + esc(m.denominator) : ''}</td>
      <td>${esc(m.label_kind)}</td><td><code>${esc(m.source)}</code></td></tr>`).join('');
    const sql = Object.entries(body.queries).map(([n, q]) => `<div><code>analytics.QUERIES["${esc(n)}"]</code><pre>${esc(q)}</pre></div>`).join('');
    const rec = Object.values(body.recorded).map((r) =>
      `<li><code>${esc(r.source)}</code>: ${r.available ? `${RECORDED}${r.generated_at ? ', generated ' + esc(r.generated_at) : ''} (<code>${esc(r.command)}</code>)` : 'not in this build'}</li>`).join('');
    return `<details class="sources"><summary>Where every number comes from</summary>
      <div class="scroll"><table class="tbl"><tr><th>Metric</th><th class="n">Value</th><th>Kind</th><th>Source</th></tr>${rows}</table></div>
      <p class="sources" style="margin-top:var(--s3)">Recorded files:</p><ul class="sources">${rec}</ul>
      <p class="sources">Live figures are read from the working database at the server clock (${esc(body.as_of)}), read-only. Queries:</p>
      <div class="sources">${sql}</div></details>`;
  }

  // ---------------------------------------------------------------- Overview

  function attentionItem(r) {
    if (r.kind === 'yard') {
      const why = r.outage
        ? `Its dock ${esc(r.dock_code)} is under a ${esc(r.outage.toLowerCase())} (${esc(r.outage_event_id)}).`
        : `Its ${esc(r.booked_start)} slot on ${esc(r.dock_code || 'its dock')} started before it could dock.`;
      const level = r.waited_min >= 60 ? 'esc' : 'held';
      return `<li class="qi${r.waited_min >= 90 ? ' urgent' : ''}" title="${esc('Source: ' + r.source)}">
        <span class="t"><span class="id">${esc(r.shipment_id)}</span> in the yard since ${esc(r.gate_in)}, booked ${esc(r.booked_start)}</span>
        <span class="badge ${level}">waiting ${esc(r.waited_min)} min</span>
        <span class="d">${why} <span class="faint">${esc(r.queue_state)}</span></span></li>`;
    }
    return `<li class="qi${r.urgency === 'URGENT' ? ' urgent' : ''}" title="${esc('Source: ' + r.source)}">
      <span class="t">Hand-off <span class="id">${esc(r.handoff_id)}</span>${r.shipment_id ? ' · ' + esc(r.shipment_id) : ''}</span>
      <span class="badge ${r.urgency === 'URGENT' ? 'esc' : ''}">${esc(r.urgency.toLowerCase())}</span>
      <span class="d">${esc(r.reason_code)} · ${esc(r.delivery_status === 'OPS_QUEUE' ? 'in the ops queue' : 'delivered to a named person')} · opened ${esc(hhmm(r.created_at))}</span></li>`;
  }

  function renderOverview(b) {
    const m = b.metrics;
    const dbl = m.double_bookings_live, dblRec = m.double_bookings_recorded;
    const exc = m.exceptions_today, late = m.running_late, stuck = m.stuck_in_yard;
    const free = m.free_usable_slots, handoffs = m.open_handoffs;
    const setLive = m.settled_without_person_live, setRec = m.settled_without_person_recorded;
    const fac = b.facility_name.replace(/^SetuHaul /, '');

    const recNote = dblRec.value === null ? `${RECORDED}: not in this build`
      : `${RECORDED}: ${dblRec.value} in ${dblRec.denominator} concurrent races`;
    const settled = setLive.threads > 0
      ? tile(setLive, `usable outcomes in ${setLive.threads} live ${plural(setLive.threads, 'thread')}`,
        { foot: setRec.value === null ? '' : `${RECORDED}: ${setRec.value} of ${setRec.denominator}` })
      : tile(setRec, `usable outcomes in the ${fmt(setRec.threads)}-thread scripted replay; live: no service threads yet`, {});

    const kpis = `<div class="kpis">
      ${tile(dbl, `today's ${dbl.active_claims} active slot claims. <span class="badge ok">holds</span>`, { hero: true, label: 'Double bookings', foot: recNote })}
      ${tile(exc, exc.duplicates_caught ? `plus ${exc.duplicates_caught} duplicate caught` : 'no duplicates', {})}
      ${tile(late, `late ones average ${fmt(late.avg_slip_min)} min behind plan; ${late.past_grace} past the check-in grace`, {})}
      ${settled}
    </div>`;

    const att = b.series.attention;
    const attention = panel('Needs attention now', att.length,
      `<p class="sub">Trucks inside the gate whose booking can no longer be met, and hand-offs no person has taken.</p>
      ${att.length ? `<ul class="queue" style="margin:0 calc(-1 * var(--s4))">${att.map(attentionItem).join('')}</ul>` : '<p class="empty">Nothing stuck right now.</p>'}
      <div class="sub" title="${tip(stuck)}"><b>${esc(stuck.value)}</b> of ${esc(stuck.denominator)} trucks in the yard have no usable booking${stuck.longest_min ? `; longest wait ${esc(stuck.longest_min)} min` : ''}. Open hand-offs: <b title="${tip(handoffs)}">${esc(handoffs.value)}</b>.</div>
      ${srcLine(stuck, handoffs)}`);

    const share = free.denominator ? (100 * free.booked) / free.denominator : 0;
    const matching = stuck.value > 0 && free.value > 0
      ? `<p><b>Free capacity exists.</b> ${esc(stuck.value)} ${plural(stuck.value, 'truck')} ${stuck.value === 1 ? 'is' : 'are'} waiting while ${esc(free.value)} usable slots stay free: a matching problem, not a capacity problem.</p>`
      : '';
    const capacity = `<div title="${tip(free)}">
        <div class="big">${esc(free.value)}<small>free of ${esc(free.denominator)} usable slots</small>${kindBadge(free)}</div>
        <p class="sub">${esc(fac)}, ${esc(hhmm(free.window[0]))} to ${esc(hhmm(free.window[1]))}. Usable: open, not under an outage, not yet started.</p>
      </div>
      <div class="meter" role="img" aria-label="${esc(free.booked)} of ${esc(free.denominator)} usable slots booked" title="${esc(free.booked)} of ${esc(free.denominator)} usable slots carry an active booking"><span style="width:${share.toFixed(2)}%"></span></div>
      <p class="sub"><span class="sw on"></span>${esc(free.booked)} booked (${pct(free.utilisation)}) · <span class="sw" style="background:var(--accent-tint)"></span>${esc(free.value)} free</p>
      ${matching}${srcLine(free)}`;

    const st = b.series.exception_status;
    const stParts = st.map((r, i) => ({ label: r.status.replace(/_/g, ' ').toLowerCase(), n: r.n, on: i === 0 }));
    const excPanel = `<h2 style="margin-top:var(--s2)">Where today's exceptions stand</h2>
      ${seg(stParts, stParts.map((p) => `${p.label}: ${p.n}`).join(', '))}
      <table class="tbl">${stParts.map((p) => `<tr><td><span class="sw${p.on ? ' on' : ''}"></span>${esc(p.label)}</td><td class="n">${p.n}</td></tr>`).join('')}</table>
      <div class="src"><code>analytics.exception_status</code></div>`;

    const lt = b.series.late_trucks;
    const maxSlip = Math.max(1, ...lt.map((r) => r.slip_min));
    const lateRows = lt.map((r) => `<span class="id">${esc(r.shipment_id)}</span>
      <div class="bar${r.past_grace ? ' on' : ''}" style="width:${((100 * r.slip_min) / maxSlip).toFixed(1)}%" title="${esc(r.shipment_id)}: ${r.slip_min} min late${r.past_grace ? ', past grace' : ', within grace'}"></div>
      <span class="n">${r.slip_min} min</span>`).join('');
    const latePanel = panel('Live trucks running late', `${late.value} of ${late.denominator}`,
      `<p class="sub"><span class="sw on"></span>past the check-in grace (${esc(late.past_grace)}) · <span class="sw"></span>within grace. Minutes are rounded before comparing.</p>
      <div class="rank" title="${tip(late)}">${lateRows}</div>${srcLine(late)}`);

    // D26: human review on /cases (live).
    const rvOpen = m.review_open, rvDone = m.review_resolved, rvPick = m.review_pickup_min, rvRes = m.review_resolve_min;
    const outs = b.series.review_outcomes || [];
    const reviewPanel = rvOpen ? panel('Human review', `${rvOpen.value} open`,
      `<p class="sub">Hand-offs a person works on <a href="/cases">/cases</a>: a person picks, code books.</p>
      <div class="kpis" style="margin:var(--s2) 0">
        ${tile(rvOpen, `${esc(rvOpen.urgent)} urgent`, {})}
        ${tile(rvDone, 'with an outcome', {})}
        ${tile(rvPick, rvPick.cases ? `over ${esc(rvPick.cases)} taken` : 'no case taken yet', { outOf: false })}
        ${tile(rvRes, rvRes.cases ? `over ${esc(rvRes.cases)} resolved` : 'none resolved yet', { outOf: false })}
      </div>
      ${outs.length ? `<table class="tbl">${outs.map((o) => `<tr><td>${esc(o.outcome.replace(/_/g, ' ').toLowerCase())}</td><td class="n">${esc(o.n)}</td></tr>`).join('')}</table>` : '<p class="empty">No case resolved yet.</p>'}
      ${srcLine(rvOpen, rvPick)}`) : '';

    $('panel-overview').innerHTML = `<div style="display:flex;flex-direction:column;gap:var(--s4)">
      <p class="q">Are late trucks getting a safe new slot without extra staff, and is anything stuck right now?</p>
      ${kpis}
      <div class="grid2">${attention}${panel("Rest of today's dock capacity", null, capacity + excPanel)}</div>
      ${reviewPanel}
      ${latePanel}
      <div class="decision"><b>Decision this drives:</b> how many people the ops desk needs this shift. Slot decisions stay with code: this screen reports them, it does not make them.</div>
      ${sources(b)}</div>`;
  }

  // ---------------------------------------------------------------- Integrity

  function renderIntegrity(b) {
    const m = b.metrics;
    const rec = m.double_bookings_recorded, live = m.double_bookings_live;
    const invRec = m.invariants_recorded, invLive = m.invariants_live;
    const retryRec = m.retries_second_booking_recorded, retryLive = m.retries_second_booking_live;
    const prev = m.previous_assistant_rule_breaks, ours = m.our_rule_breaks, claims = m.active_claims;
    const ok = (n) => (n === 0 ? '<span class="badge ok">0</span>' : `<span class="badge esc">${esc(n)}</span>`);

    const prevNote = prev.details.map((d) => `<span class="id">${esc(d.appointment_id)}</span> (${esc(d.shipment_id)}): ${esc(d.reasons.join(', ').toLowerCase().replace(/_/g, ' '))}`).join('; ');
    const kpis = `<div class="kpis">
      ${rec.value === null
        ? tile(live, `live: ${live.active_claims} active claims; recorded races not in this build`, { hero: true, label: 'Slots promised twice' })
        : tile(rec, `in ${esc(rec.denominator)} concurrent race runs <span class="badge ok">holds</span>`, { hero: true, label: 'Slots promised twice', outOf: false, foot: `live now: ${live.value} across ${live.active_claims} active claims` })}
      ${tile(invLive, 're-checked now on the working database', { foot: invRec.value === null ? '' : `${RECORDED}: ${invRec.value} of ${invRec.denominator} after every race` })}
      ${retryRec.value === null
        ? tile(retryLive, `of ${retryLive.denominator} confirmed holds`, { outOf: false })
        : tile(retryRec, `${esc(retryRec.denominator)} runs × ${esc(retryRec.requests_per_run)} identical requests: one booking each time`, { outOf: false, foot: `live: ${retryLive.value} of ${retryLive.denominator} confirmed holds` })}
      ${tile(prev, prevNote || 'none', { foot: `ours: ${ours.value} of ${ours.denominator}` })}
    </div>`;

    const races = b.series.races;
    const raceRows = races.map((r) => {
      const parts = r.segments.map((s, i) => ({ label: s.label, n: s.n, on: i === 0 }));
      const text = r.segments.map((s) => `${s.n} ${s.label}`).join(' · ');
      const bar = r.name === 'retries_and_duplicates' ? '' : seg(parts, text);
      return `<tr title="${esc(r.note + '\nSource: ' + r.source)}"><td>${esc(r.title)}</td><td class="n">${esc(r.threads)}</td><td class="n">${esc(r.runs)}</td>
        <td style="min-width:180px">${bar}<div class="sub">${esc(text)}</div></td><td class="n">${ok(r.conflicts)}</td></tr>`;
    }).join('');
    const racePanel = panel('Race tests', races.length ? `${races.length} races` : null, races.length
      ? `<p class="sub">Each race starts many drivers at the same instant on the same capacity. <span class="sw on"></span>the request that won · <span class="sw"></span>the rest. ${kindBadge(rec)}</p>
        <div class="scroll"><table class="tbl races"><tr><th>Race</th><th class="n">Drivers</th><th class="n">Runs</th><th>Outcome</th><th class="n">Double bookings</th></tr>${raceRows}</table></div>
        ${srcLine(rec)}`
      : `<p class="empty">The recorded race file is not in this build (run <code>make integrity</code>).</p>`);

    const inv = b.series.invariants_live.map((i) => `<tr title="${esc('Source: ' + i.source)}"><td>${esc(i.name)}</td><td class="n">${ok(i.violations)}</td></tr>`).join('');
    const livePanel = panel('Live database check', `${invLive.value} of ${invLive.denominator}`,
      `<p class="sub">The same rules, counted now on the working database. Every count must be 0. ${kindBadge(invLive)}</p>
      <table class="tbl">${inv}</table>
      <p class="sub" title="${tip(claims)}">${esc(claims.value)} active slot claims: ${esc(claims.bookings)} for bookings (${esc(claims.overrun)} an overrun into the next slot, D11), ${esc(claims.holds)} for holds.</p>
      ${srcLine(invLive, claims)}`);

    const dups = b.series.duplicates_seed.map((d) => `<tr><td><span class="id">${esc(d.id)}</span> is a resend of <span class="id">${esc(d.of)}</span></td><td>${esc(d.kind)} (seed)</td><td class="n"><span class="badge ok">caught</span></td></tr>`).join('');
    const holds = b.series.hold_outcomes;
    const resend = m.resends_caught_live;
    const dupPanel = panel('Duplicates and retries caught', null,
      `<p class="sub">The same driver text resent, or the same request retried.</p>
      <table class="tbl">${dups}
        <tr title="${tip(resend)}"><td>Driver resends caught by the service ${kindBadge(resend)}</td><td></td><td class="n">${esc(resend.value)}</td></tr>
        <tr title="${tip(retryLive)}"><td>Retries that made a second booking ${kindBadge(retryLive)}</td><td></td><td class="n">${ok(retryLive.value)}</td></tr>
        <tr><td>Holds by outcome ${kindBadge(retryLive)}</td><td colspan="2" class="n">${holds.length ? holds.map((h) => `${esc(h.status.toLowerCase())} ${esc(h.n)}`).join(' · ') : 'none yet'}</td></tr>
      </table>${srcLine(resend, retryLive)}<div class="src"><code>analytics.duplicate_messages</code> · <code>analytics.duplicate_exceptions</code> · <code>analytics.hold_outcomes</code></div>`);

    $('panel-integrity').innerHTML = `<div style="display:flex;flex-direction:column;gap:var(--s4)">
      <p class="q">Can we trust it never promises one slot to two trucks, even when many drivers press "book" at once or retry?</p>
      ${kpis}${racePanel}
      <div class="grid2">${livePanel}${dupPanel}</div>
      <div class="decision"><b>Decision this drives:</b> sign-off to switch the service on for real bookings. The guarantee comes from the database (one active claim per slot, a unique index), not from the model.</div>
      ${sources(b)}</div>`;
  }

  // ---------------------------------------------------------------- tabs, loading

  const TABS = { overview: renderOverview, integrity: renderIntegrity };
  let current = location.hash === '#integrity' ? 'integrity' : 'overview';

  function showAsOf(iso) {
    const d = new Date(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)));
    $('asof').innerHTML = `as of <b>${esc(hhmm(iso))}</b> IST<span class="hide-sm"> · ${DAYS[d.getUTCDay()]} ${+iso.slice(8, 10)} ${MONTHS[d.getUTCMonth()]} ${iso.slice(0, 4)}</span>`;
  }

  async function load(screen) {
    const err = $('error');
    try {
      const r = await fetch('/api/analytics/' + screen, { credentials: 'same-origin' });
      if (!r.ok) throw new Error(`/api/analytics/${screen} answered ${r.status}`);
      const body = await r.json();
      showAsOf(body.as_of);
      TABS[screen](body);
      err.hidden = true;
    } catch (e) {
      err.textContent = 'Could not load the numbers: ' + e.message + '. Nothing is shown rather than a guess.';
      err.hidden = false;
    }
  }

  function select(screen, focus) {
    current = screen;
    for (const name of Object.keys(TABS)) {
      const on = name === screen;
      const tab = $('tab-' + name);
      tab.setAttribute('aria-selected', String(on));
      tab.tabIndex = on ? 0 : -1;
      $('panel-' + name).hidden = !on;
      if (on && focus) tab.focus();
    }
    if (location.hash !== '#' + screen) history.replaceState(null, '', location.pathname + location.search + '#' + screen);
    load(screen);
  }

  for (const name of Object.keys(TABS)) {
    const tab = $('tab-' + name);
    tab.onclick = () => select(name);
    tab.onkeydown = (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      const names = Object.keys(TABS);
      const i = names.indexOf(current) + (e.key === 'ArrowRight' ? 1 : -1);
      select(names[(i + names.length) % names.length], true);
    };
  }
  $('refresh').onclick = () => load(current);
  select(current);
})();
