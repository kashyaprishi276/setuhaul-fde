/* SH.Phone: the driver's chat, as a driver sees it. No trace, no IDs, no AI badge on this surface.
   Round 4: it lives inside the Driver app's floating "Dispatch assistant" widget (driver.html), which
   draws its own header, so the phone status bar and head are not rendered. opts.chips adds a row of
   quick-reply chips (each sends its text through the same /api/chat path as typing).
   Reads: POST /api/chat → {thread_id, reply, state, turns_left, trace}; GET /api/thread/{id}
   → {options_json, facts_json.held, appointment_id} for numbered buttons and the clearance card.
   Every fallback is plain text: the reply string is always shown exactly as the server sent it.
   opts.shipment() (round 5, D25): the load the driver selected in the Driver app, sent as
   shipment_id so code can tell the driver's own live loads apart; null sends nothing.
   D17: HELD and CONFIRMED turns get the clearance card (Dock · Gate by · Unload) above the reply;
   Round 4 styles it in portal.css, same data.
   Voice (docs/specs/voice-spec.md §B): every SHVoice call is guarded by `window.SHVoice &&`; without
   it the mic and 🔊 controls stay hidden. Dictation fills the composer and is never auto-sent. */
(function () {
  'use strict';
  const T = SH.time;
  const HL = { read: 'Aapka message padh rahe hain…', check: 'Dock check kar rahe hain…', retry: 'Nahi gaya. Dobara bhejne ke liye tap karein', yes: 'YES, book karo', no: 'No', handed: 'Ek vyakti ko diya gaya', cap: 'Is demo session ke messages khatam. Board par “Reset demo” dabaiye.', ph: 'Message likhiye', send: 'Bhejo', sub: 'Dock appointment · aapki bhasha mein', confirm: 'Confirm karne ke liye YES bhejiye', booked: 'Booked', held: 'Held · not booked yet' };
  const UI = {
    en: { read: 'Reading your message…', check: 'Checking docks…', retry: 'Not delivered. Tap to retry', yes: 'YES, book it', no: 'No', handed: 'Handed to a person', cap: 'This demo session has used its message allowance. Press “Reset demo” on the board to start again.', ph: 'Type a message', send: 'Send', sub: 'Dock appointments · replies in your language', confirm: 'Reply YES to confirm', booked: 'Booked', held: 'Held · not booked yet' },
    hinglish: HL, 'hi-Latn': HL,
    hi: { read: 'आपका मैसेज पढ़ रहे हैं…', check: 'डॉक देख रहे हैं…', retry: 'नहीं गया। दोबारा भेजने के लिए टैप करें', yes: 'YES, बुक करें', no: 'No', handed: 'एक व्यक्ति को सौंपा गया', cap: 'इस डेमो सेशन के मैसेज खत्म। बोर्ड पर “Reset demo” दबाएँ।', ph: 'मैसेज लिखें', send: 'भेजें', sub: 'डॉक अपॉइंटमेंट · आपकी भाषा में', confirm: 'पक्का करने के लिए YES भेजें', booked: 'Booked', held: 'Held · not booked yet' },
  };
  const TTL_MS = 300e3;
  const PERSON = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6" fill="none" stroke="currentColor" stroke-width="2"/></svg>';
  const V = () => window.SHVoice || null;

  SH.Phone = class {
    constructor(root, opts = {}) {
      this.root = root; this.o = opts; this.lang = 'en'; this.state = null; this.thread = null; this.busy = false; this.locked = false;
      this.dictated = false; this.voiceOff = false; this.rec = null;
      root.className = 'wd-phone ' + (opts.cls || '') + (opts.bare ? ' bare' : '');
      root.innerHTML = `<div class="wd-vc" hidden><span class="vl">Voice</span><select class="vlang" aria-label="Voice language"></select><button type="button" class="voff" aria-pressed="false" title="Stop reading replies aloud">🔊 on</button></div>
        <div class="wd-log" role="log" aria-live="polite"></div>
        <div class="wd-quick"></div>
        <div class="wd-chips" aria-label="Quick replies"></div>
        <div class="wd-locked" hidden></div>
        <form class="wd-compose"><input aria-label="Message" autocomplete="off"><button type="button" class="mic" hidden aria-label="Tap or hold to talk" title="Tap or hold to talk">🎤</button><button type="submit" class="snd">Send</button></form>
        <div class="wd-verr" hidden role="alert"></div>`;
      this.$ = (s) => root.querySelector(s);
      this.log = this.$('.wd-log'); this.quick = this.$('.wd-quick'); this.input = this.$('input');
      this.$('form').addEventListener('submit', (e) => {
        e.preventDefault();
        const t = this.input.value;
        if (t.trim()) { const mode = this.dictated ? 'voice' : 'text'; this.input.value = ''; this.dictated = false; this.send(t, null, mode); }
      });
      this.quick.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) this.send(b.dataset.t, null, 'text'); });
      this.chipsEl = this.$('.wd-chips');
      this.chipsEl.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) this.send(b.dataset.t, null, 'text'); });
      this.setChips(opts.chips || []);
      this.tick = this.tick.bind(this); setInterval(this.tick, 250);
      this.initVoice();
      this.setDriver(opts.driver);
    }
    get ui() { return UI[this.lang] || UI.en; }
    tick() {
      const n = SH.clock.now(); if (n == null) return;
      for (const c of this.log.querySelectorAll('.clear.HELD[data-exp]')) {
        const left = T.ms(c.dataset.exp) - n;
        const ring = c.querySelector('.ring'), ttl = c.querySelector('.ttl');
        if (ring) ring.style.setProperty('--p', Math.max(0, Math.min(1, left / TTL_MS)).toFixed(4));
        if (ttl) ttl.textContent = left > 0 ? T.mmss(left) : '0:00…'; // code expires it, not this ring
      }
    }
    /* ---------- voice (SHVoice, another agent's file) ---------- */
    initVoice() {
      const sv = V();
      const sup = sv && sv.supported ? sv.supported() : { listen: false, speak: false };
      this.canListen = !!(sv && sup.listen); this.canSpeak = !!(sv && sup.speak);
      this.vlang = this.o.voiceLang || 'en-IN';
      if (!sv || (!this.canListen && !this.canSpeak)) return;
      const vc = this.$('.wd-vc'); vc.hidden = false;
      const sel = this.$('.vlang');
      for (const l of sv.LANGS || []) { const o = document.createElement('option'); o.value = l.code; o.textContent = l.label; sel.append(o); }
      sel.value = this.vlang; sel.onchange = () => { this.vlang = sel.value; };
      const off = this.$('.voff');
      off.hidden = !this.canSpeak;
      off.onclick = () => { this.voiceOff = !this.voiceOff; off.setAttribute('aria-pressed', String(this.voiceOff)); off.textContent = this.voiceOff ? 'voice off' : '🔊 on'; if (this.voiceOff && sv.stopSpeaking) sv.stopSpeaking(); };
      if (!this.canListen) return;
      // Tap or hold (D18 amendment, 2026-11-29). Hold-only stopped recognition on the release of an
      // ordinary click, before Chrome had captured any audio, and stop() raises no error, so the mic
      // looked dead; the first press also ended when the driver let go to answer Chrome's mic prompt.
      // Now a tap starts listening and Chrome ends it at the pause (or a second tap stops it); a press
      // held HOLD_MS or longer still stops on release. The transcript still only fills the composer.
      const HOLD_MS = 450;
      const mic = this.$('.mic'); mic.hidden = false; mic.setAttribute('aria-pressed', 'false');
      let downAt = 0, pressed = false;
      const setOn = (on) => {
        mic.classList.toggle('on', on); mic.setAttribute('aria-pressed', String(on));
        mic.title = on ? 'Listening… tap to stop' : 'Tap or hold to talk';
        this.input.placeholder = on ? 'Listening… speak now' : this.ui.ph;
      };
      const stopRec = () => { if (this.rec) { try { this.rec.stop(); } catch (e) { /* already stopped */ } } };
      mic.addEventListener('pointerdown', (e) => {
        e.preventDefault(); if (!this.driver || this.locked) return;
        if (this.rec) { pressed = false; stopRec(); return; } // second tap while listening: stop
        this.verr(null); setOn(true); downAt = performance.now(); pressed = true;
        const base = this.input.value ? this.input.value.replace(/\s*$/, ' ') : '';
        let rec = null, ended = false;
        try {
          rec = window.SHVoice && window.SHVoice.startListening(this.vlang, (final) => {
            this.input.value = (base + (final || '')).trim(); this.dictated = true; this.input.focus(); // editable, never auto-sent
          }, {
            onInterim: (t) => { this.input.value = base + t; },
            onError: (code) => { this.verr(window.SHVoice ? window.SHVoice.errorText(code) : String(code)); },
            onEnd: () => { ended = true; pressed = false; setOn(false); if (!rec || this.rec === rec) this.rec = null; },
          });
          if (!ended) this.rec = rec || null; // startListening may end synchronously (unsupported)
        } catch (err) { this.verr(window.SHVoice ? window.SHVoice.errorText('unknown') : 'Voice input failed.'); setOn(false); this.rec = null; pressed = false; }
      });
      const release = () => { if (!pressed) return; pressed = false; if (performance.now() - downAt >= HOLD_MS) stopRec(); };
      for (const ev of ['pointerup', 'pointerleave', 'pointercancel']) mic.addEventListener(ev, release);
    }
    verr(text) {
      const el = this.$('.wd-verr');
      if (!text) { el.hidden = true; el.innerHTML = ''; return; }
      el.hidden = false; el.innerHTML = `<span></span> <button type="button">Type instead</button>`;
      el.firstChild.textContent = text;
      el.querySelector('button').onclick = () => { this.verr(null); this.input.focus(); };
    }
    async voiceOut(bubble, text, tr, th) {
      const sv = window.SHVoice;
      if (!(sv && this.canSpeak && sv.speakable && sv.speakable(tr))) return;
      // trace.facts omits defaults: no language means English (replyLang(undefined) → en-IN by design).
      const lang = sv.replyLang(tr && tr.facts ? tr.facts.language : undefined);
      let ok = false;
      try { ok = await sv.hasVoice(lang); } catch (e) { ok = false; }
      if (!ok) return; // never speak in the wrong language: no button at all
      const b = document.createElement('button'); b.type = 'button'; b.className = 'say-again'; b.textContent = '🔊'; b.setAttribute('aria-label', 'Read this reply aloud');
      b.onclick = () => { if (window.SHVoice) window.SHVoice.speak(text, lang); };
      bubble.append(b);
      if (!this.voiceOff) { try { await sv.speak(text, lang); } catch (e) { /* speech is optional */ } }
    }
    /* ---------- driver and log ---------- */
    // D26: messages a coordinator wrote from /cases (GET /api/driver/messages), each shown once,
    // exactly as stored. Returns how many are new.
    coordinator(msgs) {
      let added = 0;
      for (const m of msgs || []) {
        if (this.seenCo.has(m.id)) continue;
        this.seenCo.add(m.id);
        for (const h of this.log.querySelectorAll('.aw-hello')) h.remove();
        const d = this.bubble('bot co', m.text, T.hhmm(m.ts));
        d.dataset.who = m.label;
        added++;
      }
      return added;
    }
    setDriver(d) {
      this.seenCo = new Set();
      this.driver = d; this.thread = null; this.state = null; this.lang = 'en'; this.dictated = false;
      this.log.innerHTML = ''; this.quick.innerHTML = ''; this.verr(null);
      this.chrome();
      if (!d) this.sys('Pick a driver to start.');
    }
    // Quick-reply chips: [{label, text}]. Hidden while option or YES/No buttons are showing.
    setChips(list) {
      this.chips = list;
      this.chipsEl.innerHTML = list.length ? '<span class="q">QUICK</span>' : '';
      for (const c of list) { const b = document.createElement('button'); b.type = 'button'; b.dataset.t = c.text; b.textContent = c.label; this.chipsEl.append(b); }
      this.chipsVis();
    }
    chipsVis() { this.chipsEl.hidden = !this.chips || !this.chips.length || !!this.quick.children.length || this.locked || !this.driver; }
    chrome() {
      this.input.placeholder = this.ui.ph; this.$('.snd').textContent = this.ui.send;
      this.input.disabled = this.$('.snd').disabled = this.$('.mic').disabled = !this.driver || this.locked;
      if (this.chipsEl) this.chipsVis();
    }
    sys(text, err) { const d = document.createElement('div'); d.className = 'sys' + (err ? ' err' : ''); d.textContent = text; this.log.append(d); this.scroll(); return d; }
    scroll() { this.log.scrollTop = this.log.scrollHeight; }
    bubble(cls, text, tm) {
      const d = document.createElement('div'); d.className = 'msg ' + cls;
      d.lang = /[ऀ-ॿ]/.test(text) ? 'hi' : 'en';
      d.textContent = text;
      if (tm) { const s = document.createElement('span'); s.className = 'tm'; s.textContent = tm; d.append(s); }
      this.log.append(d); this.scroll(); return d;
    }
    async send(text, retry, mode) {
      if (!this.driver || this.busy || this.locked) return;
      const inputMode = retry ? retry.mode : (mode || 'text');
      const id = retry ? retry.id : (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + String(performance.now()).replace('.', ''));
      const n = SH.clock.now();
      for (const h of this.log.querySelectorAll('.aw-hello')) h.remove(); // the widget's empty-state card
      const me = retry ? retry.el : this.bubble('me', text, n ? T.hhmm(T.iso(n)) : '');
      if (retry) { me.classList.remove('failed'); const rb = me.querySelector('.retry'); if (rb) rb.remove(); }
      this.busy = true; this.quick.innerHTML = ''; this.chipsVis();
      const ty = document.createElement('div'); ty.className = 'typing'; ty.innerHTML = `<span class="dots"><i></i><i></i><i></i></span><span class="l">${SH.esc(this.ui.read)}</span>`;
      this.log.append(ty); this.scroll();
      const phase = setTimeout(() => { ty.querySelector('.l').textContent = this.ui.check; }, 900); // client timing only, claims nothing
      const sent = performance.now();
      if (this.o.onsend) this.o.onsend({ text, sent, phone: this });
      let res, body;
      try {
        const msg = { driver_id: this.driver.driver_id, text, client_msg_id: id, input_mode: inputMode };
        const sel = retry ? retry.shipment : (this.o.shipment ? this.o.shipment() : null);
        if (sel) msg.shipment_id = sel;
        res = await SH.api('/api/chat', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(msg) });
        body = await res.json();
      } catch (e) {
        clearTimeout(phase); ty.remove(); this.busy = false;
        me.classList.add('failed');
        const b = document.createElement('button'); b.className = 'retry'; b.textContent = this.ui.retry;
        const shipment = this.o.shipment ? this.o.shipment() : null;
        b.onclick = () => this.send(text, { id, el: me, mode: inputMode, shipment }); // same client_msg_id: the server dedupes
        me.append(b); this.scroll();
        if (this.o.onerror) this.o.onerror('down');
        return;
      }
      clearTimeout(phase); ty.remove(); this.busy = false;
      if (res.status === 401) { if (this.o.onerror) this.o.onerror('auth'); me.classList.add('failed'); return; }
      if (res.status === 429) { this.lock(this.ui.cap); return; }
      if (!res.ok) { this.sys((body && (body.detail || body.error)) || 'Something went wrong. Nothing was booked.', true); return; }
      const recv = performance.now();
      const tr = body.trace || null;
      if (tr && tr.facts && tr.facts.language) this.lang = tr.facts.language;
      if (tr && tr.at) SH.clock.sync(tr.at);
      this.state = body.state;
      const prev = this.thread;
      let thread = null;
      try { const r = await SH.api('/api/thread/' + encodeURIComponent(body.thread_id)); if (r.ok) thread = await r.json(); } catch (e) { thread = null; }
      if (thread && thread.language) this.lang = thread.language;
      this.thread = thread;
      this.chrome();
      const bubble = this.renderReply(body, tr, thread);
      this.renderQuick(body, tr, thread);
      this.scroll();
      if (this.o.onturn) this.o.onturn({ text, sent, recv, res: body, thread, prevThread: prev, driver: this.driver, inputMode });
      this.voiceOut(bubble, body.reply, tr, thread);
    }
    clearance(out, th, tm) {
      // DOCK from trace.outcome; GATE BY and UNLOAD from the held option in /api/thread (code's
      // report_by and unload_start). Without the thread view: "—" and the slot start.
      const u = this.ui;
      const held = th && th.facts_json && th.facts_json.held;
      const gate = held && held.report_by ? T.hhmm(held.report_by) : '—';
      const unload = held && held.unload_start ? T.hhmm(held.unload_start) : (out.start || '—');
      const c = document.createElement('div');
      c.className = 'clear ' + out.result; c.lang = 'en';
      if (out.result === 'HELD' && out.expires_at) c.dataset.exp = out.expires_at;
      c.innerHTML = `<div class="ch"><span>${out.result === 'HELD' ? SH.esc(u.held) : '✓ ' + SH.esc(u.booked)}</span><span>${SH.esc(tm)}</span></div>
        <div class="cr"><div><small>Dock</small><b>${SH.esc(out.dock || '—')}</b></div><div><small>Gate by</small><b>${SH.esc(gate)}</b></div><div><small>Unload</small><b>${SH.esc(unload)}</b></div></div>
        ${out.result === 'HELD'
          ? `<div class="cf"><span class="ring" aria-hidden="true"></span><span class="ttl">${out.expires_at ? '' : '—'}</span><span class="ask">${SH.esc(u.confirm)}</span></div>`
          : `<div class="cf"><span class="stamp">${SH.esc(u.booked)}</span><span class="ask">${SH.esc(th && th.appointment_id ? th.appointment_id : '')}</span></div>`}`;
      this.log.append(c);
      return c;
    }
    renderReply(body, tr, th) {
      const tm = tr && tr.at ? T.hhmm(tr.at) : '';
      const out = tr && tr.outcome;
      // an earlier card is history now: stop its countdown (this turn's state supersedes it)
      for (const c of this.log.querySelectorAll('.clear:not(.old)')) { c.classList.add('old'); delete c.dataset.exp; }
      if (out && (out.result === 'HELD' || out.result === 'CONFIRMED') && body.state === out.result) {
        this.clearance(out, th, tm);
        const b = this.bubble('bot under', body.reply, tm); // the reply text stays, unchanged
        this.tick();
        return b;
      }
      if (body.state === 'ESCALATED') {
        const d = this.bubble('bot esc', '', tm);
        d.insertAdjacentHTML('afterbegin', `<div class="eh">${PERSON}<span>${SH.esc(this.ui.handed)}</span></div>`);
        d.insertBefore(document.createTextNode(body.reply), d.querySelector('.tm'));
        return d;
      }
      return this.bubble(body.state === 'HELD' ? 'bot held' : 'bot', body.reply, tm);
    }
    renderQuick(body, tr, th) {
      const q = this.quick; q.innerHTML = '';
      const add = (t, html) => { const b = document.createElement('button'); b.type = 'button'; b.dataset.t = t; b.innerHTML = html; q.append(b); };
      if (body.state === 'OPTIONS_SHOWN') {
        const opts = th && th.options_json ? th.options_json : null;
        const n = opts ? opts.length : (tr && tr.outcome && tr.outcome.options) || 3;
        for (let i = 0; i < Math.min(3, n); i++) {
          const o = opts && opts[i];
          add(String(i + 1), `<span class="n">${i + 1}</span>${o ? `<small>${SH.esc(o.dock_code)} ${SH.esc(T.hhmm(o.slot_start))}</small>` : ''}`);
        }
      } else if (body.state === 'HELD') {
        add('YES', SH.esc(this.ui.yes)); add('No', SH.esc(this.ui.no)); // YES/No stay tap buttons
      }
      this.chipsVis();
    }
    lock(text) { this.locked = true; const l = this.$('.wd-locked'); l.hidden = false; l.textContent = text; this.quick.innerHTML = ''; this.chrome(); }
    unlock() { this.locked = false; this.$('.wd-locked').hidden = true; this.chrome(); }
  };
})();
