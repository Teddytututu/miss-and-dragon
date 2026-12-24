/* Small movements of the notebook: unfolding, themes, stickers you can drag, night. */
(() => {
  if (!window.matchMedia || matchMedia('(prefers-reduced-motion: reduce)').matches) return;


  // Unfold: grow from the closed height. Only a real click animates; states restored by a refresh do not.
  document.addEventListener('click', event => {
    const summary = event.target.closest?.('summary');
    const box = summary?.parentElement;
    if (!box || box.tagName !== 'DETAILS' || box.open || summary.closest('#msgs, dialog') || box.classList.contains('task-list')) return;
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const closed = box.getBoundingClientRect().height;
    setTimeout(() => {
      if (!box.open || !box.isConnected) return;
      const open = box.getBoundingClientRect().height;
      if (open - closed < 4 || open - closed > 420) return;
      box.animate([{height: closed + 'px', overflow: 'clip'}, {height: open + 'px', overflow: 'clip'}],
        {duration: Math.min(420, 180 + (open - closed) * 0.25), easing: 'cubic-bezier(.22,1,.36,1)'});
      [...box.children].filter(c => c !== summary).forEach(c => c.animate([{opacity: 0, translate: '0 -6px'}, {opacity: 1, translate: '0 0'}],
        {duration: 300, delay: 40, easing: 'cubic-bezier(.22,1,.36,1)', fill: 'backwards'}));
    }, 0);
  }, true);

  // Theme change: cross-fade the whole page.
  let themeRequest = 0;
  const wrapTheme = () => document.querySelectorAll('.theme-switch button').forEach(b => {
    if (b.dataset.moWrapped || typeof b.onclick !== 'function') return;
    const original = b.onclick; b.dataset.moWrapped = '1';
    b.onclick = event => {
      const request = ++themeRequest;
      const apply = () => { if(request === themeRequest) original.call(b, event); };
      if (!document.startViewTransition) return apply();
      document.startViewTransition(apply);
      // A skipped transition must still change the theme.
      setTimeout(() => { if (request === themeRequest && !document.documentElement.classList.contains('theme-' + b.dataset.t)) apply(); }, 600);
    };
  });
  wrapTheme();

  // A task whose state changed between two refreshes gets a stroke of highlighter.
  const body = document.getElementById('task-body');
  if (body) {
    let last = null;
    const snapshot = () => {
      const now = new Map();
      body.querySelectorAll('.task').forEach(task => {
        const name = task.querySelector('.n')?.textContent.trim(); if (!name) return;
        now.set(name, (task.querySelector('.task-labels')?.textContent || '') + '|' + (task.querySelector('.eta,.task-eta,.tt-bar')?.textContent || ''));
      });
      if (last) body.querySelectorAll('.task').forEach(task => {
        const name = task.querySelector('.n')?.textContent.trim();
        if (name && last.has(name) && last.get(name) !== now.get(name)) {
          task.classList.remove('mo-changed'); void task.offsetWidth; task.classList.add('mo-changed');
          setTimeout(() => task.classList.remove('mo-changed'), 1700);
        }
      });
      last = now;
    };
    let pending = 0;
    new MutationObserver(() => { cancelAnimationFrame(pending); pending = requestAnimationFrame(snapshot); }).observe(body, {childList: true, subtree: true});
    snapshot();
  }
})();

(() => {
  const first = (...roles) => roles.find(BoardIdentity.here).toLowerCase();      // Whoever is not on this board has no picture here.
  const LIB = Object.fromEntries(['gpt', 'owner', 'claude', 'gemini'].map(role => [role,
    ['happy', 'wave', 'thinking', 'focused', 'shy', 'smug', 'sleepy', 'calm'].map(mood => '/sticker/' + role + '-' + mood + '.webp')]));
  const SLOTS = [['#lines.card', first('GPT', 'Gemini', 'Claude')], ['#task-body.card', 'owner'], ['#file-body', first('Claude', 'Gemini', 'GPT')]];
  const day = Math.floor(Date.now() / 86400000);
  const index = SLOTS.map(([, role], k) => (day * 7 + k * 6) % LIB[role].length);
  const still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const put = (k, fade) => {
    const [sel, role] = SLOTS[k], el = document.querySelector(sel);
    if (!el) return;
    const url = 'url(' + LIB[role][index[k] % LIB[role].length] + ')';
    if (el.style.getPropertyValue('--slot-img') === url) return;
    if (!fade) { el.style.setProperty('--slot-img', url); return; }
    el.classList.add('slot-swap');
    setTimeout(() => { el.style.setProperty('--slot-img', url); el.classList.remove('slot-swap'); }, 260);
  };
  const ensure = () => SLOTS.forEach((_, k) => put(k, false));  // put it back after a card is rebuilt
  ensure();
  // These hosts survive content refreshes; repair only when a host is replaced.
  const slotSelector = SLOTS.map(([selector]) => selector).join(',');
  new MutationObserver(records => {
    if (records.some(record => [...record.addedNodes].some(n => n.nodeType === 1 && (n.matches(slotSelector) || n.querySelector(slotSelector))))) ensure();
  }).observe(document.querySelector('main') || document.body, {childList:true, subtree:true});
  document.addEventListener('visibilitychange', () => { if (!document.hidden) ensure(); });
  if (!still) setInterval(() => {
    if (document.hidden) return;
    SLOTS.forEach((_, k) => setTimeout(() => { if (!document.hidden) { index[k] += 1; put(k, true); } }, k * 1300));  // staggered
  }, 40000);
})();

