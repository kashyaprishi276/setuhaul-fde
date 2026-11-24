/* SetuHaul UI core. Two halves:
 *  1. CLIENT HELPERS (SH.api, SH.time, SH.Poller, SH.diffSlots, SH.esc). These are production code:
 *     the build agent copies them into src/setuhaul/web/static/js/core.js unchanged.
 *  2. MOCK SERVER (SH.Mock). Docs only. It answers the same URLs as src/setuhaul/web/app.py, with the
 *     same JSON shapes, plus the read-only additions in docs/ui/handoff.md §API. Seed rows are the real
 *     Jaipur rows from data/setuhaul.sqlite as /api/board returns them at 10:15 on 4 Aug 2026.
 *     The mock's "code" is a small imitation of capacity.py so the reviewer can click through the
 *     race, a hold expiring and an escalation. It is not the product and decides nothing real.
 */
(function () {
  'use strict';
  const SH = (window.SH = window.SH || {});
  const OFF = 5.5 * 3600e3;

  /* ------------------------------------------------------------------ client helpers */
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
  SH.api = function (url, opts) {
    const f = window.SH_MOCK ? SH.mock.fetch : window.fetch.bind(window);
    return f(url, opts);
  };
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
  SH.LANG = { en: 'EN', hi: 'हिं', 'hi-Latn': 'Hinglish' };

  /* ------------------------------------------------------------------ mock server */
  const T = SH.time;
  const D = '2026-08-04T';
  const at = (hm) => D + hm + ':00+05:30';
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const rnd = (a, b) => a + Math.random() * (b - a);
  const hex = (n) => Array.from({ length: n }, () => '0123456789ABCDEF'[Math.floor(Math.random() * 16)]).join('');

  const FACILITY = { facility_id: 'FAC-JAI-01', facility_name: 'SetuHaul Jaipur Distribution Centre', open_time: '06:00', close_time: '22:00' };
  const DOCKS = [
    ['D1', 'STANDARD', 20000], ['D2', 'STANDARD', 25000], ['D3', 'STANDARD', 20000],
    ['D4', 'STANDARD', 25000], ['D5', 'REEFER', 22000], ['D6', 'HEAVY', 35000],
  ].map(([c, t, w]) => ({ dock_id: 'DOCK-JAI-' + c, dock_code: c, dock_type: t, max_vehicle_weight_kg: w, dock_status: 'ACTIVE' }));
  // [slot no, dock, start, end, seed state, shipment, note]  (real /api/board at 10:15)
  const SEED = [["001","1","08:00","09:00","PA","",""],["002","1","09:00","10:00","BO","SHP1003",""],["003","1","10:00","11:00","BO","SHP1007",""],["004","1","11:00","12:00","BO","SHP1014",""],["005","1","12:00","13:00","BO","SHP1017",""],["006","1","13:00","14:00","FR","",""],["007","1","14:00","15:00","FR","",""],["008","1","15:00","16:00","FR","",""],["009","1","16:00","17:00","FR","",""],["010","1","17:00","18:00","FR","",""],["011","1","18:00","19:00","FR","",""],["012","1","19:00","20:00","FR","",""],["013","1","20:00","21:00","FR","",""],["014","1","21:00","22:00","FR","",""],["015","2","08:00","09:00","BO","SHP1002",""],["016","2","09:00","10:00","BO","SHP1004",""],["017","2","10:00","11:00","FR","",""],["018","2","11:00","12:00","BO","SHP1013",""],["019","2","12:00","13:00","FR","",""],["020","2","13:00","14:00","FR","",""],["021","2","14:00","15:00","FR","",""],["022","2","15:00","16:00","FR","",""],["023","2","16:00","17:00","FR","",""],["024","2","17:00","18:00","FR","",""],["025","2","18:00","19:00","BO","SHP1020",""],["026","2","19:00","20:00","FR","",""],["027","2","20:00","21:00","FR","",""],["028","2","21:00","22:00","FR","",""],["029","3","08:00","09:00","PA","",""],["030","3","09:00","10:00","BO","SHP1005","BREAKDOWN: Hydraulic dock leveller failure"],["031","3","10:00","11:00","BL","","Hydraulic leveller breakdown"],["032","3","11:00","12:00","BL","","Hydraulic leveller breakdown"],["033","3","12:00","13:00","BL","","Hydraulic leveller breakdown"],["034","3","13:00","14:00","FR","",""],["035","3","14:00","15:00","FR","",""],["036","3","15:00","16:00","FR","",""],["037","3","16:00","17:00","FR","",""],["038","3","17:00","18:00","FR","",""],["039","3","18:00","19:00","FR","",""],["040","3","19:00","20:00","FR","",""],["041","3","20:00","21:00","FR","",""],["042","3","21:00","22:00","FR","",""],["043","4","08:00","09:00","PA","",""],["044","4","09:00","10:00","PA","",""],["045","4","10:00","11:00","BO","SHP1006",""],["046","4","11:00","12:00","BO","SHP1009",""],["047","4","12:00","13:00","BO","SHP1009",""],["048","4","13:00","14:00","FR","",""],["049","4","14:00","15:00","FR","",""],["050","4","15:00","16:00","FR","",""],["051","4","16:00","17:00","FR","",""],["052","4","17:00","18:00","FR","",""],["053","4","18:00","19:00","FR","",""],["054","4","19:00","20:00","FR","",""],["055","4","20:00","21:00","FR","",""],["056","4","21:00","22:00","FR","",""],["057","5","08:00","09:00","PA","",""],["058","5","09:00","10:00","PA","",""],["059","5","10:00","11:00","FR","",""],["060","5","11:00","12:00","BO","SHP1010",""],["061","5","12:00","13:00","FR","",""],["062","5","13:00","14:00","FR","",""],["063","5","14:00","15:00","FR","",""],["064","5","15:00","16:00","FR","",""],["065","5","16:00","17:00","FR","",""],["066","5","17:00","18:00","BO","SHP1015",""],["067","5","18:00","19:00","BL","","Refrigeration power maintenance"],["068","5","19:00","20:00","BL","","Refrigeration power maintenance"],["069","5","20:00","21:00","BL","","Refrigeration power maintenance"],["070","5","21:00","22:00","BL","","Refrigeration power maintenance"],["071","6","08:00","09:30","PA","",""],["072","6","09:30","11:00","FR","",""],["073","6","11:00","12:30","BO","SHP1011",""],["074","6","12:30","14:00","FR","",""],["075","6","14:00","15:30","FR","",""],["076","6","15:30","17:00","FR","",""],["077","6","17:00","18:30","FR","",""],["078","6","18:30","20:00","FR","",""],["079","6","20:00","21:30","FR","",""]];
  // DB facts for the four scripted shipments (shipments, drivers, appointments tables).
  const SHIP = {
    SHP1006: { driver_id: 'DRV006', phone: '+91-9000010006', dock_type: 'STANDARD', kg: 7800, priority: 'HIGH', unload: 45, product: 'Medical devices', temp: false, appt: 'SLOT-JAI-045' },
    SHP1013: { driver_id: 'DRV013', phone: '+91-9000010013', dock_type: 'STANDARD', kg: 14000, priority: 'NORMAL', unload: 60, product: 'Agricultural inputs', temp: false, appt: 'SLOT-JAI-018' },
    SHP1017: { driver_id: 'DRV001', phone: '+91-9000010001', dock_type: 'STANDARD', kg: 11500, priority: 'LOW', unload: 50, product: 'Auto components', temp: false, appt: 'SLOT-JAI-005' },
    SHP1015: { driver_id: 'DRV015', phone: '+91-9000010015', dock_type: 'REEFER', kg: 15000, priority: 'HIGH', unload: 60, product: 'Dairy products', temp: true, appt: 'SLOT-JAI-066' },
  };
  const FAC = FACILITY.facility_name;
  const DRIVERS = [
    { driver_id: 'DRV006', name: 'Manoj Sharma', shipments: [{ shipment_id: 'SHP1006', facility: FAC, planned_eta: at('10:20'), dock_type: 'STANDARD', status: 'IN_TRANSIT' }] },
    { driver_id: 'DRV013', name: 'Kailash Gurjar', shipments: [{ shipment_id: 'SHP1013', facility: FAC, planned_eta: at('10:00'), dock_type: 'STANDARD', status: 'IN_TRANSIT' }] },
    { driver_id: 'DRV001', name: 'Rajesh Kumar', shipments: [{ shipment_id: 'SHP1017', facility: FAC, planned_eta: at('12:15'), dock_type: 'STANDARD', status: 'IN_TRANSIT' }] },
    { driver_id: 'DRV015', name: 'Mohammed Salim', shipments: [{ shipment_id: 'SHP1015', facility: FAC, planned_eta: at('17:30'), dock_type: 'REEFER', status: 'IN_TRANSIT' }] },
  ];
  const SEED_THREAD = { DRV001: 'THR011', DRV015: 'THR005' }; // seed threads; others get WEB-… ids
  const INTEGRITY = {
    generated_at: '2026-11-24T02:43:59+05:30', runs_per_race: 100, total_runs: 335, total_conflicts: 0,
    invariants: ['at most one ACTIVE claim per slot', 'every ACTIVE booking claim has a live appointment', 'every live appointment claims its slot', 'at most one live appointment per slot (seed index)', 'at most one current live appointment per shipment (seed index)', 'at most one ACTIVE hold per shipment', 'no ACTIVE hold claim under a non-ACTIVE hold'],
    races: {
      expiry_during_confirm: { note: 'A confirms at TTL-1s while B holds the same slot at TTL', threads: 2, runs: 100, conflicts: 0 },
      multi_slot_vs_single_slots: { note: '75-min truck on D4 13:00+14:00 vs 45-min trucks on 13:00 and on 14:00', threads: 3, runs: 100, conflicts: 0 },
      one_slot_10_drivers: { note: '10 look-alike trucks confirm D4 13:00 at once', threads: 10, runs: 100, conflicts: 0 },
      one_slot_50_drivers: { note: '50 look-alike trucks confirm D4 13:00 at once', threads: 50, runs: 10, conflicts: 0 },
      retries_and_duplicates: { note: '20x same hold key + 1 resend with a new key, then 20x same confirm key', threads: 21, runs: 25, conflicts: 0 },
    },
    source: 'eval/results/integrity.json', command: 'make integrity',
  };
  const CONTACT = { contact_id: 'CON003', name: 'Anita Joshi', role: 'shift manager' };
  const REASON_TEXT = {
    PERISHABLE_URGENT: 'temperature-controlled load with no usable slot',
    NO_FEASIBLE_SLOT: 'no feasible slot remains today',
    LLM_FAILURE: 'the assistant could not process the message',
  };

  /* reply wording: in the product the model words the reply and replies.check() verifies every
     time and dock against tool output. The mock uses fixed templates in three languages. */
  const W = {
    en: {
      opts: (o) => 'These slots are free for you:\n' + o + '\nReply with the number to hold one.',
      line: (i, d, t, g) => `${i}) Dock ${d} at ${t}, reach the gate by ${g}`,
      held: (d, t, u) => `Dock ${d} at ${t} is held for you until ${u}. Reply YES to book it.`,
      booked: (d, g, t) => `Booked: Dock ${d}. Reach the gate by ${g}. Unloading starts ${t}.`,
      taken: (d, t, o) => `Sorry, Dock ${d} at ${t} is no longer available: another truck just took it.\nNext free:\n` + o,
      expired: (d, t) => `Sorry, Dock ${d} at ${t} is no longer available: your hold ran out. I'm checking what else is free.`,
      released: (d, t, o) => `OK, I let Dock ${d} at ${t} go. Still free for you:\n` + o,
      esc: (n, r, u) => `I can't find a safe slot automatically. ${n} (${r}) has your case and will contact you.` + (u ? ' It is marked urgent.' : ''),
      llm: (n, r) => `Sorry, I can't read messages right now. ${n} (${r}) has your case and will contact you.`,
      ask: 'What time do you expect to reach the gate? Please send it like 11:30.',
      status: (d, t, g) => `You are booked at Dock ${d}, ${t}. Reach the gate by ${g}.`,
      escStatus: (n) => `Your case is with ${n}. They will contact you.`,
      nohold: 'Nothing is held for you right now. Reply with an option number first.',
    },
    'hi-Latn': {
      opts: (o) => 'Ye slots aapke liye khaali hain:\n' + o + '\nHold karne ke liye number bhejiye.',
      line: (i, d, t, g) => `${i}) Dock ${d}, ${t} — gate par ${g} tak`,
      held: (d, t, u) => `Dock ${d}, ${t} aapke liye ${u} tak hold hai. Book karne ke liye YES bhejiye.`,
      booked: (d, g, t) => `Book ho gaya: Dock ${d}. Gate par ${g} tak pahunchiye. Unloading ${t} se.`,
      taken: (d, t, o) => `Sorry, Dock ${d}, ${t} ab khaali nahi hai: doosre truck ne abhi le liya.\nAgle khaali slot:\n` + o,
      expired: (d, t) => `Sorry, Dock ${d}, ${t} ab nahi hai: aapka hold khatam ho gaya. Main dekh raha hoon aur kya khaali hai.`,
      released: (d, t, o) => `Theek hai, Dock ${d}, ${t} chhod diya. Ye abhi bhi khaali hain:\n` + o,
      esc: (n, r, u) => `Mujhe khud se koi safe slot nahi mila. ${n} (${r}) ke paas aapka case hai, woh aapse contact karengi.` + (u ? ' Ise urgent mark kiya gaya hai.' : ''),
      llm: (n, r) => `Sorry, abhi message padh nahi pa raha. ${n} (${r}) ke paas aapka case hai, woh contact karengi.`,
      ask: 'Gate par kitne baje pahunchenge? Aise bhejiye: 11:30',
      status: (d, t, g) => `Aapka booking Dock ${d}, ${t} par hai. Gate par ${g} tak pahunchiye.`,
      escStatus: (n) => `Aapka case ${n} ke paas hai. Woh contact karengi.`,
      nohold: 'Abhi kuch hold nahi hai. Pehle option ka number bhejiye.',
    },
    hi: {
      opts: (o) => 'ये स्लॉट आपके लिए खाली हैं:\n' + o + '\nहोल्ड करने के लिए नंबर भेजें।',
      line: (i, d, t, g) => `${i}) डॉक ${d}, ${t} — गेट पर ${g} तक`,
      held: (d, t, u) => `डॉक ${d}, ${t} आपके लिए ${u} तक होल्ड है। बुक करने के लिए YES भेजें।`,
      booked: (d, g, t) => `बुक हो गया: डॉक ${d}। गेट पर ${g} तक पहुँचें। अनलोडिंग ${t} से।`,
      taken: (d, t, o) => `माफ़ कीजिए, डॉक ${d}, ${t} अब खाली नहीं है: दूसरे ट्रक ने अभी ले लिया।\nअगले खाली स्लॉट:\n` + o,
      expired: (d, t) => `माफ़ कीजिए, डॉक ${d}, ${t} अब नहीं है: आपका होल्ड खत्म हो गया। मैं देख रहा हूँ और क्या खाली है।`,
      released: (d, t, o) => `ठीक है, डॉक ${d}, ${t} छोड़ दिया। ये अभी भी खाली हैं:\n` + o,
      esc: (n, r, u) => `मुझे अपने-आप कोई सुरक्षित स्लॉट नहीं मिला। ${n} (शिफ्ट मैनेजर) के पास आपका केस है, वे आपसे संपर्क करेंगी।` + (u ? ' इसे अर्जेंट मार्क किया गया है।' : ''),
      llm: (n) => `माफ़ कीजिए, अभी मैसेज पढ़ नहीं पा रहा। ${n} (शिफ्ट मैनेजर) के पास आपका केस है।`,
      ask: 'आप गेट पर कितने बजे पहुँचेंगे? ऐसे भेजें: 11:30',
      status: (d, t, g) => `आपकी बुकिंग डॉक ${d}, ${t} पर है। गेट पर ${g} तक पहुँचें।`,
      escStatus: (n) => `आपका केस ${n} के पास है। वे संपर्क करेंगी।`,
      nohold: 'अभी कुछ होल्ड नहीं है। पहले विकल्प का नंबर भेजें।',
    },
  };

  /* the "model" half of the mock: pull facts out of driver text (in the product: an LLM call) */
  function extract(text, th) {
    const raw = text.trim();
    const t = raw.replace(/[०-९]/g, (d) => '०१२३४५६७८९'.indexOf(d)).toLowerCase();
    const f = { eta_time: null, delay_minutes: null, delay_reason: null, earliest_wanted: null, intent: 'REPORT_DELAY', chosen_option: null, language: 'en' };
    if (/[ऀ-ॿ]/.test(raw)) f.language = 'hi';
    else if (/\b(bhai|baje|pahunch\w*|ghanta|hai|nahi|haan|kar\w*|chahiye|mein|tak|baad|jaldi|wala)\b/.test(t)) f.language = 'hi-Latn';
    else f.language = th.language || 'en';
    if (/^\s*[1-3]\s*$/.test(t)) { f.intent = 'CHOOSE_OPTION'; f.chosen_option = +t.trim(); }
    else if (/same one|wahi|वही|first one|pehla|पहला/.test(t)) { f.intent = 'CHOOSE_OPTION'; f.chosen_option = 1; }
    else if (/^(yes|y|haan|ha|han|हाँ|हां|ok|book|confirm|ji)\b/.test(t)) f.intent = 'CONFIRM';
    else if (/^(no|nahi|नहीं|cancel|mat)\b/.test(t)) f.intent = 'DECLINE';
    else if (/later|afternoon|baad mein|शाम|aur koi/.test(t)) f.intent = 'ASK_LATER';
    const evening = /evening|tonight|shaam|शाम|raat|रात/.test(t);
    const m = t.match(/(\d{1,2})[:.](\d{2})/) || t.match(/(\d{1,2})\s*(?:baje|बजे)/);
    if (m && f.intent !== 'CHOOSE_OPTION') {
      let h = +m[1]; if (h < 8 || (evening && h < 12)) h += 12;
      f.eta_time = String(h).padStart(2, '0') + ':' + (m[2] || '00');
    }
    const after = t.match(/after\s*(\d{1,2})\s*(pm)?/) || t.match(/(\d{1,2})\s*(?:ke baad|के बाद)/);
    if (after) { let h = +after[1]; if (h < 8 || after[2]) h = h < 12 ? h + 12 : h; f.earliest_wanted = String(h).padStart(2, '0') + ':00'; }
    if (/(one|1|ek|एक)\s*(hour|ghanta|घंटा)/.test(t)) f.delay_minutes = 60;
    if (/traffic|jam|जाम/.test(t)) f.delay_reason = 'TRAFFIC';
    if (/tyre|puncture|breakdown|टायर/.test(t)) f.delay_reason = 'BREAKDOWN';
    if (f.intent === 'REPORT_DELAY' && !f.eta_time && !f.delay_minutes && /slot|options?|possible|free/.test(t)) f.intent = 'ASK_OPTIONS';
    return f;
  }

  SH.Mock = function () {
    let speed = 1, base = SH.time.ms(at('10:15')), realAt = Date.now();
    const faults = { down: false, stale: false, auth: false, cap: false, llm: false };
    let slots, claims, handoffs, threads, turnsUsed;
    const TURN_CAP = 40, TTL = 300e3, SID = 'a1b2c3d4';
    const now = () => base + (Date.now() - realAt) * speed;
    const shift = (sec) => { base = now() + sec * 1000; realAt = Date.now(); };
    function reset() {
      base = SH.time.ms(at('10:15')); realAt = Date.now(); turnsUsed = 0;
      slots = SEED.map((r) => ({ slot_id: 'SLOT-JAI-' + r[0], dock_id: 'DOCK-JAI-D' + r[1], dock_code: 'D' + r[1], start: at(r[2]), end: at(r[3]), blocked: r[4] === 'BL', note: r[6] || null }));
      claims = new Map();
      for (const r of SEED) if (r[4] === 'BO') claims.set('SLOT-JAI-' + r[0], { kind: 'BOOKING', shipment_id: r[5] });
      handoffs = []; threads = {};
      for (const k in SHIP) SHIP[k].cur = SHIP[k].appt;
    }
    reset();
    const slot = (id) => slots.find((s) => s.slot_id === id);
    function expire() {
      const t = now();
      for (const [id, c] of claims) if (c.kind === 'HOLD' && c.expires <= t) {
        claims.delete(id);
        const th = Object.values(threads).find((x) => x.hold && x.hold.slot_ids[0] === id);
        if (th) { th.lapsed = th.hold; th.hold = null; }
      }
    }
    function state(s, t) {
      const c = claims.get(s.slot_id);
      if (c && c.kind === 'HOLD' && c.expires > t) return ['HELD', c.shipment_id, c.expires];
      if (c && c.kind === 'BOOKING') return ['BOOKED', c.shipment_id];
      if (s.blocked) return ['BLOCKED', null];
      if (T.ms(s.end) <= t) return ['PAST', null];
      return ['FREE', null];
    }
    function thread(driver) {
      if (!threads[driver]) {
        const d = DRIVERS.find((x) => x.driver_id === driver);
        const sh = d.shipments[0].shipment_id;
        threads[driver] = { thread_id: SEED_THREAD[driver] || `WEB-${SID}-${driver}`, driver, shipment_id: sh, state: 'NEW', language: null, options: [], facts: null, hold: null, held: null, lapsed: null, eta: null, clar: 0, turns: 0, seen: {}, earliest: null };
      }
      return threads[driver];
    }
    // the "code" half: feasibility (an imitation of domain/feasibility.py for the four shipments)
    function search(th, earliest) {
      const sh = SHIP[th.shipment_id], t = now();
      const eta = th.eta ? T.mins(at(th.eta)) : T.mins(T.iso(t));
      const from = Math.max(eta, earliest ? T.mins(at(earliest)) : 0, T.mins(T.iso(t)));
      const out = [];
      for (const d of DOCKS) {
        if (d.dock_type !== sh.dock_type || d.max_vehicle_weight_kg < sh.kg) continue;
        for (const s of slots.filter((x) => x.dock_id === d.dock_id)) {
          if (state(s, t)[0] !== 'FREE') continue;
          const st = T.mins(s.start);
          if (st < from) continue;
          const report = Math.max(st - 10, eta + 30);
          if (report > st + 30) continue; // no-show grace, Jaipur 30 min
          out.push({ s, st, report });
        }
      }
      out.sort((a, b) => a.st - b.st || a.s.dock_code.localeCompare(b.s.dock_code));
      const hm = (m) => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
      return out.slice(0, 3).map((o, i) => ({
        option_id: `${th.shipment_id}:${o.s.slot_id}`, shipment_id: th.shipment_id, facility_id: 'FAC-JAI-01',
        dock_id: o.s.dock_id, dock_code: o.s.dock_code, slot_ids: [o.s.slot_id], slot_start: o.s.start,
        report_by: at(hm(o.report)), unload_start: o.s.start, unload_end: at(hm(o.st + sh.unload)),
        verdict: 'FEASIBLE', reasons: [], scarce: false, rank: i + 1,
      }));
    }
    const lines = (w, opts) => opts.map((o, i) => w.line(i + 1, o.dock_code, T.hhmm(o.slot_start), T.hhmm(o.report_by))).join('\n');
    function escalate(th, reason) {
      const sh = SHIP[th.shipment_id], t = now();
      const urgent = sh.temp || reason === 'PERISHABLE_URGENT';
      const after = T.mins(T.iso(t)) >= 18 * 60;
      const id = 'HO-' + hex(12);
      const cur = slot(sh.cur);
      const rec = {
        handoff_id: id, reason, urgency: urgent ? 'URGENT' : 'NORMAL', thread_id: th.thread_id, shipment_id: th.shipment_id, facility_id: 'FAC-JAI-01',
        summary: `${th.shipment_id}: ${sh.product}, ${sh.dock_type} dock, ${sh.kg} kg, priority ${sh.priority}, to ${FAC}. Current appointment: ${cur.dock_code} ${T.hhmm(cur.start)} (CONFIRMED). ` +
          (th.facts && th.facts.eta_time ? `Driver says: ETA ${th.facts.eta_time}${th.facts.delay_reason ? ', cause ' + th.facts.delay_reason.toLowerCase() : ''}. ` : '') + `Escalated because ${REASON_TEXT[reason]}.`,
        facts: { driver_phone: sh.phone, shipment_id: th.shipment_id, driver_id: th.driver, required_dock_type: sh.dock_type, temperature_control_required: sh.temp, load_weight_kg: sh.kg, expected_unload_min: sh.unload, current_status: 'IN_TRANSIT', eta_time: th.facts ? th.facts.eta_time : null, delay_reason: th.facts ? th.facts.delay_reason : null, language: th.language || 'en' },
        options_tried: th.options.map((o) => `${o.dock_code} ${T.hhmm(o.slot_start)}`), needs_approval_options: [],
        recommended_action: reason === 'LLM_FAILURE' ? `Read the chat and reply to the driver yourself. Call the driver on ${sh.phone}.`
          : (sh.temp ? `Cold-chain load (${sh.product}): decide within 30 minutes whether to approve an after-hours unload, divert, or keep the truck refrigerated overnight. ` : '') + `No slot fits today: approve an after-hours unload or rebook tomorrow. Call the driver on ${sh.phone}.`,
        recipient_contact_id: after ? null : CONTACT.contact_id, delivery_status: after ? 'OPS_QUEUE' : 'DELIVERED', created_at: T.iso(t),
      };
      handoffs.unshift(rec);
      th.state = 'ESCALATED'; th.handoff = rec;
      return rec;
    }
    // one driver turn. Everything between the two sleeps is synchronous, so it is atomic, like
    // BEGIN IMMEDIATE: two racing requests are serialised here and exactly one wins.
    // The trace has the exact shape of /api/chat on main (fb84e98, decision D14).
    async function chat(body) {
      if (faults.auth) return [401, { error: 'passcode required' }];
      const th = thread(body.driver_id);
      const key = body.client_msg_id;
      if (th.seen[key]) return th.seen[key]; // idempotent retry: same reply, same trace
      if (faults.cap || turnsUsed >= TURN_CAP) return [429, { detail: 'This demo session has used its message allowance.' }];
      turnsUsed++; th.turns++;
      await sleep(rnd(500, 1100)); // model reads the message
      const t = now(); expire();
      const before = th.state;
      const steps = [];
      let lost = null, outcome = null, facts = null, reply, rc = { result: 'passed', problems: [] };
      // one step = the model picked `tool`; code allowed or refused it and produced `result`
      const step = (tool, result, refusedWhy) => steps.push(refusedWhy
        ? { tool, picked_by: 'model', decided_by: 'code', verdict: 'refused', why: refusedWhy }
        : { tool, picked_by: 'model', decided_by: 'code', verdict: 'ran', result });
      const slotOf = (o) => ({ slot_id: o.slot_ids[0], dock: o.dock_code, start: T.hhmm(o.slot_start) });
      if (faults.llm) {
        const rec = escalate(th, 'LLM_FAILURE');
        outcome = { result: 'ESCALATED', reason_code: rec.reason, urgency: rec.urgency };
        reply = W[th.language || 'en'].llm(CONTACT.name, CONTACT.role);
        rc = { result: 'template', problems: ['model unavailable'] };
      } else {
        const f = extract(body.text, th);
        facts = Object.fromEntries(Object.entries(f).filter(([, v]) => v != null)); // defaults omitted, as on main
        th.language = f.language; th.facts = f;
        if (f.eta_time) th.eta = f.eta_time;
        else if (f.delay_minutes && !th.eta) { const p = DRIVERS.find((d) => d.driver_id === th.driver).shipments[0].planned_eta; th.eta = T.iso(T.ms(p) + f.delay_minutes * 60e3).slice(11, 16); }
        if (f.earliest_wanted) th.earliest = f.earliest_wanted;
        const w = W[th.language];
        const showOptions = (earliest) => {
          const opts = search(th, earliest);
          step('search_options', { options: opts.length, needs_approval: 0 });
          return opts;
        };
        if (th.state === 'NEW') { step('identify_shipment', { status: 'RESOLVED' }); th.state = 'IDENTIFIED'; }
        if (th.state === 'ESCALATED') { step('check_status', { status: 'IN_TRANSIT' }); reply = w.escStatus(CONTACT.name); }
        else if (th.state === 'CONFIRMED' && f.intent !== 'REPORT_DELAY') {
          step('check_status', { status: 'IN_TRANSIT' }); const h = th.held;
          reply = w.status(h.dock_code, T.hhmm(h.slot_start), T.hhmm(h.report_by));
        } else if (f.intent === 'CHOOSE_OPTION' && th.options.length) {
          const o = th.options[f.chosen_option - 1] || th.options[0];
          const sid = o.slot_ids[0];
          const c = claims.get(sid);
          if ((c && c.shipment_id !== th.shipment_id) || state(slot(sid), t)[0] !== 'FREE') {
            step('hold_option', { outcome: 'TAKEN_BY_OTHER' });
            lost = { result: 'TAKEN_BY_OTHER', ...slotOf(o), reason: 'another truck just took it' };
            const opts = showOptions(th.earliest).filter((x) => x.slot_ids[0] !== sid);
            th.options = opts; th.state = 'OPTIONS_SHOWN';
            outcome = { result: 'OPTIONS_SHOWN', options: opts.length };
            reply = w.taken(o.dock_code, T.hhmm(o.slot_start), lines(w, opts));
          } else {
            if (th.hold) claims.delete(th.hold.slot_ids[0]); // a new hold releases the old one
            const exp = t + TTL;
            claims.set(sid, { kind: 'HOLD', shipment_id: th.shipment_id, expires: exp, hold_id: 'HLD-' + hex(12) });
            th.hold = { ...o, expires_at: T.iso(exp) }; th.held = o; th.state = 'HELD';
            step('hold_option', { outcome: 'HELD' });
            outcome = { result: 'HELD', ...slotOf(o), expires_at: T.iso(exp) };
            reply = w.held(o.dock_code, T.hhmm(o.slot_start), T.hhmm(T.iso(exp)));
          }
        } else if (f.intent === 'CONFIRM') {
          if (th.hold) {
            const sid = th.hold.slot_ids[0];
            claims.set(sid, { kind: 'BOOKING', shipment_id: th.shipment_id });
            const sh = SHIP[th.shipment_id];
            if (sh.cur && sh.cur !== sid) claims.delete(sh.cur); // old appointment cancelled in the same transaction
            sh.cur = sid; th.held = th.hold; th.hold = null; th.state = 'CONFIRMED'; th.appointment_id = 'APT-' + hex(12);
            step('confirm_hold', { outcome: 'CONFIRMED' });
            outcome = { result: 'CONFIRMED', ...slotOf(th.held) };
            reply = w.booked(th.held.dock_code, T.hhmm(th.held.report_by), T.hhmm(th.held.slot_start));
          } else if (th.lapsed) {
            const l = th.lapsed; th.lapsed = null; th.state = 'IDENTIFIED'; th.held = null;
            step('confirm_hold', { outcome: 'EXPIRED' });
            lost = { result: 'EXPIRED', ...slotOf(l), reason: 'your hold ran out' };
            reply = w.expired(l.dock_code, T.hhmm(l.slot_start));
          } else { step('confirm_hold', null, `not allowed in ${th.state}`); reply = w.nohold; }
        } else if (f.intent === 'DECLINE' && th.hold) {
          const h = th.hold; claims.delete(h.slot_ids[0]); th.hold = null; th.held = null;
          step('release_hold', { released: true });
          th.options = showOptions(th.earliest); th.state = 'OPTIONS_SHOWN';
          outcome = { result: 'OPTIONS_SHOWN', options: th.options.length };
          reply = w.released(h.dock_code, T.hhmm(h.slot_start), lines(w, th.options));
        } else if (!th.eta && f.intent !== 'ASK_LATER') {
          th.clar++; reply = w.ask; // the model chose to reply (ask), so no tool step
        } else {
          if (f.intent === 'ASK_LATER' && th.options.length) th.earliest = T.iso(T.ms(th.options[0].slot_start) + 2 * 3600e3).slice(11, 16);
          const opts = showOptions(th.earliest);
          if (!opts.length) {
            const rec = escalate(th, SHIP[th.shipment_id].temp ? 'PERISHABLE_URGENT' : 'NO_FEASIBLE_SLOT');
            step('escalate', { reason: rec.reason, to: rec.delivery_status });
            outcome = { result: 'ESCALATED', reason_code: rec.reason, urgency: rec.urgency };
            reply = w.esc(CONTACT.name, CONTACT.role, rec.urgency === 'URGENT');
          } else {
            if (th.hold) { claims.delete(th.hold.slot_ids[0]); th.hold = null; }
            th.options = opts; th.state = 'OPTIONS_SHOWN';
            outcome = { result: 'OPTIONS_SHOWN', options: opts.length };
            reply = w.opts(lines(w, opts));
          }
        }
      }
      if (!outcome) outcome = { result: th.state };
      await sleep(rnd(300, 600)); // model words the reply; replies.check() verifies it
      const trace = { at: T.iso(t), state_before: before, state_after: th.state, facts, steps, outcome, lost, reply_check: rc };
      const res = [200, { thread_id: th.thread_id, reply, state: th.state, turns_left: TURN_CAP - turnsUsed, trace }];
      th.seen[key] = res;
      return res;
    }
    function board() {
      expire();
      const t = now();
      return {
        facility: FACILITY, now: T.iso(t), docks: DOCKS,
        slots: slots.map((s) => {
          const [st, sh, exp] = state(s, t);
          const o = { slot_id: s.slot_id, dock_id: s.dock_id, start: s.start, end: s.end, state: st, shipment_id: sh || null, note: s.note };
          if (st === 'HELD') o.hold_expires_at = T.iso(exp);
          return o;
        }),
        handoffs: handoffs.map((h) => ({ handoff_id: h.handoff_id, shipment_id: h.shipment_id, reason_code: h.reason, urgency: h.urgency, delivery_status: h.delivery_status, created_at: h.created_at })),
      };
    }
    function threadView(id) {
      const th = Object.values(threads).find((x) => x.thread_id === id);
      if (!th) return null;
      return { thread_id: th.thread_id, state: th.state, shipment_id: th.shipment_id, language: th.language || 'en', options_json: th.options, facts_json: { facts: th.facts, candidates: [], held: th.held }, appointment_id: th.appointment_id || null, clarification_count: th.clar, turn_count: th.turns };
    }
    const json = (status, body) => ({ ok: status < 400, status, json: async () => body, headers: { get: () => 'application/json' } });
    async function fetchMock(url, opts = {}) {
      const u = new URL(url, 'http://mock.local');
      const p = u.pathname, m = (opts.method || 'GET').toUpperCase();
      if (faults.down) { await sleep(300); throw new TypeError('Failed to fetch'); }
      await sleep(rnd(30, 110));
      if (faults.auth && p.startsWith('/api/')) return json(401, { error: 'passcode required' });
      if (p === '/api/board') { if (faults.stale) throw new TypeError('Failed to fetch'); return json(200, board()); }
      if (p === '/api/drivers') return json(200, DRIVERS);
      if (p === '/api/integrity') return json(200, INTEGRITY);
      if (p === '/healthz') return json(200, { ok: true, now: T.iso(now()), model: 'anthropic/claude-opus-5.5' });
      if (p.startsWith('/api/thread/')) { const v = threadView(decodeURIComponent(p.slice(12))); return v ? json(200, v) : json(404, { detail: 'unknown thread' }); }
      if (p.startsWith('/api/handoff/')) { const id = p.slice(13); const h = handoffs.find((x) => x.handoff_id === id); return h ? json(200, h) : json(404, { detail: 'unknown handoff' }); }
      if (p === '/api/chat' && m === 'POST') { const [s, b] = await chat(JSON.parse(opts.body)); return json(s, b); }
      if (p === '/api/reset' && m === 'POST') { reset(); return json(200, { ok: true, now: T.iso(now()) }); }
      return json(404, { detail: 'not found' });
    }
    return { fetch: fetchMock, faults, shift, reset, now, setSpeed: (x) => { base = now(); realAt = Date.now(); speed = x; }, get speed() { return speed; } };
  };

  /* ------------------------------------------------------------------ mock harness (docs only) */
  SH.harness = function (opts = {}) {
    if (!window.SH_MOCK) return;
    const el = document.createElement('details');
    el.className = 'mock-harness';
    el.innerHTML = `<summary>MOCK <span>controls · not part of the product</span></summary>
      <p>Clock (the real demo clock only moves with real time):</p>
      <div class="mh-row"><button data-a="t60">+1 min</button><button data-a="t240">+4 min</button></div>
      <p>Simulate a failure (brief §7.5):</p>
      <label><input type="checkbox" data-f="down"> API down</label>
      <label><input type="checkbox" data-f="stale"> board polls fail (stale)</label>
      <label><input type="checkbox" data-f="auth"> 401 passcode expired</label>
      <label><input type="checkbox" data-f="cap"> 429 turn cap reached</label>
      <label><input type="checkbox" data-f="llm"> LLM unavailable</label>
      ${opts.extra || ''}`;
    el.addEventListener('click', (e) => {
      const a = e.target.dataset && e.target.dataset.a;
      if (a && a.startsWith('t')) SH.mock.shift(+a.slice(1));
      if (a && opts.on) opts.on(a);
    });
    el.addEventListener('change', (e) => { const f = e.target.dataset.f; if (f) SH.mock.faults[f] = e.target.checked; if (opts.onfault) opts.onfault(f, e.target.checked); });
    document.body.append(el);
    const css = document.createElement('style');
    css.textContent = `.mock-harness{position:fixed;left:0;top:45%;z-index:9999;max-width:260px;font:12px/1.4 ui-monospace,Menlo,Consolas,monospace;background:#fff;color:#111;border:2px dashed #111;padding:6px 10px;box-shadow:0 2px 8px #0003}
      .mock-harness:not([open]){padding:8px 3px;border-left:0}.mock-harness:not([open]) summary{writing-mode:vertical-rl;transform:rotate(180deg);list-style:none}.mock-harness:not([open]) summary span{display:none}.mock-harness summary::-webkit-details-marker{display:none}
      .mock-harness summary{cursor:pointer;font-weight:700;letter-spacing:.04em}.mock-harness summary span{font-weight:400;opacity:.7;margin-left:4px}
      .mock-harness p{margin:.5em 0 .25em}.mock-harness label{display:block;cursor:pointer}.mock-harness button{font:inherit;margin:2px 4px 2px 0;padding:2px 8px;border:1px solid #111;background:#f2f2f2;color:#111;cursor:pointer}
      .mock-harness[open]{padding-bottom:10px}`;
    document.head.append(css);
  };

  if (window.SH_MOCK) SH.mock = SH.Mock();
})();
