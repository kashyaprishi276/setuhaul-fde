/* SetuHaul UI core: client helpers (SH.esc, SH.time, SH.clock, SH.api, SH.Poller, SH.diffSlots,
   SH.LANG). Section 1 of docs/ui/src/core.js; the mock server there is docs-only and not shipped.
   The only clock is the server's `now`, interpolated with performance.now(). */
(function () {
  'use strict';
  const SH = (window.SH = window.SH || {});
  const OFF = 5.5 * 3600e3;

  SH.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  SH.time = {
    ms: (iso) => Date.parse(iso),
    hhmm: (iso) => (iso ? iso.slice(11, 16) : '--:--'),
    hms: (iso) => (iso ? iso.slice(11, 19) : '--:--:--'),
    iso: (ms) => new Date(Math.floor(ms / 1000) * 1000 + OFF).toISOString().slice(0, 19) + '+05:30',
    mins: (iso) => +iso.slice(11, 13) * 60 + +iso.slice(14, 16),
    mmss: (ms) => { const s = Math.max(0, Math.ceil(ms / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); },
  };
  // Server clock: every API response carries `now`. We interpolate between responses with
  // performance.now() so a TTL ring moves smoothly, and re-anchor on every response. The browser's
  // wall clock is never read.
  SH.clock = {
    anchor: null, at: 0,
    sync(iso) { this.anchor = SH.time.ms(iso); this.at = performance.now(); },
    now() { return this.anchor == null ? null : this.anchor + (performance.now() - this.at); },
  };
  SH.api = function (url, opts) { return window.fetch(url, Object.assign({ credentials: 'same-origin' }, opts || {})); };
  // Poller with freshness tracking for the stale banner (brief §7.5).
  SH.Poller = class {
    constructor(fn, every = 2000) { this.fn = fn; this.every = every; this.lastOk = null; this.fails = 0; this.t = null; this.err = null; }
    async tick() {
      try { await this.fn(); this.lastOk = performance.now(); this.fails = 0; this.err = null; }
      catch (e) { this.fails++; this.err = e; }
      if (this.onstatus) this.onstatus(this);
    }
    start() { const loop = async () => { await this.tick(); this.t = setTimeout(loop, this.every); }; loop(); }
    ageMs() { return this.lastOk == null ? Infinity : performance.now() - this.lastOk; }
  };
  // Keyed diff of /api/board slots: only changed slots are touched (research B2).
  SH.diffSlots = function (prev, slots) {
    const changes = [];
    for (const s of slots) {
      const p = prev.get(s.slot_id);
      if (!p) changes.push({ s, from: null });
      else if (p.state !== s.state || p.shipment_id !== s.shipment_id || p.hold_expires_at !== s.hold_expires_at) changes.push({ s, from: p });
    }
    return changes;
  };
  // trace.facts.language values (DriverFacts.language) → short labels.
  SH.LANG = { en: 'EN', hi: 'हिं', hinglish: 'Hinglish', 'hi-Latn': 'Hinglish' };
  // Theme toggle shared by every page (prefers-color-scheme otherwise).
  SH.theme = function (btn) {
    const root = document.documentElement;
    try { const t = localStorage.getItem('sh-theme'); if (t) root.dataset.theme = t; } catch (e) { /* private mode */ }
    if (!btn) return;
    btn.onclick = () => {
      const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
      root.dataset.theme = dark ? 'light' : 'dark';
      try { localStorage.setItem('sh-theme', root.dataset.theme); } catch (e) { /* private mode */ }
    };
  };
})();
