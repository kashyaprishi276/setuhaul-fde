/* SH.Phone: the driver's chat, as a driver sees it. No trace, no IDs, no AI badge on this surface.
   Reads: POST /api/chat → {thread_id, reply, state, turns_left, trace}; optional GET /api/thread/{id}
   → {options_json, facts_json.held, appointment_id} for richer buttons and the pass card.
   Every fallback is plain text: the reply string is always shown exactly as the server sent it. */
(function () {
  'use strict';
  const T = SH.time;
  const UI = {
    en: { read: 'Reading your message…', check: 'Checking docks…', retry: 'Not delivered. Tap to retry', yes: 'YES, book it', no: 'No', handed: 'Handed to a person', cap: 'This demo session has used its message allowance. Press “Reset demo” on the board to start again.', down: 'No connection to SetuHaul. Your message is kept; tap retry.', ph: 'Type a message', send: 'Send', sub: 'Dock appointments · replies in your language', gate: 'GATE BY', dock: 'DOCK', booked: 'BOOKED', unload: 'unload', ship: 'shipment', appt: 'appointment', pin: 'Your dock' },
    'hi-Latn': { read: 'Aapka message padh rahe hain…', check: 'Dock check kar rahe hain…', retry: 'Nahi gaya. Dobara bhejne ke liye tap karein', yes: 'YES, book karo', no: 'No', handed: 'Ek vyakti ko diya gaya', cap: 'Is demo session ke messages khatam. Board par “Reset demo” dabaiye.', down: 'SetuHaul se connection nahi. Message rakha hai; retry dabaiye.', ph: 'Message likhiye', send: 'Bhejo', sub: 'Dock appointment · aapki bhasha mein', gate: 'GATE BY', dock: 'DOCK', booked: 'BOOKED', unload: 'unload', ship: 'shipment', appt: 'appointment', pin: 'Aapka dock' },
    hi: { read: 'आपका मैसेज पढ़ रहे हैं…', check: 'डॉक देख रहे हैं…', retry: 'नहीं गया। दोबारा भेजने के लिए टैप करें', yes: 'YES, बुक करें', no: 'No', handed: 'एक व्यक्ति को सौंपा गया', cap: 'इस डेमो सेशन के मैसेज खत्म। बोर्ड पर “Reset demo” दबाएँ।', down: 'SetuHaul से कनेक्शन नहीं। मैसेज रखा है; retry दबाएँ।', ph: 'मैसेज लिखें', send: 'भेजें', sub: 'डॉक अपॉइंटमेंट · आपकी भाषा में', gate: 'GATE BY', dock: 'DOCK', booked: 'BOOKED', unload: 'unload', ship: 'shipment', appt: 'appointment', pin: 'आपका डॉक' },
  };
  const PERSON = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6" fill="none" stroke="currentColor" stroke-width="2"/></svg>';

  SH.Phone = class {
    constructor(root, opts = {}) {
      this.root = root; this.o = opts; this.lang = 'en'; this.state = null; this.thread = null; this.busy = false; this.locked = false;
      root.className = 'wd-phone ' + (opts.cls || '') + (opts.bare ? ' bare' : '');
      root.innerHTML = `<div class="wd-status"><span class="clock num">--:--</span><span class="who">${opts.badge ? `<span class="badge">${SH.esc(opts.badge)}</span>` : ''}<span class="nm"></span></span></div>
        <div class="wd-head"><div class="wd-av" aria-hidden="true">SH</div><div><b>SetuHaul Dock Desk</b><small class="sub"></small></div></div>
        <div class="wd-pin" hidden></div>
        <div class="wd-log" role="log" aria-live="polite"></div>
        <div class="wd-quick"></div>
        <div class="wd-locked" hidden></div>
        <form class="wd-compose"><input aria-label="Message" autocomplete="off"><button type="submit">Send</button></form>`;
      this.$ = (s) => root.querySelector(s);
      this.log = this.$('.wd-log'); this.quick = this.$('.wd-quick');
      this.$('form').addEventListener('submit', (e) => { e.preventDefault(); const i = this.$('input'); if (i.value.trim()) { this.send(i.value); i.value = ''; } });
      this.quick.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) this.send(b.dataset.t); });
      this.tick = this.tick.bind(this); setInterval(this.tick, 1000);
      this.setDriver(opts.driver);
    }
    get ui() { return UI[this.lang] || UI.en; }
    tick() { const n = SH.clock.now(); if (n != null) this.$('.clock').textContent = T.hhmm(T.iso(n)); }
    setDriver(d) {
      this.driver = d; this.thread = null; this.state = null; this.lang = 'en';
      this.log.innerHTML = ''; this.quick.innerHTML = ''; this.$('.wd-pin').hidden = true;
      this.$('.nm').textContent = d ? d.driver_id : '';
      this.chrome();
      if (!d) this.sys('Pick a driver in the demo panel.');
    }
    chrome() {
      this.$('.sub').textContent = this.ui.sub; this.$('input').placeholder = this.ui.ph; this.$('form button').textContent = this.ui.send;
      this.$('input').disabled = this.$('form button').disabled = !this.driver || this.locked;
    }
    sys(text, err) { const d = document.createElement('div'); d.className = 'sys' + (err ? ' err' : ''); d.textContent = text; this.log.append(d); this.scroll(); return d; }
    scroll() { this.log.scrollTop = this.log.scrollHeight; }
    bubble(cls, text, tm) {
      const d = document.createElement('div'); d.className = 'msg ' + cls; d.lang = this.lang === 'hi' ? 'hi' : 'en';
      d.textContent = text;
      if (tm) { const s = document.createElement('span'); s.className = 'tm'; s.textContent = tm; d.append(s); }
      this.log.append(d); this.scroll(); return d;
    }
    async send(text, retry) {
      if (!this.driver || this.busy || this.locked) return;
      const id = retry ? retry.id : (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now());
      const n = SH.clock.now();
      const me = retry ? retry.el : this.bubble('me', text, n ? T.hhmm(T.iso(n)) : '');
      if (retry) { me.classList.remove('failed'); me.querySelector('.retry')?.remove(); }
      this.busy = true; this.quick.innerHTML = '';
      const ty = document.createElement('div'); ty.className = 'typing'; ty.innerHTML = `<span class="dots"><i></i><i></i><i></i></span><span class="l">${SH.esc(this.ui.read)}</span>`;
      this.log.append(ty); this.scroll();
      const phase = setTimeout(() => { ty.querySelector('.l').textContent = this.ui.check; }, 900); // client timing only, claims nothing
      const sent = performance.now();
      if (this.o.onsend) this.o.onsend({ text, sent });
      let res, body;
      try {
        res = await SH.api('/api/chat', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ driver_id: this.driver.driver_id, text, client_msg_id: id }) });
        body = await res.json();
      } catch (e) {
        clearTimeout(phase); ty.remove(); this.busy = false;
        me.classList.add('failed');
        const b = document.createElement('button'); b.className = 'retry'; b.textContent = this.ui.retry;
        b.onclick = () => this.send(text, { id, el: me }); // same client_msg_id: the server dedupes
        me.append(b); this.scroll();
        if (this.o.onerror) this.o.onerror('down');
        return;
      }
      clearTimeout(phase); ty.remove(); this.busy = false;
      if (res.status === 401) { if (this.o.onerror) this.o.onerror('auth'); me.classList.add('failed'); return; }
      if (res.status === 429) { this.lock(this.ui.cap); return; }
      if (!res.ok) { this.sys(body.detail || body.error || 'Something went wrong. Nothing was booked.', true); return; }
      const recv = performance.now();
      const tr = body.trace || null;
      if (tr && tr.facts && tr.facts.language) this.lang = tr.facts.language;
      if (tr && tr.at) SH.clock.sync(tr.at);
      this.state = body.state;
      let thread = null;
      try { const r = await SH.api('/api/thread/' + encodeURIComponent(body.thread_id)); if (r.ok) thread = await r.json(); } catch (e) { thread = null; }
      if (thread && thread.language) this.lang = thread.language;
      this.thread = thread;
      this.chrome();
      this.renderReply(body, tr, thread);
      this.renderQuick(body, tr, thread);
      this.scroll();
      if (this.o.onturn) this.o.onturn({ text, sent, recv, res: body, thread, driver: this.driver });
    }
    renderReply(body, tr, th) {
      const tm = tr && tr.at ? T.hhmm(tr.at) : '';
      const out = tr && tr.outcome;
      const held = th && th.facts_json && th.facts_json.held;
      if (body.state === 'CONFIRMED' && out && out.result === 'CONFIRMED') {
        const u = this.ui;
        const gate = held ? T.hhmm(held.report_by) : null;
        const p = document.createElement('div'); p.className = 'pass'; p.lang = this.lang === 'hi' ? 'hi' : 'en';
        p.innerHTML = `<div class="top"><span>✓ ${u.booked}</span><span>${SH.esc(tm)}</span></div>
          <div class="prim"><div><small>${u.dock}</small><b>${SH.esc(out.dock)}</b></div><div><small>${u.gate}</small><b>${gate ? SH.esc(gate) : '—'}</b></div></div>
          <div class="perf"></div>
          <div class="sec"><div><small>${u.unload}</small>${SH.esc(out.start)}</div><div><small>${u.ship}</small>${SH.esc(this.driver.shipments[0].shipment_id)}</div><div><small>${u.appt}</small>${SH.esc(th && th.appointment_id ? th.appointment_id.slice(0, 10) : '—')}</div></div>
          <div class="said"></div>`;
        p.querySelector('.said').textContent = body.reply;
        this.log.append(p); this.scroll();
        const pin = this.$('.wd-pin'); pin.hidden = false;
        pin.innerHTML = `<span>${SH.esc(u.pin)}</span><span class="big">${SH.esc(out.dock)}</span><span>${u.gate}</span><span class="big">${gate ? SH.esc(gate) : SH.esc(out.start)}</span>`;
        return;
      }
      if (body.state === 'ESCALATED') {
        const d = this.bubble('bot esc', '', tm);
        d.insertAdjacentHTML('afterbegin', `<div class="eh">${PERSON}<span>${SH.esc(this.ui.handed)}</span></div>`);
        d.insertBefore(document.createTextNode(body.reply), d.querySelector('.tm'));
        return;
      }
      this.bubble(body.state === 'HELD' ? 'bot held' : 'bot', body.reply, tm);
    }
    renderQuick(body, tr, th) {
      const q = this.quick; q.innerHTML = '';
      const add = (t, html) => { const b = document.createElement('button'); b.type = 'button'; b.dataset.t = t; b.innerHTML = html; q.append(b); };
      if (body.state === 'OPTIONS_SHOWN') {
        const opts = th && th.options_json ? th.options_json : null;
        const n = opts ? opts.length : (tr && tr.outcome && tr.outcome.options) || 3;
        for (let i = 0; i < Math.min(3, n); i++) {
          const o = opts && opts[i];
          add(String(i + 1), `<span class="n">${i + 1}</span>${o ? `<small>${SH.esc(T.hhmm(o.slot_start))} ${SH.esc(o.dock_code)}</small>` : ''}`);
        }
      } else if (body.state === 'HELD') {
        add('YES', SH.esc(this.ui.yes)); add('No', SH.esc(this.ui.no));
      }
    }
    lock(text) { this.locked = true; const l = this.$('.wd-locked'); l.hidden = false; l.textContent = text; this.quick.innerHTML = ''; this.chrome(); }
    unlock() { this.locked = false; this.$('.wd-locked').hidden = true; this.chrome(); }
  };
})();
