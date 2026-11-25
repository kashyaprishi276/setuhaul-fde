/* "Break it yourself" lab (round 3 WP3). Presses POST /api/lab/race and shows what code reported:
   booked, refused by reason, conflicts and the 7 invariants. Every number comes from the server;
   nothing here decides anything. Self-contained (no core.js) so it works on any branch merge order. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const buttons = () => Array.from(document.querySelectorAll('button[data-drivers]'));

  // Theme: same storage key as the other pages ('sh-theme').
  const root = document.documentElement;
  try { const t = localStorage.getItem('sh-theme'); if (t) root.dataset.theme = t; } catch (e) { /* private mode */ }
  $('theme').addEventListener('click', () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('sh-theme', root.dataset.theme); } catch (e) { /* private mode */ }
  });

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const secs = (ms) => (ms / 1000).toFixed(ms < 10000 ? 2 : 1) + ' s';
  const reasons = (by) => Object.entries(by || {}).map(([k, v]) => `${esc(k)} ×${v}`).join(' · ');

  function tile(label, value, foot, tone) {
    return `<div class="kpi${tone ? ' ' + tone : ''}"><div class="label">${esc(label)}</div>` +
      `<div class="value">${esc(value)}</div><div class="foot" title="${esc(foot)}">${esc(foot) || '&nbsp;'}</div></div>`;
  }

  function render(r, fresh) {
    const dupes = r.mode === 'duplicates';
    const slot = r.slot || {};
    const where = `${slot.dock_code} ${slot.start}`;
    const second = dupes
      ? tile('Repeats absorbed', r.repeats_absorbed, `of ${r.requests} messages, no new effect`, '')
      : tile('Refused', r.refused, reasons(r.refused_by_reason) || 'none', '');
    $('tiles').innerHTML =
      tile('Booked', r.booked, dupes ? `${plural(r.holds_created, 'hold', 'holds')}, one booking` : `${r.winner || ''} on ${where}`, r.booked === 1 ? 'good' : 'bad') +
      second +
      tile('Conflicts', r.conflicts, r.conflicts === 0 ? 'double bookings: none' : 'invariants broken', r.conflicts === 0 ? 'good' : 'bad');

    const bits = [
      `${fresh ? 'This run' : 'Last run'} <span class="id">${esc(r.run_id)}</span>`,
      `${esc(slot.slot_id)} · ${esc(where)}${slot.preferred ? '' : ' (first free slot)'}`,
      dupes ? plural(r.requests, 'message', 'messages') : `${plural(r.drivers, 'driver', 'drivers')} · ${r.requests} requests`,
      `race ${secs(r.duration_ms)}`,
      r.scratch_deleted ? 'throwaway copy deleted' : 'copy NOT deleted',
    ];
    if (r.timed_out) bits.push('<b>stopped at the timeout</b>');
    if (r.errors && Object.keys(r.errors).length) bits.push(`errors: ${reasons(r.errors)}`);
    $('meta').innerHTML = bits.map((b) => `<span>${b}</span>`).join('');

    const inv = r.invariants || [];
    $('inv').innerHTML = inv.map((i) =>
      `<li><span>${esc(i.name)}${i.ok ? '' : `<span class="why">${esc(i.violations.join(', '))}</span>`}</span>` +
      `<span class="badge ${i.ok ? 'ok' : 'esc'}">${i.ok ? 'holds' : 'broken'}</span></li>`).join('');
    $('inv-count').textContent = inv.length;
    const passed = inv.filter((i) => i.ok).length;
    $('inv-when').textContent = `${passed} of ${inv.length} hold after ${r.run_id}`;
  }

  function setStatus(text, err) {
    $('status').textContent = text;
    $('status').classList.toggle('err', !!err);
  }

  async function run(btn) {
    const drivers = +btn.dataset.drivers;
    const mode = btn.dataset.mode;
    buttons().forEach((b) => { b.disabled = true; });
    setStatus(mode === 'duplicates'
      ? `Sending one driver's messages ${drivers} times at once, on a throwaway copy…`
      : `Releasing ${drivers} drivers at once on a throwaway copy… they queue on one SQLite write lock.`);
    try {
      const res = await fetch('/api/lab/race', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ drivers, mode }),
      });
      const body = await res.json().catch(() => ({}));
      if (res.ok) {
        render(body, true);
        setStatus(body.conflicts === 0
          ? `Done in ${secs(body.total_ms)}. Exactly ${plural(body.booked, 'booking', 'bookings')}, no double booking. It ran on a throwaway copy; the live board was not touched.`
          : `Done: ${body.conflicts} conflicts found.`, body.conflicts !== 0);
      } else if (res.status === 409) {
        setStatus(body.detail || 'A run is already in progress. Try again in a moment.', true);
      } else if (res.status === 401) {
        setStatus('Log in first: open /login, then come back.', true);
      } else if (res.status === 504) {
        setStatus('The run hit its timeout and was stopped. The recorded proof below still stands.', true);
      } else {
        setStatus(body.detail ? String(body.detail) : `The run failed (HTTP ${res.status}). The recorded proof below still stands.`, true);
      }
    } catch (e) {
      setStatus('Could not reach the server. The recorded proof below still stands.', true);
    } finally {
      buttons().forEach((b) => { b.disabled = false; });
    }
  }

  async function loadRecorded() {
    try {
      const res = await fetch('/api/integrity', { credentials: 'same-origin' });
      if (!res.ok) return;
      const j = await res.json();
      const races = Object.keys(j.races || {}).length;
      $('recorded').innerHTML =
        `<div class="big">${j.total_runs} race runs · ${j.total_conflicts} double bookings</div>` +
        `<p class="muted">${races} race types, ${(j.invariants || []).length} invariants checked after every run. ` +
        `${esc(j.command || 'make integrity')}, ${esc(String(j.generated_at || '').slice(0, 10))}.</p>` +
        '<a href="/api/integrity">Open the recorded result</a>';
    } catch (e) { /* keep the static fallback */ }
  }

  async function loadLatest() {
    try {
      const res = await fetch('/api/lab/runs/latest', { credentials: 'same-origin' });
      if (res.ok) { render(await res.json(), false); setStatus('Showing the last run. Press a button to run again.'); }
    } catch (e) { /* nothing to show yet */ }
  }

  // Narrow screens: the nav scrolls sideways; keep the current page's link in view.
  const nav = document.querySelector('.topbar nav');
  const here = nav && nav.querySelector('a[aria-current="page"]');
  if (here && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = here.offsetLeft - nav.offsetLeft - (nav.clientWidth - here.offsetWidth) / 2;

  buttons().forEach((b) => b.addEventListener('click', () => run(b)));
  loadRecorded();
  loadLatest();
})();
