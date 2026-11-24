/* SH.Trace: the seam. Two physical lanes: left "Model · words only", right "Code · decides".
   Reads the per-turn `trace` that /api/chat returns on main (fb84e98, decision D14):
   {at, state_before, state_after, facts|null, steps[{tool, picked_by, decided_by, verdict, why?, result}],
    outcome{result, slot_id?, dock?, start?, expires_at?, reason_code?, urgency?, options?}, lost|null, reply_check}
   The model owns `facts` and each step's `tool`. Everything else is drawn in the code lane, by construction.
   With no trace (older server, or null), it degrades to the state change from /api/chat, and says so. */
(function () {
  'use strict';
  const T = SH.time;
  const E = SH.esc;
  const FACT_LABEL = { eta_time: 'ETA', delay_minutes: 'late by', delay_reason: 'cause', earliest_wanted: 'after', intent: 'intent', chosen_option: 'picked', language: 'lang', latest_finish: 'leave by', vague_time: 'vague time', safety_concern: 'safety', shipment_hint: 'hint', cause_resolved: 'resolved', eta_window: 'window' };
  const fmtFact = (k, v) => (k === 'delay_minutes' ? v + ' min' : k === 'language' ? (SH.LANG[v] || v) : String(v));
  const RESULT = (r) => {
    if (!r) return '';
    if (r.outcome) return r.outcome;
    if (r.options != null) return `${r.options} option${r.options === 1 ? '' : 's'}${r.needs_approval ? ` · ${r.needs_approval} need approval` : ''}`;
    if (r.status) return r.status;
    if (r.reason) return `${r.reason} → ${r.to}`;
    if (r.released != null) return r.released ? 'released' : 'nothing to release';
    if (r.appointment !== undefined) return r.appointment || 'no appointment';
    return Object.entries(r).map(([k, v]) => `${k}: ${v}`).join(' · ');
  };
  const verdClass = (res) => ({ CONFIRMED: 'ok', HELD: 'hold', OPTIONS_SHOWN: 'ok', ESCALATED: 'esc' })[res] || 'ok';
  const GL = { CONFIRMED: '●', HELD: '◔', OPTIONS_SHOWN: '○', ESCALATED: '▲' };

  SH.Trace = class {
    constructor(root, opts = {}) {
      this.root = root; this.o = opts;
      root.classList.add('tr');
      root.innerHTML = `<div class="tr-head"><div class="m">Model<small>words only: reads, picks a tool, words the reply</small></div><div class="c">Code<small>decides: checks, holds, books, refuses</small></div></div><div class="tr-inner"><p class="tr-empty">Send a driver message. Each turn is drawn here: what the model did on the left, what code decided on the right.</p></div>`;
      this.inner = root.querySelector('.tr-inner');
      this.tick = this.tick.bind(this); setInterval(this.tick, 250);
    }
    render(turn) {
      if (!turn) return;
      const { res, driver } = turn;
      const tr = res.trace;
      const ship = driver && driver.shipments[0];
      const said = `<div class="tr-said" lang="${tr && tr.facts && tr.facts.language === 'hi' ? 'hi' : 'en'}"><small>${E(driver ? driver.driver_id : '')} said${tr ? ' · ' + T.hms(tr.at) : ''}</small>${E(turn.text)}</div>`;
      const cells = [];
      const m = (k, v) => cells.push(`<div class="tr-step m"><div class="k">✎ ${k}</div><div class="v">${v}</div></div>`);
      const c = (k, v) => cells.push(`<div class="tr-step c"><div class="k">⚙ ${k}</div><div class="v">${v}</div></div>`);
      const gap = (side) => cells.push(`<div style="grid-column:${side}"></div>`);
      if (!tr) {
        this.inner.innerHTML = `<div class="tr-degraded">Trace not available from this server. Showing only the state change that /api/chat returns.</div>${said}<div class="tr-body">` +
          `<div class="tr-step m"><div class="k">✎ read message</div><div class="v">facts not exposed</div></div><div></div><div></div>` +
          `<div class="tr-step c last"><div class="k">⚙ state</div><div class="v">${E(res.state)}</div></div></div>`;
        return;
      }
      // 1. model reads
      if (tr.facts) {
        const chips = Object.entries(tr.facts).filter(([k]) => FACT_LABEL[k]).map(([k, v]) => `<span class="chip llm"><i>LLM</i>${E(FACT_LABEL[k])} ${E(fmtFact(k, v))}</span>`).join('');
        m('read message', `<div class="tr-chips">${chips || 'no facts'}</div>`);
      } else m('read message', `<span class="verd no">✕ model unavailable</span>`);
      gap(2);
      // 2. code looks up what the DB holds (never asks the driver for it)
      gap(1);
      c('known from DB', `<div class="tr-chips">${ship ? `<span class="chip db"><i>DB</i>${E(ship.shipment_id)}</span><span class="chip db"><i>DB</i>${E(ship.dock_type)}</span><span class="chip db"><i>DB</i>planned ${E(T.hhmm(ship.planned_eta))}</span>` : ''}<span class="chip code"><i>STATE</i>${E(tr.state_before)}</span></div>`);
      // 3. each tool: model picks, code runs or refuses
      for (const s of tr.steps || []) {
        m('picked tool', `<span class="mono">${E(s.tool)}</span>`);
        gap(2); gap(1);
        if (s.verdict === 'refused') c('refused', `<span class="verd no">✕ REFUSED</span> ${E(s.why || '')}`);
        else c(E(s.tool), `<span class="mono">${E(RESULT(s.result))}</span>`);
      }
      if (!(tr.steps || []).length && tr.facts) { m('picked', 'reply only, no tool'); gap(2); }
      // 4. outcome, decided by code (the loser's bounce first)
      gap(1);
      let v = '';
      if (tr.lost) v += `<div style="margin-bottom:6px"><span class="verd no">✕ ${E(tr.lost.result)}</span> <span class="mono">${E(tr.lost.dock)} ${E(tr.lost.start)}</span><br>${E(tr.lost.reason)} · re-checked at commit</div>`;
      const o = tr.outcome || {};
      v += `<span class="verd ${verdClass(o.result)}">${GL[o.result] || '·'} ${E(o.result)}</span>`;
      if (o.dock) v += ` <span class="mono">${E(o.dock)} ${E(o.start)}</span>`;
      if (o.options != null) v += ` <span class="mono">${o.options} shown, none held</span>`;
      if (o.reason_code) v += `<br><span class="mono">${E(o.reason_code)} · ${E(o.urgency || '')}</span>`;
      if (o.expires_at) v += `<br><span class="mono ttlx" data-exp="${E(o.expires_at)}">hold until ${E(T.hms(o.expires_at))}</span>`;
      c('outcome', v);
      // 5. wording, then the reply check (D8)
      const rc = tr.reply_check || { result: 'not_worded', problems: [] };
      if (rc.result === 'template' || rc.result === 'not_worded') { gap(1); }
      else { m('worded reply', `in ${E(SH.LANG[(tr.facts || {}).language] || 'EN')}`); gap(2); gap(1); }
      const rcText = { passed: '✓ passed: every time and dock came from code', reworded: '↻ reworded once, then passed', template: '▣ fixed template used (model not trusted this turn)', not_worded: 'no model wording this turn' }[rc.result] || rc.result;
      c('reply check', `<span class="mono">${E(rcText)}</span>${rc.problems && rc.problems.length ? `<br><span class="mono">${E(rc.problems.join('; '))}</span>` : ''}`);
      this.inner.innerHTML = `${said}<div class="tr-body">${cells.join('')}</div><div class="tr-foot">${E(tr.state_before)} → ${E(tr.state_after)} · ${T.hms(tr.at)} · round trip ${Math.round(turn.recv - turn.sent)} ms · picked by model, decided by code</div>`;
      const steps = this.inner.querySelectorAll('.tr-step'); if (steps.length) steps[steps.length - 1].classList.add('last');
    }
    tick() {
      const n = SH.clock.now(); if (n == null) return;
      for (const el of this.inner.querySelectorAll('.ttlx')) {
        const left = T.ms(el.dataset.exp) - n;
        el.textContent = left > 0 ? `hold until ${T.hms(el.dataset.exp)} · ${T.mmss(left)} left` : `hold until ${T.hms(el.dataset.exp)} · TTL passed, server expires it`;
      }
    }
  };
})();