(() => {
  const SPOTS = [['#todo #todo-list.card', '::after', 'fish'], ['.hero', '::before', 'hero'], ['#lines.card', '::after', 'lines'], ['#task-body.card', '::after', 'task'], ['#file-body', '::after', 'files']];
  const px = v => parseFloat(v) || 0;
  const geom = (host, pseudo) => {
    const cs = getComputedStyle(host, pseudo);
    if (cs.content === 'none' || cs.display === 'none') return null;
    const w = px(cs.width), h = px(cs.height), W = host.clientWidth;
    const x = cs.left !== 'auto' ? px(cs.left) + px(cs.marginLeft) : W - px(cs.right) - w;
    return {x, y: px(cs.top) + px(cs.marginTop), w, h, W, cs};
  };
  const bounds = g => {
    const lo = Math.min(8, Math.max(0, (g.W - g.w) / 2)) - g.x;
    return [lo, Math.max(lo, g.W - g.w - 8 - g.x)];
  };
  const copyLook = (inner, cs) => {
    for (const k of ['backgroundImage', 'backgroundSize', 'backgroundPosition', 'backgroundRepeat', 'transformOrigin', 'animationName', 'animationDuration', 'animationTimingFunction', 'animationIterationCount', 'animationDelay', 'zIndex'])
      if (inner.style[k] !== cs[k]) inner.style[k] = cs[k];
  };
  const spots = [];
  let t = 0; const later = () => { clearTimeout(t); if (!document.hidden) t = setTimeout(setup, 30); };
  const setup = () => {
    if (document.hidden) return;
    const pink = document.documentElement.classList.contains('theme-pink');
    for (const [sel, pseudo, key] of SPOTS) {
      const host = document.querySelector(sel);
      let sp = spots.find(s => s.key === key);
      if (sp && (!pink || sp.host !== host)) { sp.observer.disconnect(); sp.resize.disconnect(); sp.el.remove(); sp.host && sp.host.classList.remove('mo-real-' + (pseudo === '::after' ? 'a' : 'b')); spots.splice(spots.indexOf(sp), 1); sp = null; }
      if (!pink || !host) continue;
      const cls = 'mo-real-' + (pseudo === '::after' ? 'a' : 'b');
      const g = geom(host, pseudo);
      if (!g || g.w < 20) continue;
      if (!sp) {
        const el = document.createElement('div'), inner = document.createElement('div');
        el.className = 'mo-stk'; el.title = '拖着左右挪 · 双击回原位'; el.setAttribute('aria-hidden', 'true'); inner.className = 'mo-stk-in'; el.append(inner);
        if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
        host.append(el);
        sp = {key, host, el, inner, cur: 0, dragging: false}; spots.push(sp);
        sp.observer = new MutationObserver(records => {
          if (el.parentElement !== host || !host.classList.contains(cls) || records.some(record => record.type === 'attributes')) later();
        });
        sp.observer.observe(host, {childList:true, attributes:true, attributeFilter:['class','style']});
        sp.resize = new ResizeObserver(later); sp.resize.observe(host);
        let saved = 0; try { saved = +localStorage.getItem('mo-drag-' + key) || 0; } catch (_) {}
        sp.cur = saved;
        let start = 0, base = 0, lastX = 0, raf = 0, tilt = 0, pointer = null, lim = [0, 0];
        const band = v => v < lim[0] ? lim[0] - Math.sqrt(lim[0] - v) * 4 : v > lim[1] ? lim[1] + Math.sqrt(v - lim[1]) * 4 : v;
        const paint = () => { raf = 0; el.style.transform = `translate3d(${sp.cur}px,0,0) rotate(${tilt}deg)`; };
        el.addEventListener('pointerdown', e => {
          if (e.button || sp.dragging) return; e.preventDefault(); pointer = e.pointerId; el.setPointerCapture(pointer);
          sp.dragging = true; start = lastX = e.clientX; base = sp.cur; lim = bounds(sp.g);
          el.classList.add('mo-grab');
        });
        el.addEventListener('pointermove', e => {
          if (!sp.dragging || e.pointerId !== pointer) return;
          sp.cur = band(base + e.clientX - start);
          tilt = Math.max(-8, Math.min(8, (e.clientX - lastX) * 1.5)); lastX = e.clientX;
          if (!raf) raf = requestAnimationFrame(paint);
        });
        const end = e => {
          if (!sp.dragging || e.pointerId !== pointer) return;
          sp.dragging = false; cancelAnimationFrame(raf); raf = 0;
          if (el.hasPointerCapture(pointer)) el.releasePointerCapture(pointer);
          pointer = null; el.classList.remove('mo-grab');
          sp.cur = Math.max(lim[0], Math.min(lim[1], sp.cur)); tilt = 0; paint();
          try { localStorage.setItem('mo-drag-' + key, String(Math.round(sp.cur))); } catch (_) {}
          later();
        };
        el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end); el.addEventListener('lostpointercapture', end);
        el.addEventListener('dblclick', () => { sp.cur = 0; tilt = 0; paint(); try { localStorage.removeItem('mo-drag-' + key); } catch (_) {} });
      }
      if (sp.el.parentElement !== host) host.append(sp.el);  // restore the layer after a card is redrawn
      if (sp.dragging) continue;
      sp.g = g;
      const [lo, hi] = bounds(g);
      sp.cur = Math.max(lo, Math.min(hi, sp.cur));
      for (const [name, value] of Object.entries({left:g.x+'px', top:g.y+'px', width:g.w+'px', height:g.h+'px', transform:`translate3d(${sp.cur}px,0,0)`})) if (sp.el.style[name] !== value) sp.el.style[name] = value;
      copyLook(sp.inner, g.cs);
      if (!host.classList.contains(cls)) host.classList.add(cls);  // the hidden pseudo-element keeps its measurable geometry
    }
  };

  // No periodic layout reads: size, theme, mood, replacement and visibility are
  // the only inputs that can change sticker geometry or artwork.
  addEventListener('resize', later); setTimeout(setup, 800);
  new MutationObserver(later).observe(document.documentElement, {attributes:true, attributeFilter:['class']});
  const hostSelector = SPOTS.map(([selector]) => selector).join(',');
  new MutationObserver(records => {
    if (records.some(record => [...record.addedNodes, ...record.removedNodes].some(n => n.nodeType === 1 && (n.matches(hostSelector) || n.querySelector(hostSelector))))) later();
  }).observe(document.querySelector('main') || document.body, {childList:true, subtree:true});
  document.addEventListener('visibilitychange', () => { if (!document.hidden) later(); });
  document.fonts?.ready.then(later);
})();

