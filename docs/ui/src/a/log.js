/* Direction A: SH.TermLog. One terminal for every turn: the model/code split is the WHO column.
   Model lines (≈, italic): facts and each tool pick. Code lines (■, bold): verdicts, outcome, lost, reply check.
   SH.diffLog: on the board, a log of slot changes only (the board has no per-turn data). */
(function () {
  'use strict';
  const T = SH.time, E = SH.esc;
  SH.TermLog = class {
    constructor(root) { this.root = root; root.classList.add('term'); root.innerHTML = '<div class="legend">≈ model (words only) · ■ code (decides) · times are the demo clock</div><p class="empty">No turns yet.</p>'; }
    line(t, who, what, cls) { const d = document.createElement('div'); d.className = 'ln ' + cls; d.innerHTML = `<span class="t">${E(t)}</span><span class="who">${E(who)}</span><span class="what">${what}</span>`; return d; }
    add(turn) {
      this.root.querySelector('.empty')?.remove();
      const tr = turn.res.trace, at = tr ? T.hms(tr.at) : '', id = turn.driver.driver_id;
      const L = [];
      const row = (who, k, v, cls) => L.push(this.line(L.length ? '' : at, who, `<b style="font-weight:inherit">${E(k)}</b> ${v}`, cls));
      L.push(this.line(at, id, '“' + E(turn.text) + '”', 'drv'));
      if (!tr) { row('code', 'state', E(turn.res.state) + ' <span style="opacity:.7">(trace not available)</span>', 'code'); }
      else {
        row('model', 'facts', tr.facts ? Object.entries(tr.facts).map(([k, v]) => `${E(k)}=${E(v)}`).join(' ') : '<span class="x">model unavailable</span>', 'model' + (tr.facts ? '' : ' no'));
        for (const s of tr.steps) {
          row('model', 'pick', E(s.tool), 'model');
          if (s.verdict === 'refused') row('code', 'REFUSED', `${E(s.tool)}: ${E(s.why || '')}`, 'code no');
          else row('code', 'ran', `${E(s.tool)} → ${E(Object.values(s.result || {}).join(' · '))}`, 'code' + (s.result && s.result.outcome === 'TAKEN_BY_OTHER' ? ' no' : ''));
        }
        if (tr.lost) row('code', tr.lost.result, `${E(tr.lost.dock)} ${E(tr.lost.start)} ${E(tr.lost.slot_id)} · ${E(tr.lost.reason)} (re-checked at commit)`, 'code no');
        const o = tr.outcome;
        row('code', 'outcome', `${E(o.result)}${o.dock ? ' ' + E(o.dock) + ' ' + E(o.start) : ''}${o.options != null ? ` · ${o.options} shown, none held` : ''}${o.expires_at ? ' · hold until ' + E(T.hms(o.expires_at)) : ''}${o.reason_code ? ' · ' + E(o.reason_code) + ' ' + E(o.urgency) : ''}`, 'code ' + ({ HELD: 'hold', CONFIRMED: 'ok', ESCALATED: 'no' }[o.result] || ''));
        row('code', 'check', 'reply ' + E(tr.reply_check.result), 'code');
      }
      for (const l of L) this.root.append(l);
      this.root.scrollTop = this.root.scrollHeight;
    }
  };
  SH.diffLog = class {
    constructor(root) { this.root = root; root.classList.add('term'); root.innerHTML = '<div class="legend">■ slot changes seen by this board (from /api/board polls)</div><p class="empty">Watching… no changes since load.</p>'; this.prev = new Map(); this.first = true; }
    update(b) {
      const ch = SH.diffSlots(this.prev, b.slots);
      for (const { s, from } of ch) {
        if (!this.first && from && from.state !== s.state && s.state !== 'PAST') {
          this.root.querySelector('.empty')?.remove();
          const dock = (b.docks.find((d) => d.dock_id === s.dock_id) || {}).dock_code;
          const d = document.createElement('div'); d.className = 'ln d4 code ' + ({ HELD: 'hold', BOOKED: 'ok' }[s.state] || '');
          d.innerHTML = `<span class="t">${E(T.hms(b.now))}</span><span class="who">code</span><span class="what">${E(from.state)}→${E(s.state)}</span><span>${E(dock)} ${E(T.hhmm(s.start))} ${E(s.slot_id)} ${E(s.shipment_id || from.shipment_id || '')}${s.hold_expires_at ? ' · until ' + E(T.hms(s.hold_expires_at)) : ''}</span>`;
          this.root.append(d); this.root.scrollTop = this.root.scrollHeight;
        }
        this.prev.set(s.slot_id, s);
      }
      this.first = false;
    }
  };
  /* Departure-board arrivals: /api/drivers joined with /api/board by shipment_id (all read-only). */
  SH.arrivals = function (root, drivers, b, shown) {
    const rows = [];
    for (const d of drivers) for (const s of d.shipments) {
      if (s.facility !== b.facility.facility_name) continue;
      const mine = b.slots.filter((x) => x.shipment_id === s.shipment_id && x.state !== 'PAST');
      const held = mine.find((x) => x.state === 'HELD'), booked = mine.filter((x) => x.state === 'BOOKED').pop();
      const esc = b.handoffs.find((h) => h.shipment_id === s.shipment_id);
      const dk = (x) => (b.docks.find((dd) => dd.dock_id === x.dock_id) || {}).dock_code + ' ' + T.hhmm(x.start);
      let st = '—', where = '';
      if (esc) { st = '▲ ESCALATED'; where = booked ? dk(booked) : ''; }
      else if (held) { st = '◔ HELD'; where = dk(held); }
      else if (booked) { st = '● BOOKED'; where = dk(booked); }
      if (!esc && !held && shown && shown[s.shipment_id]) st = '○ SHOWN';
      rows.push(`<tr data-shipment="${E(s.shipment_id)}"><td>${E(s.shipment_id)}</td><td>${E(d.driver_id)}</td><td>${E(T.hhmm(s.planned_eta))}</td><td>${E(s.dock_type.slice(0, 3))}</td><td>${E(where)}</td><td class="st ${st.split(' ')[1] || ''}">${E(st)}</td></tr>`);
    }
    root.innerHTML = `<table class="arr"><thead><tr><th>SHIPMENT</th><th>DRIVER</th><th>PLANNED</th><th>DOCK</th><th>SLOT</th><th>STATUS</th></tr></thead><tbody>${rows.join('')}</tbody></table>`;
  };
})();
