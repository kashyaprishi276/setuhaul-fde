/* SetuHaul Liquid Glass motion (pairs with glass.css). Presentation only: it never changes data, routes,
   ARIA state or what a click does. It adds:
   1. Sliding glass lens on every segmented control (.seg): a glass thumb that springs between options,
      stretching on the way and squashing as it lands (iOS 26 tab bar / segmented control).
   2. Navigation (top tabs and the sidebar): the current-page capsule glides from where it was on the
      previous page, and a glass hover lens follows the pointer from item to item (macOS 26 toolbar).
   3. Press: glass lights up from within at the touch point and gives a small jelly squeeze (spring back).
   4. Specular highlight: the glass rim brightens where the pointer is (desktop, hover only).
   5. Magnification: the tab / sidebar row / button under the pointer swells slightly, like Apple's glass magnifying what is
      under it. (Real SVG refraction was tried and dropped: Chromium-only, and its backdrop-filter path
      mis-paints with opacity and transforms, so it is not reliable enough for a live demo.)
   prefers-reduced-motion: no stretch, no squeeze, no glide (instant moves, fades only).
   Everything is delegated from document, so content re-rendered by the page scripts just works. */
(function () {
  'use strict';
  const doc = document, root = doc.documentElement;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const css = (n) => getComputedStyle(root).getPropertyValue(n).trim();
  const SPRING_GENTLE = () => css('--spring-gentle') || 'cubic-bezier(.2,.8,.2,1)';
  const raf = (fn) => { let q = 0; return (...a) => { if (q) return; q = requestAnimationFrame(() => { q = 0; fn(...a); }); }; };

  /* ---------------------------------------------------------------- lens helper */
  // Moves `lens` (absolutely positioned in `box`) onto `target` with a squash-and-stretch spring.
  function glide(lens, target, box, opts = {}) {
    const bx = box.getBoundingClientRect(), tr = target.getBoundingClientRect();
    // absolute children are placed from the padding edge, so take the border (clientLeft/Top) off
    const x = tr.left - bx.left - box.clientLeft + box.scrollLeft - (opts.pad || 0), y = tr.top - bx.top - box.clientTop + box.scrollTop - (opts.pad || 0) / 2;
    const p = opts.pad || 0;                                   // grow the lens around the target
    const w = tr.width + p * 2, h = tr.height + p;
    const from = lens._at;
    lens.style.width = w + 'px'; lens.style.height = h + 'px';
    lens.style.transform = `translate(${x}px, ${y}px)`;
    lens._at = { x, y, w, h };
    if (!from || opts.instant || reduce.matches || (from.x === x && from.y === y && from.w === w)) return null;
    // stretch along the direction of travel, squash across it; no positional overshoot (it would leave
    // the bar); a small squash on landing springs back. The liquid part lives in the shape.
    const vertical = Math.abs(y - from.y) > Math.abs(x - from.x);
    const dist = vertical ? Math.abs(y - from.y) : Math.abs(x - from.x);
    const size = vertical ? Math.max(h, 1) : Math.max(w, 1);
    const stretch = Math.min(1 + (dist / size) * (vertical ? 0.12 : 0.22), vertical ? 1.35 : 1.4);
    const squash = Math.max(vertical ? 0.94 : 0.84, 2 - stretch);
    const mx = (from.x + x) / 2, my = (from.y + y) / 2, sx0 = from.w / w;
    const midScale = vertical ? `scale(${squash}, ${stretch})` : `scale(${stretch * ((sx0 + 1) / 2)}, ${squash})`;
    const land = vertical ? 'scale(0.985, 1.05)' : 'scale(1.035, 0.95)';
    lens.style.transformOrigin = vertical ? 'center top' : 'left center';
    return lens.animate([
      { transform: `translate(${from.x}px, ${from.y}px) scaleX(${sx0})`, easing: 'cubic-bezier(.3, .0, .2, 1)' },
      { transform: `translate(${mx}px, ${my}px) ${midScale}`, offset: 0.42, easing: 'cubic-bezier(.2, .7, .2, 1)' },
      { transform: `translate(${x}px, ${y}px) ${land}`, offset: 0.78, easing: 'cubic-bezier(.3, 1.6, .5, 1)' },
      { transform: `translate(${x}px, ${y}px)` },
    ], { duration: opts.duration || 650, easing: 'linear' });
  }

  // Hover lenses move often and get interrupted, so they never stretch: they slide smoothly from where
  // they are *right now* (read from the running animation), with width/height eased too, so fast moves
  // between rows never jump, double up or overlap.
  function slide(lens, target, box, opts = {}) {
    const bx = box.getBoundingClientRect(), tr = target.getBoundingClientRect();
    const p = opts.pad || 0;
    const x = tr.left - bx.left - box.clientLeft + box.scrollLeft - p, y = tr.top - bx.top - box.clientTop + box.scrollTop;
    const w = tr.width + p * 2, h = tr.height;
    let from = lens._at;
    if (lens._anim && lens._anim.playState === 'running') {
      const cs = getComputedStyle(lens), t = (cs.translate === 'none' ? '0px 0px' : cs.translate).split(' ').map(parseFloat);
      from = { x: t[0] || 0, y: t[1] || 0, w: parseFloat(cs.width), h: parseFloat(cs.height) };
      lens._anim.cancel();
    }
    // position with the `translate` property, not `transform`: CSS applies translate before `scale`, so the
    // pop-in scale shrinks the lens about its own centre instead of pulling it toward the page corner
    lens._at = { x, y, w, h };
    lens.style.translate = `${x}px ${y}px`; lens.style.width = w + 'px'; lens.style.height = h + 'px';
    if (!from || opts.instant || reduce.matches) { lens._anim = null; return; }
    lens._anim = lens.animate([
      { translate: `${from.x}px ${from.y}px`, width: from.w + 'px', height: from.h + 'px' },
      { translate: `${x}px ${y}px`, width: w + 'px', height: h + 'px' },
    ], { duration: opts.duration || 280, easing: 'cubic-bezier(.22, .9, .25, 1)' });
  }

  // Long jumps (e.g. sidebar row 1 -> row 5) should read as ONE direct move, not a trip past every row
  // in between: the capsule melts away where it was and re-forms at the destination with a soft spring.
  function hop(lens, target, box, opts = {}) {
    const bx = box.getBoundingClientRect(), tr = target.getBoundingClientRect();
    const x = tr.left - bx.left - box.clientLeft + box.scrollLeft, y = tr.top - bx.top - box.clientTop + box.scrollTop;
    const w = tr.width, h = tr.height, from = lens._at;
    lens.style.width = w + 'px'; lens.style.height = h + 'px'; lens.style.transform = `translate(${x}px, ${y}px)`;
    lens._at = { x, y, w, h };
    if (!from || reduce.matches) return null;
    // cross-fade, not one-after-the-other: a ghost of the capsule melts away at the old row while the
    // real capsule forms at the new one, overlapping, so there is never an empty, abrupt moment.
    const at = (p) => `translate(${p.x}px, ${p.y}px)`;
    const ghost = lens.cloneNode(false);
    ghost.classList.add('g-ghost'); ghost.style.cssText = lens.style.cssText;
    Object.assign(ghost.style, { width: from.w + 'px', height: from.h + 'px', transform: at(from), transformOrigin: 'center center' });
    lens.before(ghost);
    ghost.animate([
      { transform: `${at(from)} scale(1)`, opacity: 1 },
      { transform: `${at(from)} scale(0.94, 0.86)`, opacity: 0 },
    ], { duration: 380, easing: 'cubic-bezier(.4, 0, .2, 1)', fill: 'forwards' }).onfinish = () => ghost.remove();
    lens.style.transformOrigin = 'center center';
    return lens.animate([
      { transform: `${at({ x, y })} scale(0.94, 0.86)`, opacity: 0 },
      { transform: `${at({ x, y })} scale(1)`, opacity: 1 },
    ], { duration: opts.duration || 480, delay: 60, easing: SPRING_GENTLE(), fill: 'backwards' });
  }

  /* ---------------------------------------------------------------- 1. segmented controls */
  const SEL_ON = 'button[aria-pressed="true"], button[aria-selected="true"], button.on';
  function syncSeg(seg) {
    if (!seg.isConnected) return;
    let lens = seg.querySelector(':scope > .g-lens');
    const on = seg.querySelector(SEL_ON);
    if (!lens) {
      lens = doc.createElement('span'); lens.className = 'g-lens'; lens.setAttribute('aria-hidden', 'true');
      seg.prepend(lens); seg.classList.add('g-seg');
    }
    if (!on || !seg.offsetWidth) { lens.style.opacity = '0'; lens._at = null; return; }
    const first = !lens._at;
    lens.style.opacity = '1';
    glide(lens, on, seg, { instant: first });
  }
  const syncAllSegs = raf(() => doc.querySelectorAll('.seg').forEach(syncSeg));

  /* ---------------------------------------------------------------- 2. navigation: top tabs + sidebar */
  // One behaviour for both bars: a capsule marks the current page and glides from where it was on the
  // previous page; a glass hover lens follows the pointer from item to item and the item under it swells.
  const NAVS = [
    { name: 'tabs', bar: '.pt-tabs', item: '.pt-tab', cls: 'g-tabs', pad: 0, hoverMs: 300, glideMs: 700 },
    { name: 'side', bar: '.pt-side', item: '.pt-svc, .pt-res', cls: 'g-side', pad: 0, hoverMs: 260, glideMs: 520, hop: true },
  ];
  const NAV_KEY = 'sh-glass-nav';
  let navPrev = null;
  try { navPrev = JSON.parse(sessionStorage.getItem(NAV_KEY) || 'null'); sessionStorage.removeItem(NAV_KEY); } catch (e) { /* private mode */ }
  function saveNavs() {
    const out = {};
    doc.querySelectorAll('.g-nav').forEach((bar) => { const l = bar.querySelector(':scope > .g-nav-lens:not(.g-ghost)'); if (l && l._at) out[bar.dataset.gNav] = l._at; });
    try { sessionStorage.setItem(NAV_KEY, JSON.stringify(out)); } catch (e) { /* private mode */ }
  }
  doc.addEventListener('click', (e) => {
    const a = e.target.closest('a.pt-tab, a.pt-svc, a.pt-res');
    if (a && a.getAttribute('aria-current') !== 'page') saveNavs();
  }, true);

  function initNav(cfg) {
    const bar = doc.querySelector(cfg.bar);
    if (!bar || bar.querySelector(':scope > .g-nav-lens:not(.g-ghost)')) return;
    const items = () => bar.querySelectorAll(cfg.item);
    const current = () => bar.querySelector(`:is(${cfg.item})[aria-current="page"]`);
    const lens = doc.createElement('span'); lens.className = 'g-nav-lens'; lens.setAttribute('aria-hidden', 'true');
    const hover = doc.createElement('span'); hover.className = 'g-nav-hover'; hover.setAttribute('aria-hidden', 'true');
    bar.prepend(hover); bar.prepend(lens); bar.classList.add('g-nav', cfg.cls); bar.dataset.gNav = cfg.name;
    const cur = current();
    if (cur) {
      const prev = navPrev && navPrev[cfg.name];
      if (prev && !reduce.matches) {
        lens._at = prev;
        bar.classList.add('g-moving');
        const r = cur.getBoundingClientRect(), b = bar.getBoundingClientRect();
        const far = Math.abs((r.top - b.top - bar.clientTop + bar.scrollTop) - prev.y) > r.height * 1.5;
        const anim = (cfg.hop && far) ? hop(lens, cur, bar) : glide(lens, cur, bar, { duration: cfg.glideMs });
        const done = () => bar.classList.remove('g-moving');
        if (anim) { anim.onfinish = done; anim.oncancel = done; } else done();
      } else {
        glide(lens, cur, bar, { instant: true });
      }
    } else {
      lens.style.display = 'none';
    }
    const unmag = (keep) => items().forEach((x) => { if (x !== keep) x.classList.remove('g-mag'); });
    bar.addEventListener('pointerover', (e) => {
      const t = e.target.closest(cfg.item);
      if (!t || !bar.contains(t) || !fine.matches) return;
      unmag(t); t.classList.add('g-mag');
      if (t.getAttribute('aria-current') === 'page') { hideHover(); return; }
      const wasOn = hover.classList.contains('on');
      slide(hover, t, bar, { instant: !wasOn, duration: cfg.hoverMs, pad: cfg.pad });
      hover.classList.add('on');
      // pop in with the individual `scale` property, which composes with the glide transform
      if (!wasOn && !reduce.matches) hover.animate([{ scale: '0.9', opacity: 0 }, { scale: '1', opacity: 1 }], { duration: 340, easing: SPRING_GENTLE() });
    });
    function hideHover() {
      if (!hover.classList.contains('on')) return;
      const off = () => { hover.classList.remove('on'); hover._at = null; if (hover._anim) { hover._anim.cancel(); hover._anim = null; } };
      if (reduce.matches) { off(); return; }
      hover.classList.remove('on');                     // so a quick re-enter pops in again
      hover.style.opacity = '1';
      hover.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, easing: 'ease-out' }).onfinish = () => { hover.style.opacity = ''; off(); };
    }
    bar.addEventListener('pointerleave', () => { unmag(null); hideHover(); });
    new ResizeObserver(raf(() => { const c = current(); if (c) glide(lens, c, bar, { instant: true }); })).observe(bar);
  }
  const initNavs = () => NAVS.forEach(initNav);

  /* ---------------------------------------------------------------- 2b. segmented controls: the tabs' hover lens */
  // Inside a segmented control the options are transparent, like the tabs, so they get the same glass
  // hover lens sliding behind them. Standalone buttons get no extra layer: they swell smoothly (CSS).
  doc.addEventListener('pointerover', (e) => {
    if (!fine.matches || e.pointerType !== 'mouse') return;
    const seg = e.target.closest && e.target.closest('.seg.g-seg');
    if (!seg) return;
    let hv = seg.querySelector(':scope > .g-seg-hover');
    if (!hv) {
      hv = doc.createElement('span'); hv.className = 'g-seg-hover'; hv.setAttribute('aria-hidden', 'true');
      seg.prepend(hv);
      seg.addEventListener('pointerleave', () => segHide(hv));
    }
    const b = e.target.closest('button');
    if (!b || b.disabled || b.matches(SEL_ON)) { segHide(hv); return; }
    const wasOn = hv.classList.contains('on');
    slide(hv, b, seg, { instant: !wasOn, duration: 260 });
    if (!wasOn) {
      hv.classList.add('on');
      if (!reduce.matches) { if (hv._pop) hv._pop.cancel(); hv._pop = hv.animate([{ scale: '0.9', opacity: 0 }, { scale: '1', opacity: 1 }], { duration: 320, easing: SPRING_GENTLE() }); }
    }
  }, { passive: true });
  function segHide(hv) {
    if (!hv.classList.contains('on')) return;
    hv.classList.remove('on');
    if (reduce.matches) { hv._at = null; return; }
    if (hv._pop) hv._pop.cancel();
    hv._pop = hv.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, easing: 'ease-out' });
    hv._pop.onfinish = () => { if (!hv.classList.contains('on')) hv._at = null; };
  }

  /* ---------------------------------------------------------------- 3. press: light from within + jelly */
  const PRESS = '.btn, .pt-tab, .pt-svc, .pt-res, .seg button, .aw-fab, .pt-chip, .pt-menu, .aw-human, .sc, .fm-go, .wd-phone button, .pt-pop button, .pt-pop a, .overlay a.go';
  let pressed = null;
  doc.addEventListener('pointerdown', (e) => {
    const el = e.target.closest(PRESS);
    if (!el || el.disabled) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty('--px', (e.clientX - r.left) + 'px');
    el.style.setProperty('--py', (e.clientY - r.top) + 'px');
    el.classList.add('g-press');
    pressed = el;
  }, { passive: true });
  const release = () => { if (pressed) { pressed.classList.remove('g-press'); pressed = null; } };
  ['pointerup', 'pointercancel', 'dragstart'].forEach((t) => doc.addEventListener(t, release, { passive: true }));
  window.addEventListener('blur', release);

  /* ---------------------------------------------------------------- 4. specular highlight follows the pointer */
  const SHINE = '.card, .panel, .kpi, .sc, .dg, .btn:not(.primary):not(.ghost), .pt-chip, .aw, .pt-pop, .fm, .seg';
  let hot = null;
  const onMove = raf((e) => {
    const el = e.target.closest && e.target.closest(SHINE);
    if (el !== hot) { if (hot) hot.classList.remove('g-hot'); hot = el; if (hot) hot.classList.add('g-hot'); }
    if (!hot) return;
    const r = hot.getBoundingClientRect();
    hot.style.setProperty('--hx', ((e.clientX - r.left) / r.width * 100).toFixed(1) + '%');
    hot.style.setProperty('--hy', ((e.clientY - r.top) / r.height * 100).toFixed(1) + '%');
  });
  doc.addEventListener('pointermove', (e) => { if (fine.matches && e.pointerType === 'mouse') onMove(e); }, { passive: true });
  doc.addEventListener('pointerleave', () => { if (hot) { hot.classList.remove('g-hot'); hot = null; } });

  /* ---------------------------------------------------------------- wiring */
  function boot() {
    root.classList.add('g-motion');
    initNavs();
    syncAllSegs();
    new MutationObserver((muts) => {
      let segs = false, tabs = false;
      for (const m of muts) {
        if (m.type === 'attributes' || m.type === 'childList') segs = true;
        if (m.type === 'childList' && doc.querySelectorAll('.g-nav-lens').length < NAVS.length) tabs = true;
      }
      if (tabs) initNavs();
      if (segs) syncAllSegs();
    }).observe(doc.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-pressed', 'aria-selected', 'class', 'hidden'] });
    window.addEventListener('resize', raf(() => { doc.querySelectorAll('.seg > .g-lens').forEach((l) => { l._at = null; }); syncAllSegs(); }));
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(() => { doc.querySelectorAll('.seg > .g-lens').forEach((l) => { l._at = null; }); syncAllSegs(); });
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', boot); else boot();
})();
