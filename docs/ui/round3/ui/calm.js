/* Calm timeline: shared helpers for the round-3 mockups. Vanilla JS, no build, opens from file://.
   SHC.timeline() takes the /api/board JSON exactly as the server returns it (see seed-board.js),
   so the port to src/setuhaul/web/static/js/board.js is a renderer swap, not a data change. */
(function () {
  'use strict';
  const SHC = (window.SHC = {});
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  SHC.esc = esc;
  SHC.hhmm = (iso) => iso.slice(11, 16);
  SHC.mins = (isoOrHHMM) => { const t = isoOrHHMM.length > 5 ? isoOrHHMM.slice(11, 16) : isoOrHHMM; return +t.slice(0, 2) * 60 + +t.slice(3, 5); };

  /* Theme: system by default; the button cycles light/dark and remembers it per viewer. */
  SHC.theme = function (btn) {
    const root = document.documentElement;
    try { const t = localStorage.getItem('shc-theme'); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked: follow system */ }
    const q = /[?&]theme=(light|dark)/.exec(location.search); if (q) root.dataset.theme = q[1];
    if (!btn) return;
    const label = () => { const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; btn.setAttribute('aria-label', dark ? 'Switch to light theme' : 'Switch to dark theme'); btn.innerHTML = dark ? SHC.icon('sun') : SHC.icon('moon'); return dark; };
    label();
    btn.onclick = () => { const next = label() ? 'light' : 'dark'; root.dataset.theme = next; try { localStorage.setItem('shc-theme', next); } catch (e) { /* ignore */ } label(); };
  };

  /* A few line icons (1.5 px stroke), always shown next to a word. */
  const P = {
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    alert: '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17.5v.5"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    send: '<path d="M4 12l16-8-6 16-3-7z"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    dock: '<path d="M3 20V9l9-5 9 5v11"/><path d="M7 20v-7h10v7"/>',
    truck: '<path d="M3 6h11v10H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
    speaker: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    db: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"/>',
  };
  SHC.icon = (n, size) => `<svg viewBox="0 0 24 24" width="${size || 16}" height="${size || 16}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ''}</svg>`;

  const DOCK_TYPE = { STANDARD: 'Standard', REEFER: 'Reefer', HEAVY: 'Heavy' };
  const WORD = { FREE: 'Free', HELD: 'Held', BOOKED: 'Booked', BLOCKED: 'Blocked', OUTAGE: 'Dock down', PAST: '' };

  /* driverOf: shipment_id -> {driver_id, name} from /api/drivers (already served by the app). */
  SHC.driverIndex = function (drivers) {
    const m = new Map();
    for (const d of drivers || []) for (const s of d.shipments) m.set(s.shipment_id, { driver_id: d.driver_id, name: d.name, dock_type: s.dock_type });
    return m;
  };

  /* Render the dock timeline. opts: from, to ('HH:MM'), dockCodes (filter), select (slot_id), onSelect(slot) */
  SHC.timeline = function (root, board, drivers, opts) {
    const o = Object.assign({ from: '09:00', to: '18:00' }, opts || {});
    const m0 = SHC.mins(o.from), m1 = SHC.mins(o.to), span = m1 - m0;
    const nowM = SHC.mins(board.now);
    const pct = (m) => ((Math.min(Math.max(m, m0), m1) - m0) / span * 100);
    const who = SHC.driverIndex(drivers);
    const docks = board.docks.filter((d) => !o.dockCodes || o.dockCodes.includes(d.dock_code));
    root.classList.add('tl');
    root.style.setProperty('--hour', (60 / span * 100) + '%');
    let h = `<div class="tl-hours" aria-hidden="true"><div></div><div class="ticks">`;
    for (let m = Math.ceil(m0 / 60) * 60; m <= m1; m += 60) {
      if (m === m0 || m === m1 || Math.abs(m - nowM) < 25) continue;
      h += `<span style="left:${pct(m)}%">${String(m / 60).padStart(2, '0')}:00</span>`;
    }
    if (nowM > m0 && nowM < m1) h = h.replace('<div class="ticks">', `<div class="ticks"><span class="now-tag" style="left:${pct(nowM)}%;transform:translateX(-50%)">${SHC.hhmm(board.now)}</span>`);
    h += `</div></div>`;
    for (const d of docks) {
      const t = `${DOCK_TYPE[d.dock_type] || d.dock_type} · ${Math.round(d.max_vehicle_weight_kg / 1000)} t`;
      h += `<div class="tl-row" role="row"><div class="tl-dock" role="rowheader"><b>${esc(d.dock_code)}</b><span>${esc(t)}</span></div><div class="tl-track" data-dock="${esc(d.dock_id)}">`;
      if (nowM > m0) h += `<div class="tl-past" style="width:${pct(nowM)}%"></div>`;
      if (nowM > m0 && nowM < m1) h += `<div class="tl-now" style="left:${pct(nowM)}%"${d === docks[0] ? ` data-t="${SHC.hhmm(board.now)}"` : ''}></div>`;
      for (const s of board.slots.filter((x) => x.dock_id === d.dock_id)) {
        const a = SHC.mins(s.start), b = SHC.mins(s.end);
        if (b <= m0 || a >= m1) continue;
        const left = pct(a), width = pct(b) - left;
        const drv = s.shipment_id ? who.get(s.shipment_id) : null;
        let l1 = WORD[s.state], l2 = '';
        if (s.state === 'BOOKED') { l1 = s.shipment_id; l2 = drv ? drv.name : ''; }
        if (s.state === 'HELD') { l1 = s.shipment_id; l2 = `until ${SHC.hhmm(s.hold_expires_at)}`; }
        if (s.state === 'BLOCKED' || s.state === 'OUTAGE') { l2 = s.note || ''; }
        if (s.state === 'FREE') { l2 = ''; }
        const flag = (s.state === 'BOOKED' && s.note ? ' flag' : '') + (b <= nowM && s.state !== 'FREE' ? ' done' : '');
        const sel = o.select === s.slot_id ? ' sel' : '';
        const aria = `${d.dock_code} ${SHC.hhmm(s.start)} to ${SHC.hhmm(s.end)}: ${WORD[s.state] || 'past'}${s.shipment_id ? ' ' + s.shipment_id : ''}${s.note ? ', ' + s.note : ''}`;
        h += `<div class="slot ${s.state}${flag}${sel}" style="left:calc(${left}% + 2px);width:calc(${width}% - 4px)" data-slot="${esc(s.slot_id)}" tabindex="0" role="button" aria-label="${esc(aria)}" title="${esc(s.slot_id + ' · ' + aria)}"><span class="l1">${esc(l1)}</span>${l2 ? `<span class="l2">${esc(l2)}</span>` : ''}</div>`;
      }
      h += `</div></div>`;
    }
    root.innerHTML = h;
    if (o.onSelect) {
      root.addEventListener('click', (e) => { const c = e.target.closest('.slot'); if (c) o.onSelect(board.slots.find((s) => s.slot_id === c.dataset.slot), c); });
      root.addEventListener('keydown', (e) => { if (e.key !== 'Enter' && e.key !== ' ') return; const c = e.target.closest('.slot'); if (c) { e.preventDefault(); o.onSelect(board.slots.find((s) => s.slot_id === c.dataset.slot), c); } });
    }
  };

  /* KPI numbers, all computed from the /api/board payload (sources named in design-system.md §6). */
  SHC.kpis = function (board) {
    const now = SHC.mins(board.now), soon = now + 120;
    const live = board.slots.filter((s) => (s.state === 'BOOKED' || s.state === 'HELD') && SHC.mins(s.start) > now && SHC.mins(s.start) <= soon);
    return {
      arriving: new Set(live.map((s) => s.shipment_id)).size,
      held: board.slots.filter((s) => s.state === 'HELD').length,
      free: board.slots.filter((s) => s.state === 'FREE' && SHC.mins(s.start) > now).length,
      docksDown: new Set(board.slots.filter((s) => (s.state === 'BLOCKED' || s.state === 'OUTAGE') && SHC.mins(s.start) <= now && SHC.mins(s.end) > now).map((s) => s.dock_id)).size,
      handoffs: board.handoffs.length,
    };
  };
})();
