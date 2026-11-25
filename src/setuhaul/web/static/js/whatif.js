/* ETA what-if (round 3 WP4): a gate-time slider over GET /api/feasibility?eta=HH:MM.
   Display only. Every verdict, reason and the `earliest` line come from the server's domain code;
   this file only draws them. Nothing here holds, books or touches the driver's chat. */
(function () {
  'use strict';

  // Plain words beside the code's own Reason names (display only, never a decision).
  var WORDS = {
    SLOT_TAKEN: 'another booking or hold has this slot',
    SLOT_BLOCKED: 'the warehouse blocked this slot',
    SLOT_ALREADY_STARTED: 'the truck reaches the dock after the 30-min grace',
    NEXT_SLOT_UNAVAILABLE: 'the unload runs into a slot that is not free',
    DOCK_UNAVAILABLE: 'the dock is out of service then',
    DOCK_TYPE_MISMATCH: 'wrong dock type for this load',
    OVERWEIGHT: 'the load is heavier than this dock takes',
    REEFER_REQUIRED: 'a chilled load needs a reefer dock',
    OUTSIDE_OPENING_HOURS: 'outside opening hours',
    AFTER_DRIVER_DEADLINE: 'finishes after the driver must leave',
    STARTS_AFTER_LAST_START: 'starts after 21:00: a person must approve',
    FINISHES_AFTER_CLOSE: 'finishes after close: a person must approve',
    WRONG_FACILITY: 'another facility'
  };
  var SHORT = {
    SLOT_TAKEN: 'taken', SLOT_BLOCKED: 'blocked', SLOT_ALREADY_STARTED: 'too late',
    NEXT_SLOT_UNAVAILABLE: 'runs over', DOCK_UNAVAILABLE: 'dock down', DOCK_TYPE_MISMATCH: 'dock type',
    OVERWEIGHT: 'too heavy', REEFER_REQUIRED: 'needs reefer', OUTSIDE_OPENING_HOURS: 'closed',
    AFTER_DRIVER_DEADLINE: 'past deadline', STARTS_AFTER_LAST_START: 'after 21:00',
    FINISHES_AFTER_CLOSE: 'after close', WRONG_FACILITY: 'other site'
  };
  var state = { ship: null, onFile: null, body: null, sel: null, seq: 0, timer: null };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function hhmm(min) { return String(Math.floor(min / 60)).padStart(2, '0') + ':' + String(min % 60).padStart(2, '0'); }
  function mins(t) { var p = t.split(':'); return (+p[0]) * 60 + (+p[1]); }
  function api(url) {
    return fetch(url, { credentials: 'same-origin' }).then(function (r) {
      if (r.status === 401) { location.href = '/login'; throw new Error('login'); }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  function theme() {
    var root = document.documentElement;
    try { var t = localStorage.getItem('sh-theme'); if (t) root.dataset.theme = t; } catch (e) { /* private mode */ }
    $('theme').addEventListener('click', function () {
      var dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
      root.dataset.theme = dark ? 'light' : 'dark';
      try { localStorage.setItem('sh-theme', root.dataset.theme); } catch (e) { /* private mode */ }
    });
  }

  function why(s) {
    var where = s.dock_code + ' ' + s.start.slice(11, 16);
    var gate = s.latest_gate ? 'Fits if the truck reaches the gate by ' + s.latest_gate + '.' : 'No arrival time fixes this.';
    if (s.past) return { head: where + ': already over', body: 'The slot has ended.' };
    if (s.verdict === 'FEASIBLE') {
      return { head: where + ' fits', body: 'Reach the gate by ' + s.report_by.slice(11, 16) + '; unloading starts ' +
        s.unload_start.slice(11, 16) + '. ' + gate + ' Slots used: ' + s.slot_ids.join(', ') + '.' };
    }
    var reasons = s.reasons.map(function (r) { return r + ' (' + (WORDS[r] || r) + ')'; }).join('; ');
    var verdict = s.verdict === 'NEEDS_APPROVAL' ? 'needs a person\'s approval' : 'refused';
    return { head: where + ' ' + verdict + ': ' + s.reasons.join(', '), body: reasons + '. ' + gate };
  }

  function showWhy(s) {
    var w = why(s);
    $('why').innerHTML = '<b>' + esc(w.head) + '</b><span class="muted">' + esc(w.body) + '</span>';
  }

  function cellClass(s) { return s.past ? 'PAST' : s.verdict; }
  function cellWord(s) {
    if (s.past) return 'past';
    if (s.verdict === 'FEASIBLE') return 'fits';
    if (s.verdict === 'NEEDS_APPROVAL') return 'approval';
    return SHORT[s.reasons[0]] || s.reasons[0] || 'refused';
  }

  function renderGrid(body) {
    var docks = {}, hours = {};
    body.slots.forEach(function (s) {
      docks[s.dock_code] = true;
      if (!s.past) hours[s.start.slice(11, 13)] = true; // hours already over: counted, not drawn
    });
    var dockList = Object.keys(docks).sort();
    var hourList = Object.keys(hours).sort();
    var html = '<thead><tr><th class="dock" scope="col">Dock</th>' + hourList.map(function (h) {
      return '<th scope="col">' + h + ':00</th>';
    }).join('') + '</tr></thead><tbody>';
    dockList.forEach(function (d) {
      html += '<tr><td class="dock">' + esc(d) + '</td>';
      hourList.forEach(function (h) {
        var here = body.slots.filter(function (s) { return s.dock_code === d && s.start.slice(11, 13) === h; });
        html += '<td>' + here.map(function (s) {
          var w = why(s);
          return '<button type="button" class="cell ' + cellClass(s) + (s.slot_id === state.sel ? ' sel' : '') +
            '" data-slot="' + esc(s.slot_id) + '" title="' + esc(w.head + '. ' + w.body) + '">' +
            '<b>' + esc(s.start.slice(11, 16)) + '</b><span>' + esc(cellWord(s)) + '</span></button>';
        }).join('') + '</td>';
      });
      html += '</tr>';
    });
    $('grid').innerHTML = html + '</tbody>';
    var bySlot = {};
    body.slots.forEach(function (s) { bySlot[s.slot_id] = s; });
    Array.prototype.forEach.call($('grid').querySelectorAll('.cell'), function (b) {
      var s = bySlot[b.getAttribute('data-slot')];
      b.addEventListener('mouseenter', function () { showWhy(s); });
      b.addEventListener('focus', function () { showWhy(s); });
      b.addEventListener('click', function () { state.sel = s.slot_id; renderGrid(state.body); showWhy(s); });
    });
    if (state.sel && bySlot[state.sel]) showWhy(bySlot[state.sel]);
  }

  function render(body) {
    state.body = body;
    var e = body.earliest || {};
    $('line').textContent = e.line || '';
    $('basis').textContent = e.basis || '';
    $('label').textContent = (body.what_if && body.what_if.label) || 'WHAT-IF · NOTHING BOOKED';
    var n = body.counts;
    $('counts').innerHTML = 'Code checked <b class="num">' + n.checked + '</b> slots:' +
      ' <span class="badge ok"><span class="num">' + n.feasible + '</span>&nbsp;fit</span>' +
      ' <span class="badge held"><span class="num">' + n.needs_approval + '</span>&nbsp;need approval</span>' +
      ' <span class="badge blocked"><span class="num">' + n.refused + '</span>&nbsp;refused</span>' +
      ' <span class="badge free"><span class="num">' + n.past + '</span>&nbsp;past</span>';
    $('sub').textContent = body.shipment_id + ' · ' + body.driver_id + ' · now ' + body.now.slice(11, 16) +
      '. Code re-runs its feasibility check for every slot. Nothing is held or booked, and the driver\'s chat is untouched.';
    renderGrid(body);
  }

  function ask() {
    var eta = hhmm(+$('eta').value);
    $('eta-out').textContent = eta;
    clearTimeout(state.timer);
    state.timer = setTimeout(function () {
      var seq = ++state.seq;
      api('/api/feasibility?shipment_id=' + encodeURIComponent(state.ship) + '&eta=' + eta).then(function (body) {
        if (seq !== state.seq) return; // a newer slider position already asked
        render(body);
        history.replaceState(null, '', '/whatif?shipment_id=' + encodeURIComponent(state.ship) + '&eta=' + eta);
      }).catch(function (err) { if (err.message !== 'login') $('line').textContent = 'Could not load code\'s answer (' + err.message + ').'; });
    }, 120);
  }

  function presets(onFile, min, max) {
    var base = Math.max(mins(onFile), min);
    var list = [['On file', mins(onFile)], ['+30 min', base + 30], ['+1 h', base + 60], ['+2 h', base + 120], ['20:50', mins('20:50')]];
    $('presets').innerHTML = '<span id="eta-help">ETA on file: <b class="num">' + esc(onFile) + '</b></span>' +
      list.filter(function (p) { return p[1] >= min && p[1] <= max; }).map(function (p) {
        return '<button type="button" class="btn" data-eta="' + p[1] + '">' + esc(p[0] === 'On file' ? onFile : p[0]) + '</button>';
      }).join('');
    Array.prototype.forEach.call($('presets').querySelectorAll('button'), function (b) {
      b.addEventListener('click', function () { $('eta').value = b.getAttribute('data-eta'); ask(); });
    });
  }

  function load(ship, wanted) {
    state.ship = ship;
    state.sel = null;
    api('/api/feasibility?shipment_id=' + encodeURIComponent(ship)).then(function (base) {
      var now = mins(base.now.slice(11, 16));
      var min = Math.ceil(now / 5) * 5, max = 22 * 60;
      state.onFile = base.eta_used.time;
      var slider = $('eta');
      slider.min = min; slider.max = max;
      var start = wanted ? mins(wanted) : mins(state.onFile);
      slider.value = Math.min(max, Math.max(min, Math.round(start / 5) * 5));
      presets(state.onFile, min, max);
      ask();
    }).catch(function (err) { if (err.message !== 'login') $('line').textContent = 'Unknown truck ' + ship + '.'; });
  }

  function init() {
    theme();
    var q = new URLSearchParams(location.search);
    var ship = (q.get('shipment_id') || 'SHP1006').toUpperCase();
    var wanted = /^\d{2}:\d{2}$/.test(q.get('eta') || '') ? q.get('eta') : null;
    api('/api/drivers').then(function (drivers) {
      var opts = [];
      drivers.forEach(function (d) {
        d.shipments.forEach(function (s) {
          opts.push('<option value="' + esc(s.shipment_id) + '">' + esc(s.shipment_id + ' · ' + d.driver_id + ' · ' + d.name +
            ' · ' + s.dock_type.toLowerCase()) + '</option>');
        });
      });
      $('ship').innerHTML = opts.join('');
      $('ship').value = ship;
    }).catch(function () { /* keep the single default option */ });
    $('ship').addEventListener('change', function () { load($('ship').value, null); });
    $('eta').addEventListener('input', ask);
    load(ship, wanted);
  }

  init();
})();