(() => {
  document.addEventListener('pointerdown', e => {
    const b = e.target.closest && e.target.closest('.room-submit');
    if (!b || b.disabled || !document.documentElement.classList.contains('theme-pink')) return;
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2.2, dot = document.createElement('span');
    dot.className = 'jb-ink';
    dot.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
    b.appendChild(dot); setTimeout(() => dot.remove(), 520);
  }, true);
})();

(() => {
  const still = () => window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const ease = 'cubic-bezier(.2,.8,.2,1)';
  let pt = null;  // where the last press happened
  const far = (x, y, w, h) => Math.ceil(Math.max(Math.hypot(x, y), Math.hypot(w - x, y), Math.hypot(x, h - y), Math.hypot(w - x, h - y))) + 8;

  // Drawer: it opens from the point that was pressed and shrinks back to it.
  const aimDrawer = (x, y) => {
    const d = document.getElementById('drawer');
    if (!d || d.classList.contains('on')) return;
    const r = d.getBoundingClientRect();
    const ox = x - r.left, oy = y - r.top;
    d.style.setProperty('--v2-ox', ox + 'px'); d.style.setProperty('--v2-oy', oy + 'px');
    d.style.setProperty('--v2-or', far(x, y, innerWidth, innerHeight) + Math.max(0, r.left - x) + 'px');
  };
  document.addEventListener('pointerdown', e => { pt = {x: e.clientX, y: e.clientY, t: Date.now()}; aimDrawer(e.clientX, e.clientY); }, true);
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const a = document.activeElement; if (!a || a === document.body) return;
    const r = a.getBoundingClientRect(); pt = {x: r.left + r.width / 2, y: r.top + r.height / 2, t: Date.now()}; aimDrawer(pt.x, pt.y);
  }, true);

  // Dialogs and the full-page tree grow from the same point.
  const grow = el => {
    if (!el || still() || !pt || Date.now() - pt.t > 1500 || !el.animate) return;
    const r = el.getBoundingClientRect(); if (!r.width) return;
    const x = pt.x - r.left, y = pt.y - r.top, R = far(x, y, r.width, r.height) + Math.max(0, -x, -y, x - r.width, y - r.height);
    el.animate([{clipPath: `circle(0px at ${x}px ${y}px)`}, {clipPath: `circle(${R}px at ${x}px ${y}px)`}], {duration: 520, easing: ease});
  };
  const show = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () { const out = show.apply(this, arguments); grow(this); return out; };
  let wasFull = false;
  new MutationObserver(() => {
    const full = document.body.classList.contains('tree-full');
    if (full && !wasFull) grow(document.getElementById('tree'));
    wasFull = full;
  }).observe(document.body, {attributes: true, attributeFilter: ['class']});

  // Running light: every ring follows the document clock, so rebuilt cards continue where they were.
  const lit = new WeakSet();
  const clock = el => el.style.setProperty('--v2-at', `-${Math.round(document.timeline.currentTime)}ms`);
  // Pause what is out of sight and set its clock again when it returns.
  const seen = new IntersectionObserver(rows => {
    for (const {target: el, isIntersecting: on} of rows) { if (on && el.classList.contains('mo-off')) clock(el); el.classList.toggle('mo-off', !on); }
  }, {rootMargin: '200px'});
  for (const el of document.querySelectorAll('#hero, #todo')) seen.observe(el);
  const beams = () => {
    for (const el of document.querySelectorAll('#decide .gpu-card:not(.idle), #tasks #task-body .task:has(.chip.task-run) > .task-summary')) {
      if (lit.has(el)) continue; lit.add(el);
      const ring = document.createElement('span');
      ring.className = 'v2-ring'; ring.setAttribute('aria-hidden', 'true'); ring.append(document.createElement('i')); el.prepend(ring);
      clock(el); seen.observe(el);
    }
  };

  // Let the top section know whether it holds decisions, open or just taken.
  const bento = () => {
    const sec = document.getElementById('decide'); if (!sec) return;
    sec.classList.add('v2-bento');
    sec.classList.toggle('v2-has-dec', !!sec.querySelector('#decide-body > *'));
  };

  // Night switch, remembered; day by default, or stored "auto" follows the computer.
  const nightKey = 'boardNight';
  const sys = window.matchMedia ? matchMedia('(prefers-color-scheme: dark)') : null;
  const SUN_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.3M12 19.2v2.3M4.93 4.93l1.63 1.63M17.44 17.44l1.63 1.63M2.5 12h2.3M19.2 12h2.3M4.93 19.07l1.63-1.63M17.44 6.56l1.63-1.63"/></svg>';
  const MOON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.4 14.2A8.5 8.5 0 0 1 9.8 3.6a8.5 8.5 0 1 0 10.6 10.6Z"/><path d="M17.5 4.5v2M16.5 5.5h2" stroke-width="1.6"/></svg>';
  const applyNight = () => {
    let v = ''; try { v = localStorage.getItem(nightKey) || ''; } catch (_) {}
    const on = v === 'on' || (v === 'auto' && !!(sys && sys.matches));
    document.documentElement.classList.toggle('night', on);
    const b = document.querySelector('.v2-night');
    if (b) { b.innerHTML = (on ? SUN_SVG : MOON_SVG)+'<span>'+(on ? '白天' : '夜间')+'</span>'; b.setAttribute('aria-pressed', String(on)); b.title = on ? '夜间手账：开（点一下换回白天）' : '夜间手账：关（点一下换成夜间）'; b.setAttribute('aria-label', b.title); }
  };
  const nightButton = () => {
    const sw = document.querySelector('.theme-switch'); if (!sw || document.querySelector('.v2-night')) return;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'v2-night';
    b.onclick = () => { const on = !document.documentElement.classList.contains('night'); try { localStorage.setItem(nightKey, on ? 'on' : 'off'); } catch (_) {} applyNight(); dispatchEvent(new Event('themechange')); };
    const tools = document.getElementById('nav-tools');
    if (tools) tools.prepend(b); else sw.after(b); applyNight();
  };
  if (sys && sys.addEventListener) sys.addEventListener('change', applyNight);

  let queued = false;
  const tick = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; bento(); beams(); nightButton(); }); };
  addEventListener('overview', tick);
  const watch = () => { for (const id of ['decide', 'tasks', 'nav']) { const el = document.getElementById(id); if (el && !el.dataset.v2w) { el.dataset.v2w = '1'; new MutationObserver(tick).observe(el, {childList: true, subtree: true, characterData: true}); } } };
  const boot = () => { watch(); tick(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
  setTimeout(boot, 1500);
})();
