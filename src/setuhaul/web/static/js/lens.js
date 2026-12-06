/* D17 "X-Ray" helpers for /docks (?lens=1) and the Driver app.
   SH.Lens.load(shipment)  → GET /api/feasibility JSON, or null (fallback: plain board + "Verdicts not loaded").
   SH.Lens.checklist(el, j) → "Code checked 79 slots for SHP1006: 5 fit · 60 refused · 14 past", per-reason
                             counts in code's own enum names. Every number comes from the response.
   SH.decisions(trace)     → code's decisions this turn as sentences, each with its enum name.
   SH.wire(el, reply, cells) → the reply text with every dock code and HH:MM underlined; tokens that name a
                             lit cell (dock + start on the same line) get data-slot so a line can be drawn.
                             Unmatched tokens get no line: never guess. */
(function () {
  'use strict';
  const T = SH.time, E = SH.esc;

  SH.Lens = {
    async load(shipmentId) {
      try {
        const r = await SH.api('/api/feasibility?shipment_id=' + encodeURIComponent(shipmentId));
        return r.ok ? await r.json() : null;
      } catch (e) { return null; }
    },
    checklist(el, j, opts = {}) {
      if (!j) { el.innerHTML = `<span class="cl-none">Verdicts not loaded${opts.shipment ? ' for ' + E(opts.shipment) : ''}. The board shows bookings only.</span>`; el.classList.add('off'); return; }
      el.classList.remove('off');
      const n = j.counts;
      const reasons = Object.entries(n.by_reason || {});
      const eta = j.eta_used || {};
      el.innerHTML = `<div class="cl-main"><span class="cl-who ${E(opts.cls || '')}">${E(opts.badge || '')}</span>Code checked <b>${n.checked}</b> slots for <b class="mono">${E(j.shipment_id)}</b>: <span class="fit">${n.feasible} fit</span> · <span class="ref">${n.refused} refused</span> · <span class="pst">${n.past} past</span>${n.needs_approval ? ` · <span class="apr">${n.needs_approval} need a person</span>` : ''}</div>` +
        `<div class="cl-why">${reasons.map(([k, v]) => `<span class="rz"><b>${v}</b> ${E(k)}</span>`).join('')}<span class="cl-eta">ETA ${E(T.hhmm(eta.earliest))}${eta.latest !== eta.earliest ? '–' + E(T.hhmm(eta.latest)) : ''} (${eta.source === 'thread' ? 'from this chat' : 'from the DB'})${j.filters && j.filters.earliest_wanted ? ` · driver asked after ${E(T.hhmm(j.filters.earliest_wanted))}` : ''}</span></div>`;
    },
    // one cell's verdict for the inspect line (exact enum names)
    inspect(el, v, slotId, j) {
      if (!j) { el.textContent = ''; return; }
      if (!v) { el.innerHTML = `<span class="mono">${E(slotId)}</span> · not evaluated`; return; }
      el.innerHTML = `<span class="mono">${E(v.dock_code)} ${E(T.hhmm(v.start))} · ${E(v.slot_id)}</span> → <b class="v-${E(v.verdict)}">${E(v.verdict)}</b>${v.past ? ' (past)' : ''}${v.reasons.length ? ' · ' + v.reasons.map((r) => `<span class="enum">${E(r)}</span>`).join(' ') : ''}${v.offered_rank ? ` · offered as <b>${v.offered_rank}</b>` : ''}`;
    },
  };

  const LOST = {
    TAKEN_BY_OTHER: 'slot taken by another truck',
    EXPIRED: 'the hold ran out',
    NO_LONGER_FEASIBLE: 'the slot no longer fits this truck',
    NOT_FOUND: 'the hold is no longer active',
  };
  // Code's decisions as sentences, the enum small beneath (stage §7).
  SH.decisions = function (tr, state) {
    if (!tr) return [{ s: 'Trace not available from this server.', e: state || '' }];
    const out = [];
    for (const st of tr.steps || []) {
      // D27: code's own steps. Reopen decides who owns an escalated chat.
      if (st.tool === 'reopen') {
        const r = st.result || {};
        if (st.verdict === 'refused') out.push({ s: `Code kept the case with a person: ${st.why || ''}`, e: `reopen refused · ${r.case || ''}`, cls: 'esc' });
        else out.push({ s: r.closed_by_agent ? `Code closed case ${r.case} and took the chat back: ${st.why || ''}` : `Code gave the chat back to the agent: ${st.why || ''}`, e: `reopen · ${r.case || ''}`, cls: 'ok' });
      } else if (st.picked_by === 'code' && st.verdict === 'ran') out.push({ s: 'Question limit: code searched from the planned arrival (low confidence).', e: `${st.tool} · picked by code`, cls: '' });
      else if (st.verdict === 'refused') out.push({ s: `Code refused the model's pick ${st.tool}: ${st.why || 'not allowed'}`, e: 'refused', cls: 'no' });
    }
    if (tr.lost) out.push({ s: `Code refused hold: ${LOST[tr.lost.result] || tr.lost.reason}`, e: tr.lost.result || 'not booked', sub: 're-checked at commit', cls: 'no', lost: true });
    const o = tr.outcome || {};
    if (o.result === 'HELD') out.push({ s: `Code placed a hold on ${o.dock} ${o.start}. Not booked until YES.`, e: 'HELD', cls: 'hold' });
    else if (o.result === 'CONFIRMED') out.push({ s: `Code booked ${o.dock} ${o.start}.`, e: 'CONFIRMED', cls: 'ok' });
    else if (o.result === 'OPTIONS_SHOWN') out.push({ s: `Code found ${o.options} slot${o.options === 1 ? '' : 's'} that fit. Nothing held yet.`, e: 'OPTIONS_SHOWN', cls: 'ok' });
    else if (o.result === 'ESCALATED') out.push({ s: 'Code found no safe slot and handed this to a person.', e: `ESCALATED · ${o.reason_code || ''} · ${o.urgency || ''}`, cls: 'esc' });
    else out.push({ s: `No booking change this turn.`, e: o.result || tr.state_after || '', cls: '' });
    return out;
  };
  SH.decisionsHTML = function (list) {
    return list.map((d) => `<div class="dec ${E(d.cls || '')}"><div class="ds">${E(d.s)}</div><div class="de">${E(d.e)}${d.sub ? ` · <b>${E(d.sub)}</b>` : ''}</div></div>`).join('');
  };
  SH.D8 = function (rc) {
    const r = (rc && rc.result) || 'not_worded';
    return { passed: 'D8 ✓ passed', reworded: 'D8 ↻ reworded', template: 'D8 ▣ template' }[r] || 'D8 · no model wording';
  };

  // cells: [{slot_id, dock_code, hhmm}] lit by code for this truck (offered ranks, held/booked/lost slot).
  SH.wire = function (el, reply, cells) {
    el.textContent = '';
    const lines = String(reply || '').split('\n');
    lines.forEach((line, li) => {
      const docks = line.match(/\bD\d\b/g) || [];
      const re = /\b(D\d)\b|\b(\d{1,2}:\d{2})\b/g;
      let last = 0, m;
      while ((m = re.exec(line))) {
        if (m.index > last) el.append(document.createTextNode(line.slice(last, m.index)));
        const tok = m[0];
        const span = document.createElement('span'); span.className = 'tok'; span.textContent = tok;
        let hit = null;
        if (m[2]) { const hh = tok.padStart(5, '0'); hit = cells.find((c) => c.hhmm === hh && docks.includes(c.dock_code)); }
        else {
          const times = (line.match(/\b\d{1,2}:\d{2}\b/g) || []).map((t) => t.padStart(5, '0'));
          hit = cells.find((c) => c.dock_code === tok && times.includes(c.hhmm));
        }
        if (hit) { span.dataset.slot = hit.slot_id; span.classList.add('wired'); }
        el.append(span);
        last = m.index + tok.length;
      }
      if (last < line.length) el.append(document.createTextNode(line.slice(last)));
      if (li < lines.length - 1) el.append(document.createElement('br'));
    });
  };

  // Thin connector lines from wired tokens to their board cells, drawn in one fixed SVG overlay.
  SH.Wires = class {
    constructor() {
      this.svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      this.svg.setAttribute('class', 'wires'); this.svg.setAttribute('aria-hidden', 'true');
      document.body.append(this.svg);
      this.pairs = [];
      const redraw = () => this.draw();
      addEventListener('resize', redraw); addEventListener('scroll', redraw, true);
      setInterval(redraw, 500);
    }
    set(pairs, cls) { this.pairs = pairs; this.cls = cls || ''; this.draw(); }
    draw() {
      const W = innerWidth, H = innerHeight;
      this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
      let html = '';
      for (const [tok, cell] of this.pairs) {
        if (!tok.isConnected || !cell || !cell.isConnected) continue;
        const a = tok.getBoundingClientRect(), b = cell.getBoundingClientRect();
        if (!a.width || !b.width) continue;
        // start at the edge of the reply box, level with the token, so no line crosses the words
        const box = (tok.closest('.blk') || tok.parentElement).getBoundingClientRect();
        const x1 = box.right, y1 = a.top + a.height / 2;
        const toLeft = b.left > a.right;
        const x2 = toLeft ? b.left : b.left + b.width / 2, y2 = toLeft ? b.top + b.height / 2 : b.bottom;
        const mx = (x1 + x2) / 2;
        html += `<path class="${this.cls}" d="M${x1.toFixed(1)},${y1.toFixed(1)} C${mx.toFixed(1)},${y1.toFixed(1)} ${mx.toFixed(1)},${y2.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}"/><circle class="${this.cls}" cx="${x2.toFixed(1)}" cy="${y2.toFixed(1)}" r="3"/>`;
      }
      this.svg.innerHTML = html;
    }
  };
})();
