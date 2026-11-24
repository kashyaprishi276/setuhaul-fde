/* Direction C: SH.Rail (ticket rails, keyed by slot_id), SH.Receipt (the trace as a two-column receipt),
   SH.Turnstile (the race: two tickets, one gate) and SH.PassPhone (phone with ticket-stub options). */
(function () {
  'use strict';
  const T = SH.time, E = SH.esc;
  const STAMP = { BOOKED: 'BOOKED', HELD: 'HELD', BLOCKED: 'VOID', OUTAGE: 'OUTAGE', PAST: '', FREE: '' };
  SH.Rail = class {
    constructor(root, o = {}) {
      this.root = root; this.o = o; this.els = new Map(); this.prev = new Map(); this.rows = new Map(); this.shown = new Set(); this.first = true;
      this.from = T.mins('xxxxxxxxxxx' + (o.from || '08:00')); this.to = T.mins('xxxxxxxxxxx' + (o.to || '22:00'));
      root.classList.add('rail');
      const cols = (this.to - this.from) / 30;
      root.style.setProperty('--cols', cols);
      root.innerHTML = `<div class="rail-hours">${Array.from({ length: cols / 2 }, (_, i) => `<span>${String(this.from / 60 + i).padStart(2, '0')}:00</span>`).join('')}</div><div class="rail-rows"></div>`;
      this.rowsEl = root.querySelector('.rail-rows');
      setInterval(() => this.tick(), 250);
    }
    row(d) {
      if (this.rows.has(d.dock_id)) return this.rows.get(d.dock_id);
      const el = document.createElement('div'); el.className = 'rail-row';
      el.innerHTML = `<div class="rail-dock"><b>${E(d.dock_code)}</b><small>${E(d.dock_type)}<br>${d.max_vehicle_weight_kg / 1000} t</small></div><div class="rail-track"></div>`;
      this.rowsEl.append(el); const r = el.querySelector('.rail-track'); this.rows.set(d.dock_id, r); return r;
    }
    paint(el, s) {
      const sh = this.shown.has(s.slot_id) && s.state === 'FREE';
      el.className = 'tk ' + s.state + (sh ? ' shown' : '');
      el.dataset.exp = s.hold_expires_at || '';
      el.innerHTML = `<span class="tm">${T.hhmm(s.start)}</span><span class="who">${E(s.shipment_id || (sh ? 'shown · not held' : s.state === 'FREE' ? 'open' : s.state === 'PAST' ? '' : (s.note || '').split(':')[0]))}</span>` +
        (STAMP[s.state] ? `<span class="stamp">${STAMP[s.state]}</span>` : '') + (s.state === 'HELD' ? '<span class="ring"></span><span class="ttl"></span>' : '');
      el.title = `${s.slot_id} ${T.hhmm(s.start)}–${T.hhmm(s.end)} ${s.state} ${s.shipment_id || ''} ${s.note || ''}`;
      el.setAttribute('aria-label', el.title);
    }
    update(b) {
      SH.clock.sync(b.now);
      for (const d of b.docks) this.row(d);
      for (const { s, from } of SH.diffSlots(this.prev, b.slots)) {
        const a = T.mins(s.start), z = T.mins(s.end); this.prev.set(s.slot_id, s);
        if (z <= this.from || a >= this.to) continue;
        let el = this.els.get(s.slot_id);
        if (!el) { el = document.createElement('div'); el.tabIndex = 0; el.style.gridColumn = `${(Math.max(a, this.from) - this.from) / 30 + 1} / ${(Math.min(z, this.to) - this.from) / 30 + 1}`; this.row({ dock_id: s.dock_id }).append(el); this.els.set(s.slot_id, el); }
        this.paint(el, s);
        if (!this.first && from && from.state !== s.state && s.state !== 'PAST') { el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1400); }
      }
      this.first = false; this.last = b;
    }
    setShown(ids) { this.shown = new Set(ids); if (this.last) for (const s of this.last.slots) { const el = this.els.get(s.slot_id); if (el) this.paint(el, s); } }
    tick() { const n = SH.clock.now(); if (n == null) return; for (const el of this.els.values()) { if (!el.dataset.exp) continue; const left = T.ms(el.dataset.exp) - n; const r = el.querySelector('.ring'); if (!r) continue; r.style.setProperty('--p', Math.max(0, left / 300e3)); el.querySelector('.ttl').textContent = left > 0 ? T.mmss(left) : '0:00'; } }
  };
  SH.Receipt = class {
    constructor(root) { this.root = root; root.classList.add('receipt'); root.innerHTML = '<p class="r-empty">Each turn prints here: what the model wrote on the left, what code stamped on the right.</p>'; }
    render(turn) {
      const tr = turn.res.trace, rows = [];
      const r = (l, rr) => rows.push(`<div class="r-l">${l || ''}</div><div class="r-r">${rr || ''}</div>`);
      if (!tr) { this.root.innerHTML = `<div class="r-head"><span>MODEL WROTE</span><span>CODE STAMPED</span></div><div class="r-grid">${'<div class="r-l">(trace not available)</div><div class="r-r">state ' + E(turn.res.state) + '</div>'}</div>`; return; }
      r(tr.facts ? Object.entries(tr.facts).map(([k, v]) => `${E(k)}: <b>${E(v)}</b>`).join('<br>') : '<span class="bad">model unavailable</span>', `state <b>${E(tr.state_before)}</b>`);
      for (const s of tr.steps) r(`pick <b>${E(s.tool)}</b>`, s.verdict === 'refused' ? `<span class="bad">REFUSED</span> ${E(s.why)}` : `${E(s.tool)} → <b>${E(Object.values(s.result || {}).join(' · '))}</b>`);
      if (tr.lost) r('', `<span class="bad">✕ ${E(tr.lost.result)}</span><br>${E(tr.lost.dock)} ${E(tr.lost.start)} · ${E(tr.lost.reason)}`);
      const o = tr.outcome;
      r(tr.reply_check.result === 'template' ? '' : 'worded the reply', `<span class="r-stamp">${E(o.result)}</span> ${o.dock ? E(o.dock) + ' ' + E(o.start) : ''}${o.options != null ? o.options + ' shown · none held' : ''}${o.reason_code ? '<br>' + E(o.reason_code) : ''}`);
      r('', `reply check: <b>${E(tr.reply_check.result)}</b>`);
      this.root.innerHTML = `<div class="r-head"><span>MODEL WROTE <small>words only</small></span><span>CODE STAMPED <small>decides</small></span></div><div class="r-said">${E(turn.driver.driver_id)} · ${T.hms(tr.at)} · “${E(turn.text)}”</div><div class="r-grid">${rows.join('')}</div><div class="r-foot">${E(tr.state_before)} → ${E(tr.state_after)}</div>`;
    }
  };
  SH.Turnstile = class {
    constructor(root) { this.root = root; root.classList.add('turnstile'); this.picks = {}; this.draw(); }
    set(k, t) { this.picks[k] = t; this.draw(); }
    clear() { this.picks = {}; this.draw(); }
    draw() {
      const tk = (k) => {
        const p = this.picks[k];
        if (!p) return `<div class="ts-tk ${k} idle"><b>${k.toUpperCase()}</b><span>waiting</span></div>`;
        const tr = p.res.trace, won = tr ? tr.outcome.result === 'HELD' : p.res.state === 'HELD';
        const o = tr ? (won ? tr.outcome : tr.lost) : null;
        return `<div class="ts-tk ${k} ${won ? 'win' : 'lose'}"><b>${k.toUpperCase()} · ${E(p.driver.driver_id)}</b><span class="big">${o ? E(o.dock) + ' ' + E(o.start) : ''}</span><span class="stamp">${won ? 'HELD' : 'BOUNCED'}</span>${!won && o ? `<span class="slip">${E(o.result)}<br>${E(o.reason)}</span>` : ''}</div>`;
      };
      this.root.innerHTML = `<div class="ts-lane">${tk('a')}</div><div class="ts-gate" aria-hidden="true"><span></span><em>one slot<br>one gate</em></div><div class="ts-lane">${tk('b')}</div>`;
    }
  };
  // phone with ticket-stub options and a dominant pass (research E2, E4)
  SH.PassPhone = class extends SH.Phone {
    renderQuick(body, tr, th) {
      super.renderQuick(body, tr, th);
      if (body.state === 'OPTIONS_SHOWN' && th) this.quick.querySelectorAll('button').forEach((b, i) => { const o = th.options_json[i]; if (o) b.innerHTML = `<span class="n">${i + 1}</span><span class="t">${E(T.hhmm(o.slot_start))}</span><small>${E(o.dock_code)} · gate ${E(T.hhmm(o.report_by))}</small>`; });
    }
  };
})();
