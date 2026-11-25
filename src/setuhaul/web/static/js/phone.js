/* SH.Phone: the driver's chat, as a driver sees it. No trace, no IDs, no AI badge on this surface.
   Reads: POST /api/chat → {thread_id, reply, state, turns_left, trace}; GET /api/thread/{id}
   → {options_json, facts_json.held, appointment_id} for numbered buttons and the clearance card.
   Every fallback is plain text: the reply string is always shown exactly as the server sent it.
   D17: HELD and CONFIRMED turns get the clearance card (Dock · Gate by · Unload) above the reply;
   D19 restyles it as the calm confirmation card (xray.css), same data.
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
      root.innerHTML = `<div class="wd-status"><span class="clock num">--:--</span><span class="who">${opts.badge ? `<span class="badge">${SH.esc(opts.badge)}</span>` : ''}<span class="nm"></span></span></div>
        <div class="wd-head"><div class="wd-av" aria-hidden="true">SH</div><div class="ti"><b>SetuHaul Dock Desk</b><small class="sub"></small></div>
          </div>
        <div class="wd-vc" hidden><span class="vl">Voice</span><select class="vlang" aria-label="Voice language"></select><button type="button" class="voff" aria-pressed="false" title="Stop reading replies aloud">🔊 on</button></div>
        <div class="wd-log" role="log" aria-live="polite"></div>
        <div class="wd-quick"></div>
        <div class="wd-locked" hidden></div>
        <form class="wd-compose"><input aria-label="Message" autocomplete="off"><button type="button" class="mic" hidden aria-label="Hold to talk" title="Hold to talk">🎤</button><button type="submit" class="snd">Send</button></form>
        <div class="wd-verr" hidden role="alert"></div>`;
      this.$ = (s) => root.querySelector(s);
      this.log = this.$('.wd-log'); this.quick = this.$('.wd-quick'); this.input = this.$('input');
      this.$('form').addEventListener('submit', (e) => {
        e.preventDefault();
        const t = this.input.value;
        if (t.trim()) { const mode = this.dictated ? 'voice' : 'text'; this.input.value = ''; this.dictated = false; this.send(t, null, mode); }
      });
      this.quick.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) this.send(b.dataset.t, null, 'text'); });
      this.tick = this.tick.bind(this); setInterval(this.tick, 250);
      this.initVoice();
      this.setDriver(opts.driver);
    }
    get ui() { return UI[this.lang] || UI.en; }
    tick() {
      const n = SH.clock.now(); if (n == null) return;
      this.$('.clock').textContent = T.hhmm(T.iso(n));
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
      const mic = this.$('.mic'); mic.hidden = false;
      const stop = () => { if (this.rec) { try { this.rec.stop(); } catch (e) { /* already stopped */ } } mic.classList.remove('on'); };
      mic.addEventListener('pointerdown', (e) => {
        e.preventDefault(); if (!this.driver || this.locked) return;
        this.verr(null); mic.classList.add('on');
        const base = this.input.value ? this.input.value.replace(/\s*$/, ' ') : '';
        try {
          this.rec = window.SHVoice && window.SHVoice.startListening(this.vlang, (final) => {
            this.input.value = (base + (final || '')).trim(); this.dictated = true; this.input.focus(); // editable, never auto-sent
          }, {
            onInterim: (t) => { this.input.value = base + t; },
            onError: (code) => { this.verr(window.SHVoice ? window.SHVoice.errorText(code) : String(code)); },
            onEnd: () => { mic.classList.remove('on'); this.rec = null; },
          });
        } catch (err) { this.verr(window.SHVoice ? window.SHVoice.errorText('unknown') : 'Voice input failed.'); mic.classList.remove('on'); }
      });
      for (const ev of ['pointerup', 'pointerleave', 'pointercancel']) mic.addEventListener(ev, stop);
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
    setDriver(d) {
      this.driver = d; this.thread = null; this.state = null; this.lang = 'en'; this.dictated = false;
      this.log.innerHTML = ''; this.quick.innerHTML = ''; this.verr(null);
      this.$('.nm').textContent = d ? d.driver_id : '';
      this.chrome();
      if (!d) this.sys('Pick a driver in the demo panel.');
    }
    chrome() {
      this.$('.sub').textContent = this.ui.sub; this.input.placeholder = this.ui.ph; this.$('.snd').textContent = this.ui.send;
      this.input.disabled = this.$('.snd').disabled = this.$('.mic').disabled = !this.driver || this.locked;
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
    // Recorded turns for the stage's attract loop (no request is made; the page badges it REPLAY).
    replayTurn(t) {
      this.bubble('me replay', t.text, '');
      this.bubble('bot replay' + (t.state === 'HELD' ? ' held' : ''), t.reply, t.state || '');
    }
    async send(text, retry, mode) {
      if (!this.driver || this.busy || this.locked) return;
      const inputMode = retry ? retry.mode : (mode || 'text');
      const id = retry ? retry.id : (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + String(performance.now()).replace('.', ''));
      const n = SH.clock.now();
      const me = retry ? retry.el : this.bubble('me', text, n ? T.hhmm(T.iso(n)) : '');
      if (retry) { me.classList.remove('failed'); const rb = me.querySelector('.retry'); if (rb) rb.remove(); }
      this.busy = true; this.quick.innerHTML = '';
      const ty = document.createElement('div'); ty.className = 'typing'; ty.innerHTML = `<span class="dots"><i></i><i></i><i></i></span><span class="l">${SH.esc(this.ui.read)}</span>`;
      this.log.append(ty); this.scroll();
      const phase = setTimeout(() => { ty.querySelector('.l').textContent = this.ui.check; }, 900); // client timing only, claims nothing
      const sent = performance.now();
      if (this.o.onsend) this.o.onsend({ text, sent, phone: this });
      let res, body;
      try {
        res = await SH.api('/api/chat', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ driver_id: this.driver.driver_id, text, client_msg_id: id, input_mode: inputMode }) });
        body = await res.json();
      } catch (e) {
        clearTimeout(phase); ty.remove(); this.busy = false;
        me.classList.add('failed');
        const b = document.createElement('button'); b.className = 'retry'; b.textContent = this.ui.retry;
        b.onclick = () => this.send(text, { id, el: me, mode: inputMode }); // same client_msg_id: the server dedupes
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
    }
    lock(text) { this.locked = true; const l = this.$('.wd-locked'); l.hidden = false; l.textContent = text; this.quick.innerHTML = ''; this.chrome(); }
    unlock() { this.locked = false; this.$('.wd-locked').hidden = true; this.chrome(); }
  };
})();
