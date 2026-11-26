/* Booking timeline (round 3 WP4): renders GET /api/timeline as one row per event.
   Display only: every word here comes from the API, which builds it from stored rows.
   Round 5 (D25): a shipment planned on the portal starts with "Shipment created" (source portal),
   and every live load offers "Open the driver app for this load" (body.driver_url), which opens
   /driver?driver=DRVnnn&shipment=SHPnnnn with that load selected. */
(function () {
  'use strict';

  var TAGS = ['Driver', 'AI', 'Code', 'Database', 'Person'];
  var CHIP = { Driver: 'badge', AI: 'badge held', Code: 'badge tag-code', Database: 'badge booked', Person: 'badge tag-person' };
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var hiddenTags = {};
  var last = null;

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function dayLabel(day) {
    var p = (day || '').split('-');
    return p.length === 3 ? (+p[2]) + ' ' + MONTHS[+p[1] - 1] : '';
  }

  function theme() {
    var root = document.documentElement;
    try { var t = localStorage.getItem('sh-theme'); if (t) root.dataset.theme = t; } catch (e) { /* private mode */ }
    // the switch itself is the portal shell's (shell.js)
  }

  function params() {
    var q = new URLSearchParams(location.search);
    if (q.get('appointment_id')) return { appointment_id: q.get('appointment_id') };
    if (q.get('shipment_id')) return { shipment_id: q.get('shipment_id') };
    return null;
  }

  function renderTags(counts) {
    $('tags').innerHTML = TAGS.filter(function (t) { return counts[t]; }).map(function (t) {
      return '<button type="button" data-tag="' + t + '" aria-pressed="' + (!hiddenTags[t]) + '">' +
        '<span class="' + CHIP[t] + '">' + t + ' <span class="num">' + counts[t] + '</span></span></button>';
    }).join('');
    Array.prototype.forEach.call($('tags').querySelectorAll('button'), function (b) {
      b.addEventListener('click', function () {
        var t = b.getAttribute('data-tag');
        hiddenTags[t] = !hiddenTags[t];
        render(last);
      });
    });
  }

  function row(e, today) {
    var cls = [];
    if (e.source === 'seed') cls.push('seed');
    if (e.source === 'portal') cls.push('portal');
    if (e.source === 'review') cls.push('review'); // D26: a person on /cases
    if (e.kind === 'driver_message') cls.push('turn');
    var day = e.day && e.day !== today ? '<small>' + esc(dayLabel(e.day)) + '</small>' : '';
    var turn = e.turn ? '<small>message ' + e.turn + '</small>' : (e.source === 'seed' ? '<small>seed</small>' : e.source === 'portal' ? '<small>portal</small>' : e.source === 'review' ? '<small>human review</small>' : '');
    var text = e.hidden ? '<span class="hidden">' + esc(e.text) + '</span>' : esc(e.text);
    var rows = e.rows && e.rows.length ? '<span class="rows">' + esc(e.rows.join(' · ')) + '</span>' : '';
    return '<li class="' + cls.join(' ') + '" data-kind="' + esc(e.kind) + '">' +
      '<div class="when"><time datetime="' + esc(e.ts) + '">' + esc(e.time) + '</time>' + day + turn + '</div>' +
      '<div><span class="' + CHIP[e.tag] + '">' + esc(e.tag) + '</span></div>' +
      '<div class="what">' + text + rows + '</div></li>';
  }

  function render(body) {
    if (!body) return;
    var today = (body.now || '').slice(0, 10);
    var shown = body.events.filter(function (e) { return !hiddenTags[e.tag]; });
    $('n').textContent = shown.length;
    renderTags(body.counts || {});
    var scope = body.scope.appointment_id ? 'Appointment ' + body.scope.appointment_id + ' · ' : '';
    $('sub').textContent = scope + body.shipment_id + ' · ' + body.driver_id +
      ' · every step to the second, from stored rows. The model only reads words and picks a tool; code and the database decide.';
    var link = $('drvlink');
    link.hidden = !body.driver_url;
    if (body.driver_url) link.href = body.driver_url;
    var note = $('note');
    if (body.note && body.created_on_portal) {
      note.hidden = false;
      note.className = 'notice note-new';
      note.innerHTML = '<span><b>New shipment.</b> ' + esc(body.note) + '</span>';
    } else if (body.note) {
      note.hidden = false;
      note.className = 'notice note-seed';
      var rest = body.note.replace(/^Seed history only: /, '');
      note.innerHTML = '<span><b>Seed history only.</b> ' + esc(rest.charAt(0).toUpperCase() + rest.slice(1)) + '</span>';
    } else {
      note.hidden = true;
    }
    $('body').innerHTML = shown.length
      ? '<ol class="events">' + shown.map(function (e) { return row(e, today); }).join('') + '</ol>'
      : '<div class="empty"><b>No events</b><span>Nothing stored for this filter.</span></div>';
  }

  function fail(msg) {
    $('note').hidden = false;
    $('note').className = 'notice';
    $('note').innerHTML = '<span>' + esc(msg) + '</span>';
  }

  function load(p) {
    var url = '/api/timeline?' + new URLSearchParams(p).toString();
    fetch(url, { credentials: 'same-origin' }).then(function (r) {
      if (r.status === 401) { location.href = '/login'; return null; }
      if (r.status === 404) { fail('No shipment or appointment with that id.'); return null; }
      if (!r.ok) { fail('Could not load the timeline (' + r.status + ').'); return null; }
      return r.json();
    }).then(function (body) {
      if (!body) return;
      last = body;
      $('q').value = p.appointment_id || p.shipment_id;
      render(body);
    }).catch(function () { fail('Could not reach the server.'); });
  }

  $('find').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var v = $('q').value.trim().toUpperCase();
    if (!v) return;
    var key = v.indexOf('APT') === 0 ? 'appointment_id' : 'shipment_id';
    location.search = '?' + key + '=' + encodeURIComponent(v);
  });

  theme();
  var p = params();
  if (p) load(p);
})();
