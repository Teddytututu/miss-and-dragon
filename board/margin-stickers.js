/* Drawings in the empty margin right of the page: one lane of groups, each a character or a scene held by a strip of
   tape with two small things beside it. Only on a wide page in the pink notebook, and only while the room is closed. */
(() => {
  const SIZE = {"item-balloon":[44,44],"item-bow":[52,52],"item-cake":[52,50],"item-camera":[48,32],"item-clip":[36,33],"item-cloud":[48,32],"item-clover":[36,36],"item-coffee":[48,44],"item-envelope":[52,48],"item-flag":[56,18],"item-flowers":[64,64],"item-heart":[36,36],"item-magnifier":[44,40],"item-moon":[40,36],"item-notebook":[60,55],"item-pencil":[56,38],"item-stamp":[44,42],"item-star":[32,32],"item-tube":[42,43],"item-washi":[72,24],"solo-coffee":[118,118],"solo-gpu":[124,114],"solo-journal":[132,120],"solo-reading":[120,118],"solo-sleeping":[112,102],"solo-wave":[108,108],"solo-gemini-gpu":[122,122],"solo-gemini-coffee":[120,120],"solo-gemini-journal":[124,124],"solo-gemini-wave":[118,118]};
  const COL = {pink: '#F3A6C4', yellow: '#F7DFAD', mint: '#96D7B9', lilac: '#C8AFF0'};
  const SOLOS = ['solo-gemini-gpu', 'solo-reading', 'solo-gemini-coffee', 'solo-coffee', 'solo-gemini-journal', 'solo-sleeping', 'solo-gemini-wave', 'solo-wave', 'solo-journal', 'solo-gpu'];
  const SCENES = ["scene-trio-research", "scene-tea", "scene-trio-celebrate", "scene-nap-stack", "scene-laptop", "scene-sticky-notes", "scene-kite", "scene-umbrella", "scene-pillow-fight", "scene-cake", "scene-reading-together-v2", "scene-cooking", "scene-birthday", "scene-stargazing-v2", "scene-gardening", "scene-gaming-v2", "scene-laundry-v2", "scene-snowcat", "scene-music", "scene-painting"];
  Object.assign(SIZE, {"scene-trio-research":[220,165],"scene-trio-celebrate":[220,165],"scene-tea":[220,147],"scene-nap-stack":[220,165],"scene-laptop":[220,165],"scene-sticky-notes":[220,165],"scene-kite":[220,165],"scene-umbrella":[197,180],"scene-pillow-fight":[220,147],"scene-cake":[220,147],"scene-reading-together-v2":[180,180],"scene-cooking":[220,147],"scene-birthday":[220,147],"scene-stargazing-v2":[220,100],"scene-gardening":[220,147],"scene-gaming-v2":[180,180],"scene-laundry-v2":[120,180],"scene-snowcat":[220,147],"scene-music":[220,147],"scene-painting":[220,147]});
  // Who is in which drawing beside the owner. One with somebody who is not on this board is left out.
  const CAST = {Claude: 'coffee journal birthday cake cooking gaming-v2 gardening kite laptop nap-stack pillow-fight reading-together-v2 sticky-notes tea trio-celebrate trio-research umbrella',
    GPT: 'gpu wave birthday gardening laptop laundry-v2 music nap-stack pillow-fight snowcat stargazing-v2 tea umbrella',
    Gemini: 'gemini-coffee gemini-gpu gemini-journal gemini-wave kite music nap-stack painting snowcat stargazing-v2 tea trio-celebrate trio-research'};
  const away = new Set(Object.keys(CAST).filter(id => !BoardIdentity.here(id)).flatMap(id => CAST[id].split(' ')));
  const present = names => names.filter(name => !away.has(name.replace(/^(solo|scene)-/, '')));
  // A group is one drawing, a strip of tape over its corner and two small things. Groups never overlap.
  const ITEMS = Object.keys(SIZE).filter(n => n.startsWith('item-') && n !== 'item-washi');
  const TAPES = ['pink', 'yellow', 'mint', 'lilac'];
  let wall = null, last = '';
  const css = (e, o) => Object.assign(e.style, o);
  const rng = seed => () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const zig = 'polygon(0 0,4% 18%,0 36%,4% 54%,0 72%,4% 88%,0 100%,100% 100%,96% 84%,100% 66%,96% 48%,100% 30%,96% 14%,100% 0)';
  function bbox(w, h, rot) { const a = Math.abs(rot) * Math.PI / 180; return [w * Math.cos(a) + h * Math.sin(a), h * Math.cos(a) + w * Math.sin(a)]; }
  function put(parent, name, cx, cy, w, h, rot, z) {
    const e = document.createElement('div'), img = document.createElement('img');
    img.src = '/margin-img/' + name + '.webp'; img.alt = ''; img.decoding = 'async'; img.loading = 'lazy';
    css(img, {width: '100%', height: '100%', display: 'block'}); e.append(img);
    css(e, {position: 'absolute', left: (cx - w / 2) + 'px', top: (cy - h / 2) + 'px', width: w + 'px', height: h + 'px', rotate: rot + 'deg', zIndex: z,
            filter: 'drop-shadow(0 1px 1.5px rgba(118,85,98,.2))'});
    parent.append(e);
  }
  function tape(parent, cx, cy, w, h, rot, color) {
    const e = document.createElement('div'), c = COL[color];
    css(e, {position: 'absolute', left: (cx - w / 2) + 'px', top: (cy - h / 2) + 'px', width: w + 'px', height: h + 'px', rotate: rot + 'deg', zIndex: 4,
            background: `repeating-linear-gradient(90deg,${c} 0 6px,color-mix(in srgb,${c} 70%,#fff) 6px 12px)`, opacity: .8, clipPath: zig});
    parent.append(e);
  }
  function lane(parent, x0, LW, height, seed, queue, limit, gap, offset = 0) {
    // limit: groups in this lane, so nothing repeats on one page. gap: the average free paper between them.
    const r = rng(seed); let y = 10 + r() * 40 + offset, side = seed % 2, count = 0;
    const dry = !parent; const put_ = dry ? () => {} : put, tape_ = dry ? () => {} : tape;
    while (count < limit) {
      const name = queue.char(), isScene = name.startsWith('scene-');
      const [sw, sh] = SIZE[name], maxW = Math.min(LW - 14, isScene ? 230 : 150);
      const w = maxW * (isScene ? 0.92 + r() * 0.08 : 0.72 + r() * 0.12), h = w * sh / sw;
      const rot = (side ? 1 : -1) * (2 + r() * 4), [bw, bh] = bbox(w, h, rot);
      const room = Math.max(0, LW - bw - 8);
      const cx = x0 + 4 + bw / 2 + (side ? room * (0.55 + r() * 0.45) : room * r() * 0.45), cy = y + bh / 2 + 6;
      let bottom = y + bh + 6;
      if (bottom + 40 > height) break;
      put_(parent, name, cx, cy, w, h, rot, 2);
      const tx = cx + (side ? 1 : -1) * w * 0.32, ty = cy - h / 2 + 4;
      tape_(parent, tx, ty, Math.min(52, w * 0.45), 15, (side ? 1 : -1) * (28 + r() * 14), TAPES[queue.n % 4]);
      // One small thing at the inner lower corner, one below on the other side.
      const s1 = Math.min(44, LW * 0.36), n1 = queue.item(), [a1, b1] = SIZE[n1], w1 = s1 * a1 / Math.max(a1, b1), h1 = s1 * b1 / Math.max(a1, b1);
      const ix = side ? Math.max(x0 + 4 + w1 / 2, cx - bw / 2 + w1 * 0.2) : Math.min(x0 + LW - 4 - w1 / 2, cx + bw / 2 - w1 * 0.2);
      put_(parent, n1, ix, y + bh - h1 * 0.15, w1, h1, (r() - .5) * 30, 3);
      const n2 = queue.item(), [a2, b2] = SIZE[n2], s2 = s1 * (0.7 + r() * 0.25), w2 = s2 * a2 / Math.max(a2, b2), h2 = s2 * b2 / Math.max(a2, b2);
      const jx = side ? Math.min(x0 + LW - 4 - w2 / 2, cx + bw * 0.25) : Math.max(x0 + 4 + w2 / 2, cx - bw * 0.25);
      put_(parent, n2, jx, y + bh + h2 / 2 + 8, w2, h2, (r() - .5) * 36, 3);
      bottom = Math.max(bottom, y + bh + h2 + 10, y + bh + h1 * 0.4);
      const next = bottom + gap * (0.6 + r() * 0.8);
      const room2 = next - bottom - 16, nFill = room2 > 150 ? 3 : room2 > 90 ? 2 : room2 > 45 ? 1 : 0;
      for (let f = 0; f < nFill; f++) {
        const nm = queue.item(), [fa, fb] = SIZE[nm], fs = Math.min(34, LW * 0.3) * (0.6 + r() * 0.4);
        const fw = fs * fa / Math.max(fa, fb), fh = fs * fb / Math.max(fa, fb);
        const fy = bottom + 8 + (room2 - fh) * (f + 0.2 + r() * 0.6) / nFill + fh / 2;
        const fx = x0 + 4 + fw / 2 + (LW - 8 - fw) * ((f % 2 ? 0.55 : 0.05) + r() * 0.4);
        put_(parent, nm, fx, fy, fw, fh, (r() - .5) * 40, 3);
      }
      y = next; side = 1 - side; queue.n++; count++;
    }
    return {count, used: y};
  }
  function build() {
    if (document.hidden) return;
    const html = document.documentElement, msgs = document.getElementById('msgs'), main = document.querySelector('main');
    const tab = document.querySelector('.dock-tab');
    const on = html.classList.contains('theme-pink') && innerWidth > 1100 && msgs && msgs.classList.contains('collapsed') && main;
    let left = 0, W = 0;
    if (on) {
      const r = main.getBoundingClientRect(), right = tab && !tab.hidden ? tab.getBoundingClientRect().left : innerWidth;
      left = r.right + scrollX + 6; W = Math.floor(right - r.right - 12);
    }
    const H = on && W >= 80 ? document.documentElement.scrollHeight : 0;
    const key = on && W >= 80 ? [left, W, Math.round(H / 300)].join() : 'off';
    if (key === last) return;
    last = key;
    if (wall) { wall.remove(); wall = null; }
    if (key === 'off') return;
    wall = document.createElement('div'); wall.id = 'margin-wall'; wall.setAttribute('aria-hidden', 'true');
    const top = 260, height = H - top - 60;
    css(wall, {position: 'absolute', left: left + 'px', top: top + 'px', width: W + 'px', height: height + 'px', overflow: 'hidden', pointerEvents: 'none', zIndex: 0});
    // Scenes and single characters take turns. All lanes share one queue, so they do not repeat each other either.
    const scenes = present(SCENES), solos = present(SOLOS), few = scenes.length < 9, chars = [];
    scenes.forEach((name, i) => { chars.push(name); if (few || i % 3 === 2) chars.push(...solos.splice(0, 1)); });
    if (few) chars.push(...solos);
    const queue = {n: 0, ci: 0, ii: 0, char() { return chars[this.ci++ % chars.length]; }, item() { return ITEMS[this.ii++ % ITEMS.length]; }};
    const lanes = Math.max(1, Math.floor(W / 220)), LW = W / lanes, per = Math.ceil(chars.length / lanes);
    for (let L = 0; L < lanes; L++) {
      // The first pass only measures the groups; the height left over becomes the space between them.
      const probe = {n: queue.n, ci: queue.ci, ii: queue.ii, char: queue.char, item: queue.item};
      const m = lane(null, L * LW, LW, 1e9, 7 + L * 131, probe, per, 0);
      const gap = Math.max(34, (height - m.used - 40) / Math.max(1, m.count));
      lane(wall, L * LW, LW, height, 7 + L * 131, queue, per, gap * (lanes > 1 ? 0.92 : 1), L ? gap * 0.55 + 60 : 0);
    }
    document.body.append(wall);
  }
  let queued = false;
  const later = () => { if (!queued && !document.hidden) { queued = true; setTimeout(() => { queued = false; build(); }, 60); } };
  addEventListener('resize', later);
  const watch = () => {
    const msgs = document.getElementById('msgs');
    if (!msgs) { if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watch, {once:true}); return; }
    new MutationObserver(later).observe(msgs, {attributes: true, attributeFilter: ['class']});
    new MutationObserver(later).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    new ResizeObserver(later).observe(document.body);
    const main = document.querySelector('main');
    if (main) {
      new ResizeObserver(later).observe(main);
      new MutationObserver(later).observe(main, {childList:true,subtree:true,characterData:true});
    }
    document.addEventListener('toggle', later, true);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) later(); });
    document.fonts?.ready.then(later);
    later();
  };
  watch();
})();
