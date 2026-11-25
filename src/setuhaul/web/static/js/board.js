/* SH.Board: the dock ledger. A keyed lane renderer: one element per slot_id, created once and then only
   updated when that slot's state, shipment or hold expiry changes (brief §7.6, research B2).
   update(board) takes the /api/board JSON as is. HELD slots draw a TTL ring from hold_expires_at and the
   server clock. When a ring reaches 0:00 the slot is NOT flipped here: it waits for the next poll,
   because code decides expiry.
   D17 X-Ray lens: setLens(key, /api/feasibility JSON) re-colours every cell to that truck's verdict
   (exact enum values from feasibility.evaluate_options; the board never computes one itself). Offered
   cells carry the rank (1-3) the driver's phone shows. setRace() marks the one slot two trucks wanted.
   D19 calm cells: line 1 the shipment or a sentence-case status word, line 2 the driver's name (setNames,
   from /api/drivers), "until HH:MM" plus the live countdown for a hold, or the event note. With
   opts.link, a BOOKED or HELD cell links to /timeline?shipment_id=<id> (the board only, never the stage). */
(function () {
  'use strict';
  const T = SH.time;
  const GLYPH = { FREE: '○', HELD: '◔', BOOKED: '●', BLOCKED: '⊘', OUTAGE: '⚠', PAST: '·' };
  const WORD = { FREE: 'free', HELD: 'held', BOOKED: 'booked', BLOCKED: 'blocked', OUTAGE: 'outage', PAST: 'past' };
  const DOCK_TYPE = { STANDARD: 'Standard', REEFER: 'Reefer', HEAVY: 'Heavy' };
  const LABEL = { FREE: 'Free', HELD: 'Held', BOOKED: 'Booked', BLOCKED: 'Blocked', OUTAGE: 'Dock down', PAST: '' };
  const TTL_MS = 300e3;

  SH.Board = class {
    constructor(root, opts = {}) {
      this.root = root; this.o = opts;
      this.from = opts.from || '08:00'; this.to = opts.to || '22:00';
      this.m0 = T.mins('xxxxxxxxxxx' + this.from); this.m1 = T.mins('xxxxxxxxxxx' + this.to);
      this.els = new Map(); this.prev = new Map(); this.rows = new Map(); this.first = true; this.shown = new Set();
      this.lenses = {}; this.active = null; this.race = null; this.names = new Map();
      root.classList.add('lg-board'); if (opts.compact) root.classList.add('compact');
      const hrs = (this.m1 - this.m0) / 60;
      const minW = opts.compact ? '0' : `calc(var(--gutter) + ${hrs} * ${opts.hourMin || 92}px)`;
      root.innerHTML = `<div class="lg-scroll"><div class="lg-inner" style="min-width:${minW}"><div class="lg-hours"><div class="corner">${opts.compact ? '' : 'DOCK'}</div><div class="h"></div></div><div class="rows"></div></div></div>${opts.legend === false ? '' : SH.Board.legend()}`;
      this.scroller = root.querySelector('.lg-scroll');
      this.hours = root.querySelector('.h'); this.rowsEl = root.querySelector('.rows');
      const step = this.m1 - this.m0 > 360 ? 120 : 60;
      for (let m = Math.ceil(this.m0 / 60) * 60; m <= this.m1; m += step) {
        const s = document.createElement('span'); s.style.left = this.pct(m); s.textContent = String(m / 60).padStart(2, '0') + ':00';
        if (m === this.m0) s.style.transform = 'none'; if (m === this.m1) s.style.transform = 'translateX(-100%)';
        this.hours.append(s);
      }
      this.raf = this.raf.bind(this); requestAnimationFrame(this.raf);
    }
    pct(m) { return ((m - this.m0) / (this.m1 - this.m0) * 100).toFixed(3) + '%'; }
    static legend() {
      const it = (s, t) => `<span class="item"><span class="slot ${s}"><span class="g">${GLYPH[s]}</span><span class="lbl">${WORD[s]}</span></span>${t}</span>`;
      return `<div class="lg-legend" aria-label="Legend">${it('FREE', 'nobody has it')}${it('HELD', 'reserved for 5 min, not booked')}${it('BOOKED', 'appointment')}${it('BLOCKED', 'warehouse closed it')}${it('OUTAGE', 'dock event')}<span class="item"><span class="slot FREE shown" style="position:static;display:inline-flex;height:24px;min-width:72px;margin-right:4px"><span class="lbl">shown</span></span>offered in a chat, <b>&nbsp;not held</b></span></div>`;
    }
    row(d) {
      let r = this.rows.get(d.dock_id);
      if (r) return r;
      const el = document.createElement('div'); el.className = 'lg-row'; el.dataset.dock = d.dock_id;
      el.innerHTML = `<div class="lg-dock"><span class="code">${SH.esc(d.dock_code)}</span><span class="meta">${SH.esc(DOCK_TYPE[d.dock_type] || d.dock_type)} · ${d.max_vehicle_weight_kg / 1000} t${d.dock_status !== 'ACTIVE' ? ' · ' + SH.esc(d.dock_status) : ''}</span><span class="cnt"></span></div><div class="lg-lane" style="--hourw:calc(100% / ${(this.m1 - this.m0) / 60})"><div class="lg-past"></div></div>`;
      this.rowsEl.append(el);
      r = { el, lane: el.querySelector('.lg-lane'), cnt: el.querySelector('.cnt'), past: el.querySelector('.lg-past') };
      this.rows.set(d.dock_id, r);
      return r;
    }
    paint(el, s) {
      const ended = this.now && s.end <= this.now && (s.state === 'BOOKED' || s.state === 'HELD');
      el.className = 'slot ' + s.state + (this.shown.has(s.slot_id) && s.state === 'FREE' ? ' shown' : '') + (s.state === 'BOOKED' && s.note ? ' flag' : '') + (ended ? ' done' : '');
      el.dataset.shipment = s.shipment_id || '';
      const w = this.o.compact;
      let lbl = s.shipment_id || LABEL[s.state], sub = '';
      if (s.state === 'BLOCKED' || s.state === 'OUTAGE') { sub = s.note || ''; }
      if (s.state === 'BOOKED') sub = s.note || this.names.get(s.shipment_id) || '';
      if (s.state === 'HELD') sub = w || !s.hold_expires_at ? '' : `until ${T.hhmm(s.hold_expires_at)}`;
      if (s.state === 'FREE' && this.shown.has(s.slot_id)) { if (w) lbl = 'Shown'; else sub = 'shown, not held'; }
      const l2 = s.state === 'HELD' ? `<span class="ring" aria-hidden="true"></span>${sub ? `<span class="sub">${SH.esc(sub)}</span>` : ''}<span class="ttl"></span>` : (sub ? `<span class="sub">${SH.esc(sub)}</span>` : '');
      const go = this.o.link && s.shipment_id && (s.state === 'BOOKED' || s.state === 'HELD');
      const l1 = go ? `<a class="lbl go" href="/timeline?shipment_id=${encodeURIComponent(s.shipment_id)}" title="Open the booking timeline for ${SH.esc(s.shipment_id)}">${SH.esc(lbl)}</a>` : `<span class="lbl">${SH.esc(lbl)}</span>`;
      el.innerHTML = `<span class="l1"><span class="g" aria-hidden="true">${GLYPH[s.state]}</span>${l1}</span>${l2 ? `<span class="l2">${l2}</span>` : ''}`;
      el.dataset.exp = s.hold_expires_at || '';
      el.setAttribute('aria-label', `${s.slot_id}, ${T.hhmm(s.start)} to ${T.hhmm(s.end)}, ${WORD[s.state]}${s.shipment_id ? ', ' + s.shipment_id : ''}${s.note ? ', ' + s.note : ''}`);
      el.title = `${s.slot_id} · ${T.hhmm(s.start)}–${T.hhmm(s.end)} · ${s.state}${s.shipment_id ? ' · ' + s.shipment_id : ''}${s.hold_expires_at ? ' · hold expires ' + T.hms(s.hold_expires_at) : ''}${s.note ? ' · ' + s.note : ''}`;
      el.dataset.base = el.title;
      this.applyLens(el);
    }
    // shipment_id -> driver name, from /api/drivers (line 2 of a booked cell). Repaints once.
    setNames(map) {
      this.names = map;
      if (this.lastBoard) for (const s of this.lastBoard.slots) { const el = this.els.get(s.slot_id); if (el && s.state === 'BOOKED') this.paint(el, s); }
    }
    /* ---------- X-Ray lens (D17) ---------- */
    setLens(key, data) {
      if (data) this.lenses[key] = { data, by: new Map(data.slots.map((x) => [x.slot_id, x])) };
      else delete this.lenses[key];
      this.relens();
    }
    useLens(key) { this.active = key; this.relens(); }
    clearLens() { this.lenses = {}; this.active = null; this.relens(); }
    lensOf(key) { const l = this.lenses[key || this.active]; return l ? l.data : null; }
    setRace(r) { this.race = r; this.relens(); }
    cell(slotId) { return this.els.get(slotId) || null; }
    relens() {
      const on = !!this.lenses[this.active];
      this.root.classList.toggle('lensed', on);
      for (const k of ['a', 'b', 'main']) this.root.classList.toggle('lens-' + k, on && this.active === k);
      for (const el of this.els.values()) this.applyLens(el);
    }
    applyLens(el) {
      const id = el.dataset.slot;
      el.classList.remove('lx-FEASIBLE', 'lx-INFEASIBLE', 'lx-NEEDS_APPROVAL', 'lx-past', 'lx-offered', 'lx-also-a', 'lx-also-b', 'race', 'race-a', 'race-b');
      el.querySelectorAll('.rank,.racebar').forEach((x) => x.remove());
      el.removeAttribute('data-reasons');
      const L = this.lenses[this.active];
      const v = L && L.by.get(id);
      if (v) {
        el.classList.add(v.past ? 'lx-past' : 'lx-' + v.verdict);
        if (v.offered_rank) {
          el.classList.add('lx-offered');
          const r = document.createElement('span'); r.className = 'rank'; r.textContent = v.offered_rank; el.prepend(r);
        }
        el.dataset.reasons = v.reasons.join(' ');
        el.title = `${el.dataset.base || ''}\nCode for ${L.data.shipment_id}: ${v.verdict}${v.past ? ' (past)' : ''}${v.reasons.length ? ' · ' + v.reasons.join(', ') : ''}`;
      } else if (el.dataset.base) el.title = el.dataset.base;
      // the other phone's offers on the same cell: both lens colours (stage)
      for (const k of ['a', 'b']) {
        if (k === this.active || !this.lenses[k]) continue;
        const o = this.lenses[k].by.get(id);
        if (o && o.offered_rank && !o.past) el.classList.add('lx-also-' + k);
      }
      const rc = this.race;
      if (rc && rc.slot_ids.includes(id)) {
        el.classList.add('race');
        if (rc.winner) {
          el.classList.add('race-' + rc.winner);
          const b = document.createElement('span'); b.className = 'racebar'; b.textContent = `${rc.winnerShip || ''} · 1 claim`; el.append(b);
        }
      }
    }
    update(b) {
      SH.clock.sync(b.now);
      this.now = b.now;
      const nowM = T.mins(b.now) + (+b.now.slice(17, 19)) / 60;
      for (const d of b.docks) this.row(d);
      const changes = SH.diffSlots(this.prev, b.slots);
      const said = [];
      const vt = [], flashes = [];
      for (const { s, from } of changes) {
        const a = T.mins(s.start), z = T.mins(s.end);
        if (z <= this.m0 || a >= this.m1) { this.prev.set(s.slot_id, s); continue; }
        let el = this.els.get(s.slot_id);
        if (!el) {
          el = document.createElement('div'); el.dataset.slot = s.slot_id; el.tabIndex = 0;
          el.style.left = `calc(${this.pct(Math.max(a, this.m0))} + 2px)`;
          el.style.width = `calc(${this.pct(Math.min(z, this.m1))} - ${this.pct(Math.max(a, this.m0))} - 4px)`;
          this.row({ dock_id: s.dock_id }).lane.append(el); this.els.set(s.slot_id, el);
          el.addEventListener('mouseenter', () => this.o.onhover && this.o.onhover(el.dataset.shipment, true));
          el.addEventListener('mouseleave', () => this.o.onhover && this.o.onhover(el.dataset.shipment, false));
          const inspect = () => { const L = this.lenses[this.active]; if (this.o.oninspect) this.o.oninspect(L ? L.by.get(el.dataset.slot) : null, s.slot_id, L && L.data); };
          el.addEventListener('mouseenter', inspect); el.addEventListener('focus', inspect); el.addEventListener('click', inspect);
        }
        if (!this.first && from && from.state !== 'PAST' && s.state !== 'PAST') { el.style.viewTransitionName = 'v' + s.slot_id.replace(/\W/g, ''); vt.push([el, s]); }
        else this.paint(el, s);
        if (!this.first && from && from.state !== s.state && s.state !== 'PAST') {
          flashes.push([el, s, from]);
          const who = s.shipment_id || from.shipment_id || '';
          const dock = (b.docks.find((d) => d.dock_id === s.dock_id) || {}).dock_code;
          said.push(`${dock} ${T.hhmm(s.start)} ${WORD[s.state]}${who ? ' · ' + who : ''}`);
        }
        this.prev.set(s.slot_id, s);
      }
      // one view transition for every changed slot in this poll (only those slots carry a name)
      const mark = () => { for (const [el, s, from] of flashes) {
        el.classList.add('flash'); if (s.state === 'BOOKED') el.classList.add('commit');
        const cap = document.createElement('span'); cap.className = 'cap'; cap.textContent = `just now · ${WORD[s.state]}`;
        el.append(cap); setTimeout(() => { cap.style.opacity = 0; }, 7000); setTimeout(() => { cap.remove(); el.classList.remove('flash', 'commit'); }, 8200);
        void from;
      } };
      const paintAll = () => { for (const [el, s] of vt) this.paint(el, s); mark(); };
      if (vt.length && document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        const t = document.startViewTransition(paintAll);
        const clear = () => { for (const [el] of vt) el.style.viewTransitionName = ''; };
        t.finished.then(clear, clear); t.ready.catch(() => {}); t.updateCallbackDone.catch(() => {});
      } else { for (const [el] of vt) el.style.viewTransitionName = ''; paintAll(); }
      // counts for the rest of the day, per dock (research A5)
      for (const d of b.docks) {
        const r = this.rows.get(d.dock_id);
        const rest = b.slots.filter((s) => s.dock_id === d.dock_id && s.state !== 'PAST');
        const n = (st) => rest.filter((s) => s.state === st).length;
        r.cnt.textContent = `○${n('FREE')} ◔${n('HELD')} ●${n('BOOKED')}`;
        r.past.style.width = this.pct(Math.min(Math.max(nowM, this.m0), this.m1));
      }
      if (!this.nowEl) { this.nowEl = document.createElement('div'); this.nowEl.className = 'lg-now'; this.nowEl.innerHTML = '<span></span>'; this.rowsEl.style.position = 'relative'; this.rowsEl.append(this.nowEl); }
      const inView = nowM >= this.m0 && nowM <= this.m1;
      this.nowEl.hidden = !inView;
      this.nowEl.style.left = `calc(var(--gutter) + (100% - var(--gutter)) * ${((nowM - this.m0) / (this.m1 - this.m0)).toFixed(4)})`;
      this.nowEl.firstChild.textContent = `${T.hhmm(b.now)} · demo clock`;
      if (this.first && this.scroller.scrollWidth > this.scroller.clientWidth) {
        const frac = (Math.max(this.m0, nowM - 60) - this.m0) / (this.m1 - this.m0);
        this.scroller.scrollLeft = frac * (this.scroller.scrollWidth - this.rowsEl.querySelector('.lg-dock').offsetWidth);
      }
      this.first = false;
      if (said.length && this.o.onsay) this.o.onsay(said.join('; '));
      this.lastBoard = b;
    }
    // FREE slots currently shown to a driver (options_json from /api/thread). Outline only, never a fill.
    setShown(ids) {
      this.shown = new Set(ids);
      if (this.lastBoard) for (const s of this.lastBoard.slots) { const el = this.els.get(s.slot_id); if (el) this.paint(el, s); }
    }
    highlight(ship, on) { for (const el of this.els.values()) el.classList.toggle('hl', !!(on && ship && el.dataset.shipment === ship)); }
    setStale(on) { this.root.classList.toggle('stale', on); }
    raf() {
      const now = SH.clock.now();
      if (now != null) for (const el of this.els.values()) {
        if (!el.dataset.exp) continue;
        const left = T.ms(el.dataset.exp) - now;
        const ring = el.querySelector('.ring'), ttl = el.querySelector('.ttl');
        if (!ring) continue;
        ring.style.setProperty('--p', Math.max(0, Math.min(1, left / TTL_MS)).toFixed(4));
        ttl.textContent = left > 0 ? T.mmss(left) : '0:00…';
      }
      requestAnimationFrame(this.raf);
    }
  };

  /* Hand-off incident cards (research H1). Collapsed: the six /api/board fields. Expanded: the full
     record from GET /api/handoff/{id} (read-only addition); without it, says so instead of guessing. */
  const REASON = {
    PERISHABLE_URGENT: 'Cold-chain load with no usable slot', NO_FEASIBLE_SLOT: 'No feasible slot left today', NEEDS_APPROVAL: 'Options need a person’s approval',
    CONTRADICTORY_DATA: 'Records contradict each other', SHIPMENT_UNRESOLVED: 'Shipment not identified', SAFETY: 'Driver reported a safety concern',
    LLM_FAILURE: 'Assistant unavailable, a person must reply', DRIVER_REQUEST: 'Driver asked for a person',
  };
  SH.Handoffs = class {
    constructor(root, opts = {}) { this.root = root; this.o = opts; this.ids = ''; this.cache = {}; }
    update(list) {
      const ids = list.map((h) => h.handoff_id).join();
      if (ids === this.ids) return; this.ids = ids;
      if (this.o.count) this.o.count.textContent = list.length;
      if (!list.length) { this.root.innerHTML = '<p class="empty">No hand-offs. When code finds no safe slot it writes a record here.</p>'; return; }
      this.root.innerHTML = '';
      for (const h of list) {
        const el = document.createElement('details'); el.className = 'ho ' + h.urgency; el.dataset.shipment = h.shipment_id || '';
        el.innerHTML = `<summary><span class="ship">${SH.esc(h.shipment_id || 'unknown shipment')}</span><span class="urg">${h.urgency === 'URGENT' ? '▲ URGENT' : 'NORMAL'}</span>
          <span class="why">${SH.esc(REASON[h.reason_code] || h.reason_code)}</span>
          <span class="meta">${SH.esc(h.reason_code)} · ${h.delivery_status === 'DELIVERED' ? '✓ delivered' : '⚑ ops queue (no reachable contact)'} · ${T.hhmm(h.created_at)} · ${SH.esc(h.handoff_id)}</span></summary><div class="body"><p class="nofield">Loading record…</p></div>`;
        el.addEventListener('toggle', () => el.open && this.load(h, el.querySelector('.body')));
        el.addEventListener('mouseenter', () => this.o.onhover && this.o.onhover(h.shipment_id, true));
        el.addEventListener('mouseleave', () => this.o.onhover && this.o.onhover(h.shipment_id, false));
        this.root.append(el);
        if (this.o.openFirst && h === list[0]) { el.open = true; }
      }
    }
    async load(h, body) {
      let r = this.cache[h.handoff_id];
      if (!r) {
        // GET /api/handoff/{id} (handoff.md §3.5) is not in this build: only ask when it is switched on.
        if (SH.HANDOFF_RECORD_API) { try { const res = await SH.api('/api/handoff/' + encodeURIComponent(h.handoff_id)); r = res.ok ? await res.json() : null; } catch (e) { r = null; } }
        if (r) this.cache[h.handoff_id] = r;
      }
      if (!r) { body.innerHTML = `<p class="nofield">The full record is stored (handoffs.record_json) but this build doesn’t expose it. Ask the coordinator queue for ${SH.esc(h.handoff_id)}.</p>`; return; }
      const f = r.facts || {};
      const opt = (o) => (typeof o === 'string' ? o : `${o.dock_code} ${T.hhmm(o.slot_start)}`);
      const row = (k, v) => (v == null || v === '' ? '' : `<dt>${SH.esc(k)}</dt><dd>${SH.esc(v)}</dd>`);
      body.innerHTML = `<div class="next"><b>Next step for the coordinator</b>${SH.esc(r.recommended_action)}</div>
        <p style="margin:0">${SH.esc(r.summary)}</p>
        <dl>${row('recipient', r.recipient_contact_id ? r.recipient_contact_id + ' · ' + r.delivery_status : 'none on duty · ' + r.delivery_status)}${row('thread', r.thread_id)}${row('driver', f.driver_id)}${row('phone', f.driver_phone)}${row('dock type', f.required_dock_type)}${row('cold chain', f.temperature_control_required ? 'yes' : 'no')}${row('load', f.load_weight_kg != null ? f.load_weight_kg + ' kg' : null)}${row('driver ETA', f.eta_time)}${row('cause', f.delay_reason)}${row('language', f.language)}${row('options tried', (r.options_tried || []).map(opt).join(', ') || 'none')}${row('needs approval', (r.needs_approval_options || []).map(opt).join(', ') || 'none')}</dl>`;
    }
  };

  /* Integrity verdict card (research D5): a test report, never a live counter. */
  SH.verdict = function (root, j, compact) {
    if (compact === 'line') {
      root.classList.add('line');
      root.innerHTML = j ? `<span class="ok-ic" aria-hidden="true">✓</span><div><div class="big">${j.total_conflicts} double-bookings in ${j.total_runs} race runs</div><div class="src">${Object.keys(j.races || {}).length} race types, ${(j.invariants || []).length} invariants, run concurrently by ${SH.esc(j.command || 'make integrity')} on ${SH.esc((j.generated_at || '').slice(0, 10))}. Test run, not live traffic.</div></div>`
        : '<div class="src">Integrity proof not loaded. Run make integrity (eval/results/integrity.json).</div>';
      return;
    }
    if (j && compact) { const d = j.generated_at; root.innerHTML = `<div class="lbl"><span>Integrity proof</span><b>TEST RUN, NOT LIVE</b></div><div class="big">${j.total_runs} race runs · <em>${j.total_conflicts} double-bookings</em></div><div class="src">${Object.keys(j.races || {}).length} race types · ${(j.invariants || []).length} invariants · ${SH.esc(j.command || 'make integrity')} · ${d.slice(0, 10)}</div>`; return; }
    if (!j) { root.innerHTML = `<div class="lbl"><span>Integrity</span><b>TEST RUN</b></div><p style="margin:0">Proof not loaded. Run <span class="mono">make integrity</span> and see eval/results/integrity.json.</p>`; return; }
    const races = Object.entries(j.races || {});
    const d = j.generated_at;
    root.innerHTML = `<div class="lbl"><span>Integrity proof</span><b>TEST RUN, NOT LIVE</b></div>
      <div class="big">${j.total_runs} concurrent race runs<br><em>${j.total_conflicts} double-bookings</em></div>
      <ul>${races.map(([k, r]) => `<li>${SH.esc(k.replace(/_/g, ' '))}: ${r.runs} runs, ${r.conflicts} conflicts</li>`).join('')}</ul>
      <div class="src">${(j.invariants || []).length} invariants checked · ${SH.esc(j.command || 'make integrity')} · ${d.slice(8, 10)} ${'JanFebMarAprMayJunJulAugSepOctNovDec'.substr((+d.slice(5, 7) - 1) * 3, 3)} ${d.slice(0, 4)} ${d.slice(11, 16)} IST</div>`;
  };
})();
