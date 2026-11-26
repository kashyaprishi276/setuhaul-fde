/* SetuHaul Operations Portal shell (round 4, D24). Renders the parts every page shares: the top bar
   (brand, one tab per app, live dot, user chip with theme + system status), the left sidebar
   (Services with a coloured tile, a one-line subtitle and a status badge; Resources) and the
   welcome banner text. Load it at the end of <body>, before the page's own scripts:
     <body data-app="driver"> … <main class="pt-main" id="main"> … </main>
     <script src="/static/js/shell.js"></script>
   The banner is page markup: <section class="pt-banner" id="banner" data-eyebrow data-title data-sub>
   with its own action buttons inside; "{greet}" in data-title becomes Good morning/afternoon/evening.
   Every date and time shown here comes from the server (GET /healthz `now`), never the browser. */
(function () {
  'use strict';
  const SH = (window.SH = window.SH || {});
  const E = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

  const P = {
    logo: '<path d="M2 7h11v9H2z"/><path d="M13 10h4.5L21 13.5V16h-8"/><circle cx="6" cy="17.5" r="2"/><circle cx="17" cy="17.5" r="2"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>',
    docks: '<path d="M3 21V9l9-5 9 5v12"/><path d="M7 21v-8h10v8"/><path d="M7 17h10"/>',
    truck: '<path d="M2 6h12v10H2z"/><path d="M14 9h4l3 3.5V16h-7"/><circle cx="6.5" cy="17.5" r="2"/><circle cx="17.5" cy="17.5" r="2"/>',
    chart: '<path d="M4 20V11"/><path d="M10 20V5"/><path d="M16 20v-6"/><path d="M21 20H3"/>',
    history: '<path d="M3 12a9 9 0 1 0 2.6-6.4"/><path d="M3 4v5h5"/><path d="M12 7.5V12l3 2"/>',
    sliders: '<path d="M4 7h9"/><path d="M17 7h3"/><circle cx="15" cy="7" r="2"/><path d="M4 17h3"/><path d="M11 17h9"/><circle cx="9" cy="17" r="2"/>',
    flask: '<path d="M9 3h6"/><path d="M10 3v6.5L4.6 18.4A1.8 1.8 0 0 0 6.2 21h11.6a1.8 1.8 0 0 0 1.6-2.6L14 9.5V3"/><path d="M7.5 15h9"/>',
    book: '<path d="M4 4.5A1.5 1.5 0 0 1 5.5 3H20v15H5.5A1.5 1.5 0 0 0 4 19.5z"/><path d="M4 19.5A1.5 1.5 0 0 0 5.5 21H20"/>',
    activity: '<path d="M3 12h4l3 7 4-14 3 7h4"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    chev: '<path d="m9 6 6 6-6 6"/>',
    check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.6L4 8"/><path d="M4 3v5h5"/><path d="M4 13a8 8 0 0 0 14.5 4.6L20 16"/><path d="M20 21v-5h-5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    pin: '<path d="M12 21s7-6.2 7-12a7 7 0 0 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="9" r="2.5"/>',
    nav: '<path d="m3 11 18-8-8 18-2-8z"/>',
    file: '<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4"/><path d="m9 14 2 2 4-4"/>',
    yard: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10"/>',
    headset: '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/><path d="M19 20a4 4 0 0 1-4 2h-2"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 10h8M8 13h5"/>',
    bot: '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 4v4"/><circle cx="9" cy="13.5" r="1.2"/><circle cx="15" cy="13.5" r="1.2"/>',
    cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17v.5"/>',
    db: '<ellipse cx="12" cy="5.5" rx="8" ry="2.5"/><path d="M4 5.5v13c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5v-13"/><path d="M4 12c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5"/>',
  };
  SH.icon = (name, cls) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"${cls ? ` class="${cls}"` : ''}>${P[name] || ''}</svg>`;

  // Only apps that exist (no locked or fake apps). badge: LIVE reads the demo database as it changes,
  // READ-ONLY reads it without changing anything, SANDBOX works on a throwaway copy. Cases (D26)
  // shows the number of open hand-offs instead (GET /api/cases/count, refreshed with the clock).
  const APPS = [
    { id: 'driver', href: '/driver', name: 'Driver', sub: 'Your trip, dock and assistant', icon: 'user', color: 'var(--c-driver)', badge: ['LIVE', 'live'] },
    { id: 'docks', href: '/docks', name: 'Docks', sub: 'Every dock, every hour', icon: 'docks', color: 'var(--c-docks)', badge: ['LIVE', 'live'] },
    { id: 'shipments', href: '/shipments', name: 'Shipments', sub: "Today's loads at a glance", icon: 'truck', color: 'var(--c-shipments)', badge: ['LIVE', 'live'] },
    { id: 'cases', href: '/cases', name: 'Cases', sub: 'Hand-offs a person resolves', icon: 'headset', color: 'var(--c-cases)', badge: ['LIVE', 'live'], count: true },
    { id: 'analytics', href: '/analytics', name: 'Analytics', sub: 'What the service delivers', icon: 'chart', color: 'var(--c-analytics)', badge: ['LIVE', 'live'] },
    { id: 'timeline', href: '/timeline', name: 'Timeline', sub: 'How each booking happened', icon: 'history', color: 'var(--c-timeline)', badge: ['READ-ONLY', 'readonly'] },
    { id: 'whatif', href: '/whatif', name: 'What-if', sub: 'Try another gate time', icon: 'sliders', color: 'var(--c-whatif)', badge: ['READ-ONLY', 'readonly'] },
    { id: 'lab', href: '/lab', name: 'Lab', sub: 'Race drivers, prove no double-booking', icon: 'flask', color: 'var(--c-lab)', badge: ['SANDBOX', 'sandbox'] },
  ];
  SH.APPS = APPS;

  /* ---------- server time (GET /healthz) ---------- */
  const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  // an ISO time with offset → "Thursday, 26 Nov 2026" (the server's local date, read from the string)
  SH.longDate = (iso) => {
    if (!iso) return '';
    const y = +iso.slice(0, 4), m = +iso.slice(5, 7), d = +iso.slice(8, 10);
    return `${DAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]}, ${d} ${MON[m - 1]} ${y}`;
  };
  SH.shortDate = (iso) => (iso ? `${+iso.slice(8, 10)} ${MON[+iso.slice(5, 7) - 1]}` : '');
  SH.greet = (iso) => { const h = iso ? +iso.slice(11, 13) : 12; return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };

  const shell = (SH.Shell = { now: null, health: null, listeners: [] });
  shell.onNow = (fn) => { shell.listeners.push(fn); if (shell.now) fn(shell.now); };

  function mount() {
    const body = document.body;
    const app = body.dataset.app || '';
    const main = document.getElementById('main');
    try { const t = localStorage.getItem('sh-theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) { /* private mode */ }

    const tabs = APPS.map((a) => `<a class="pt-tab" href="${a.href}"${a.id === app ? ' aria-current="page"' : ''}>${SH.icon(a.icon)}${E(a.name)}${a.id === app ? SH.icon('check', 'ok') : ''}</a>`).join('');
    const svcs = APPS.map((a) => `<a class="pt-svc" href="${a.href}"${a.id === app ? ' aria-current="page"' : ''}><span class="pt-ic" style="--ic:${a.color}">${SH.icon(a.icon)}</span><span><span class="t">${E(a.name)}${SH.icon('chev', 'chev')}<span class="pill sm ${a.badge[1]}"${a.count ? ` id="pt-badge-${a.id}"` : ''}>${a.badge[0]}</span></span><span class="d">${E(a.sub)}</span></span></a>`).join('');

    const wrap = document.createElement('div');
    wrap.className = 'pt-app';
    wrap.innerHTML = `
      <header class="pt-top">
        <button class="pt-menu" type="button" id="pt-menu" aria-label="Open menu" aria-expanded="false">${SH.icon('menu')}</button>
        <a class="pt-brand" href="/driver" aria-label="SetuHaul Operations Portal, home"><span class="pt-logo">${SH.icon('logo')}</span><span><b>SetuHaul</b><small>Operations Portal</small></span></a>
        <nav class="pt-tabs" aria-label="Apps">${tabs}</nav>
        <span class="pt-spacer"></span>
        <span class="pt-live" id="pt-live" title="Server clock">Connecting…</span>
        <div class="pt-user">
          <button class="pt-chip" type="button" id="pt-chip" aria-haspopup="true" aria-expanded="false"><span class="pt-av">SH</span><span class="nm">Demo desk</span></button>
          <div class="pt-pop" id="pt-pop" hidden>
            <div class="h">SIGNED IN</div>
            <div class="who"><b>Demo desk</b><small>Shared demo passcode · one session</small></div>
            <button type="button" id="theme">${SH.icon('moon')}Switch light / dark</button>
            <button type="button" data-status>${SH.icon('activity')}System status</button>
            <a href="/how-it-works">${SH.icon('book')}How it works</a>
          </div>
        </div>
      </header>
      <aside class="pt-side" id="pt-side" aria-label="Portal navigation">
        <div class="pt-sh">SERVICES</div>
        <nav aria-label="Services">${svcs}</nav>
        <div class="pt-sh">RESOURCES</div>
        <button class="pt-res" type="button" data-status>${SH.icon('activity')}System status</button>
        <a class="pt-res" href="/how-it-works"${app === 'docs' ? ' aria-current="page"' : ''}>${SH.icon('book')}How it works &amp; data</a>
        <div class="pt-promo">${SH.icon('spark')}<b>Code decides capacity</b><p>The assistant reads messages and words replies. Every hold and booking is checked by code against the database, again at the moment it is confirmed.</p></div>
      </aside>
      <div class="pt-scrim" id="pt-scrim"></div>
      <div class="pt-content" id="pt-content"></div>`;
    body.prepend(wrap);
    if (main) wrap.querySelector('#pt-content').append(main);

    const $ = (id) => document.getElementById(id);
    const setOpen = (on) => { body.classList.toggle('pt-open', on); $('pt-menu').setAttribute('aria-expanded', String(on)); };
    $('pt-menu').onclick = () => setOpen(!body.classList.contains('pt-open'));
    $('pt-scrim').onclick = () => setOpen(false);
    const pop = $('pt-pop'), chip = $('pt-chip');
    chip.onclick = (e) => { e.stopPropagation(); pop.hidden = !pop.hidden; chip.setAttribute('aria-expanded', String(!pop.hidden)); };
    document.addEventListener('click', (e) => { if (!pop.hidden && !pop.contains(e.target)) { pop.hidden = true; chip.setAttribute('aria-expanded', 'false'); } });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { setOpen(false); pop.hidden = true; const m = $('pt-status'); if (m) m.remove(); } });
    document.querySelectorAll('[data-status]').forEach((b) => { b.onclick = () => { pop.hidden = true; setOpen(false); status(); }; });
    $('theme').onclick = toggleTheme; // the shell owns the theme switch on every page

    banner();
    clock();
  }

  function toggleTheme() {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('sh-theme', root.dataset.theme); } catch (e) { /* private mode */ }
  }

  function banner() {
    const b = document.getElementById('banner');
    if (!b) return;
    const txt = document.createElement('div');
    txt.className = 'bt';
    txt.innerHTML = `<div class="eb">${E(b.dataset.eyebrow || '')}</div><h1 id="banner-title"></h1><div class="sub" id="banner-sub">${E(b.dataset.sub || '')}</div><div class="date" id="banner-date" hidden>${SH.icon('cal')}<span></span></div>`;
    b.prepend(txt);
    shell.setTitle(b.dataset.title || '');
  }
  shell.setTitle = (t) => {
    const h = document.getElementById('banner-title');
    if (!h) return;
    h.dataset.raw = t;
    h.textContent = t.replace('{greet}', SH.greet(shell.now));
  };
  shell.setSub = (t) => { const s = document.getElementById('banner-sub'); if (s) s.textContent = t; };
  // Pages that poll their own API pass its `now` here so the banner date and the live dot follow it.
  shell.live = (ok, iso) => {
    const el = document.getElementById('pt-live');
    if (iso) setNow(iso);
    if (!el) return;
    el.classList.toggle('stale', !ok);
    const n = shell.now;
    el.textContent = ok ? `Live · ${n ? n.slice(11, 16) : '--:--'} IST` : 'Reconnecting…';
  };
  function setNow(iso) {
    shell.now = iso;
    const d = document.getElementById('banner-date');
    if (d) { d.hidden = false; d.querySelector('span').textContent = `${SH.longDate(iso)} · ${iso.slice(11, 16)} IST`; }
    const h = document.getElementById('banner-title');
    if (h && h.dataset.raw) h.textContent = h.dataset.raw.replace('{greet}', SH.greet(iso));
    const el = document.getElementById('pt-live');
    if (el && !el.classList.contains('stale')) el.textContent = `Live · ${iso.slice(11, 16)} IST`;
    for (const fn of shell.listeners) { try { fn(iso); } catch (e) { /* a listener's own problem */ } }
  }
  async function health() {
    try {
      const r = await fetch('/healthz', { credentials: 'same-origin' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const j = await r.json();
      shell.health = j;
      setNow(j.now);
      return j;
    } catch (e) { shell.live(false); return null; }
  }
  // Cases badge (D26): open hand-offs, red while any is URGENT. /cases calls it on every poll.
  shell.setCaseCount = (c) => {
    const el = document.getElementById('pt-badge-cases');
    if (!el || !c) return;
    el.textContent = `${c.open} OPEN`;
    el.className = `pill sm ${c.urgent ? 'bad' : c.open ? 'warn' : 'live'}`;
    el.title = `${c.open} open hand-off${c.open === 1 ? '' : 's'}, ${c.urgent} urgent, ${c.unassigned} not taken yet`;
  };
  async function caseCount() {
    try {
      const r = await fetch('/api/cases/count', { credentials: 'same-origin' });
      if (r.ok) shell.setCaseCount(await r.json());
    } catch (e) { /* the badge keeps its last value */ }
  }
  function clock() { health(); caseCount(); setInterval(() => { health(); caseCount(); }, 30000); }

  async function status() {
    const old = document.getElementById('pt-status'); if (old) old.remove();
    const m = document.createElement('div');
    m.className = 'overlay'; m.id = 'pt-status'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'pt-st-h');
    m.innerHTML = `<div class="card modal"><h2 id="pt-st-h">System status</h2><p>Checking the service…</p></div>`;
    document.body.append(m);
    m.addEventListener('click', (e) => { if (e.target === m) m.remove(); });
    const j = await health();
    let integ = null;
    try { const r = await fetch('/api/integrity', { credentials: 'same-origin' }); integ = r.ok ? await r.json() : null; } catch (e) { integ = null; }
    const card = m.querySelector('.card');
    card.innerHTML = `<h2 id="pt-st-h">System status</h2>
      <p>${j ? '<span class="pill ok"><span class="dot"></span>Operational</span>' : '<span class="pill bad"><span class="dot"></span>Not reachable</span>'}</p>
      <dl>
        <dt>Server time</dt><dd>${j ? `${E(SH.longDate(j.now))} · ${E(j.now.slice(11, 19))} IST` : '—'}</dd>
        <dt>Language model</dt><dd>${j ? E(j.model) : '—'}</dd>
        <dt>Database</dt><dd>SQLite working copy, rebuilt from the seed on start and on Reset demo</dd>
        <dt>Integrity proof</dt><dd>${integ ? `${E(integ.total_conflicts)} double-bookings in ${E(integ.total_runs)} race runs (${E(integ.command)}, recorded run)` : 'not loaded'}</dd>
      </dl>
      <p class="sources">Source: <code>GET /healthz</code>, <code>GET /api/integrity</code></p>
      <button class="btn" type="button" id="pt-st-close">Close</button>`;
    card.querySelector('#pt-st-close').onclick = () => m.remove();
    card.querySelector('#pt-st-close').focus();
  }
  shell.status = status;

  mount();
})();
