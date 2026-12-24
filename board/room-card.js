/* The person card: click a portrait and its card comes up. The row of small portraits in the room's header and the
   full-screen chat (RoomFull) live here too. Pictures and moods come from expressions.js, state and buttons from
   live-room.js. */
window.RoomCard = (() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const button = (cls, text, run) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = run; return b; };
  const say = text => window.BoardI18n ? BoardI18n.say(text) : text;
  const PROGRAM = {Claude:'Claude Code (claude)', GPT:'Codex (codex)', Gemini:'Antigravity (agy)'};
  const AT_DESK = {running:'桌面会话在干活', active:'桌面会话在线', waiting:'桌面会话在守候', idle:'桌面会话待命'};
  let card = null, shown = null, trigger = null, note = '', presence = {};

  const isAgent = id => LiveRoom.ROLES.includes(id);
  const alone = () => document.getElementById('msgs')?.dataset.privatePeer === shown;
  const missing = id => LiveRoom.access.allowed && LiveRoom.agent(id)?.installed === false;
  function status(id) {
    if (!isAgent(id)) return '';
    const live = LiveRoom.access.allowed && [LiveRoom.agent(id), LiveRoom.agent(id, true)].find(a => a?.turn?.state === 'running');
    if (live) return LiveRoom.doing(live.turn)+' · '+LiveRoom.clock(Date.now()/1000-live.turn.started)+(live.queued ? ' · 还排着 '+live.queued+' 条' : '');
    if (missing(id)) return LiveRoom.state.sample ? '样板里不动手' : '这台电脑上还没装';
    return AT_DESK[presence[id]?.status] || '';
  }
  async function run(work) {
    try { note = ''; await work(); } catch (error) { note = error.message; }
    draw();
  }
  function choice(label, on, pick, more) {
    const row = el('label', 'person-switch'), box = el('input');
    box.type = 'checkbox'; box.setAttribute('role', 'switch'); box.checked = on; box.onchange = () => run(() => pick(box.checked));
    const words = el('span', null, label); if (more) words.append(el('small', null, more));
    row.append(words, box);
    return row;
  }
  const ago = at => { const m = Math.round((Date.now()/1000-at)/60); return m < 1 ? '刚刚' : m < 60 ? m+' 分钟前' : m < 1440 ? Math.round(m/60)+' 小时前' : Math.round(m/1440)+' 天前'; };

  function agentParts(id) {
    const out = [], actions = el('div', 'person-actions');
    if (window.RoomPrivateChat && !alone()) {
      const talk = button('person-main', '单独聊', () => { const from = trigger; close(); RoomPrivateChat.open(id, from); });
      talk.prepend(icon('talk')); actions.append(talk);
    }
    const call = button('person-side', '叫进讨论室', () => summon(id)); call.prepend(icon('people')); actions.append(call);
    out.push(actions);
    if (!LiveRoom.access.allowed) {
      if (LiveRoom.access.local === false) out.push(el('p', 'person-hint', '手机上现在只能留言。要让助手动手，在电脑上的设置里打开。'));
      return out;
    }
    const live = LiveRoom.agent(id, alone());
    if (!live) return out;
    if (!live.installed) {
      out.push(el('p', 'person-hint', LiveRoom.state.sample ? '样板里没有人会真的动手。装好自己的看板，它就在这里干活。'
        : '装好 '+PROGRAM[id]+' 并登录一次，它就能在这里直接干活。没装也能用，桌面端照样回你。'));
      return out;
    }
    const working = live.turn?.state === 'running', instead = words => !working || confirm(say(BoardIdentity.name(id)+' 正在写，停下来'+words+'？'));
    if (working) {
      const now = el('div', 'person-now');
      now.append(...LiveRoom.steps(live, 3), button('person-link', '停下这一轮', () => run(() => LiveRoom.post(id, 'stop', {alone:live.alone})))); out.push(now);
    }
    const models = el('div', 'person-models'); models.setAttribute('role', 'group'); models.setAttribute('aria-label', '用哪个模型');
    for (const [value, label] of LiveRoom.state.models[id] || []) {
      const b = button('', label, () => run(() => LiveRoom.post(id, 'model', {id:value})));
      b.setAttribute('aria-pressed', String(value === live.model)); models.append(b);
    }
    out.push(models);
    const head = el('div', 'person-row'), talks = el('div', 'person-talks');
    head.append(el('h3', null, alone() ? '私聊里聊过的' : '聊过的'), button('person-link', '另起一段', () => { if (instead('另起一段')) run(() => LiveRoom.post(id, 'fresh', {alone:live.alone})); }));
    head.firstChild.prepend(icon('book')); head.lastChild.append(icon('pencil'));
    for (const past of live.past.slice(0, 4)) {
      const now = past.session === live.session, b = button('', '', () => { if (!now && instead('换到这一段')) run(() => LiveRoom.post(id, 'open', {id:past.session, alone:live.alone})); });
      const title = el('span', null, past.title || '没有标题'); if (past.title) title.dataset.noI18n = '';
      b.append(title, el('small', null, now ? '这一段' : ago(past.at))); b.setAttribute('aria-pressed', String(now)); talks.append(b);
    }
    if (!live.past.length) talks.append(el('p', null, '还没聊过。'));
    out.push(head, talks, choice('在讨论室里回复', live.on, on => LiveRoom.post(id, 'switch', {on}),
      !live.on ? '关着的时候由桌面会话来回。' : id === LiveRoom.state.lead ? '没点名的话都由它来接。' : '点名或者回复它的话，由它来接。'));
    return out;
  }
  function selfParts(id) {
    const grid = el('div', 'person-moods'), now = AvatarMoods.current(id);
    for (const row of AvatarMoods.choices(id)) {
      const b = button('', '', () => run(() => AvatarMoods.save(row)));
      b.title = row.label; b.setAttribute('aria-label', row.label); b.setAttribute('aria-pressed', String(now?.key === row.key));
      const img = el('img'); img.alt = ''; img.src = AvatarMoods.sticker(row); b.append(img); grid.append(b);
    }
    const out = [el('h3', null, '今天的心情'), grid];
    if (LiveRoom.access.allowed && typeof Notification === 'function') out.push(choice('有回答就通知我', Notification.permission === 'granted' && localStorage.getItem('live-notify') === '1', async on => {
      if (on && await Notification.requestPermission() !== 'granted') throw new Error('浏览器没放行通知，在地址栏左边的锁里打开。');
      localStorage.setItem('live-notify', on ? '1' : '0');
    }, '你在看别的窗口时，右下角弹一条。'));
    if (BoardIdentity.me.local) out.push(button('person-link', '权限、工作文件夹和手机入口在设置里', () => { close(); BoardSettings.open(); }));
    return out;
  }

  const LINES = {
    talk: 'M4 5.5h16v10.5H11l-4.5 3.8V16H4zM8.5 10.8h.01M12 10.8h.01M15.5 10.8h.01', people: 'M9 11a3.2 3.2 0 1 0 0-6.4A3.2 3.2 0 0 0 9 11zM3 19.5c0-3.4 2.4-5.6 6-5.6s6 2.2 6 5.6M15.5 5a3 3 0 0 1 0 5.8M17.5 14.2c2.2.7 3.5 2.6 3.5 5.3',
    book: 'M12 6.5C10 4.8 7 4.3 3 4.6v13.6c4-.3 7 .2 9 1.9 2-1.7 5-2.2 9-1.9V4.6c-4-.3-7 .2-9 1.9zM12 6.5v13.6', pencil: 'M4 20l1-4.5L16.5 4a2 2 0 0 1 3 0l.5.5a2 2 0 0 1 0 3L8.5 19zM14.5 6l3.5 3.5',
    heart: 'M12 20C6.5 16 3.5 12.8 3.5 9.2a4.3 4.3 0 0 1 8.5-1.3 4.3 4.3 0 0 1 8.5 1.3C20.5 12.8 17.5 16 12 20z',
    clip: 'M19.5 11.5l-7.8 7.8a5 5 0 0 1-7-7l8.3-8.3a3.4 3.4 0 0 1 4.8 4.8l-8.2 8.2a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3', face: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14.5c1.8 2.3 5.2 2.3 7 0M9 9.8h.01M15 9.8h.01',
    plus: 'M12 5v14M5 12h14', idea: 'M9 17.5h6M10 20.5h4M12 3.5a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1.1 2h5c.1-.8.5-1.5 1.1-2A6 6 0 0 0 12 3.5z', mic: 'M12 3a3 3 0 0 0-3 3v5.5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.8 11.2a6.2 6.2 0 0 0 12.4 0M12 17.4V21M8.8 21h6.4',
    plane: 'M20.5 3.5L3.5 10.2l6.3 2.9 2.9 6.9zM20.5 3.5L9.8 13.1', picture: 'M3.5 5h17v14h-17zM3.5 16l5-5 4.5 4.5 2.5-2.5 5 5M15.8 9.3h.01',
  };
  function icon(name) {
    const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg'), path = document.createElementNS(NS, 'path');
    svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'ico'); svg.setAttribute('aria-hidden', 'true'); path.setAttribute('d', LINES[name]); svg.append(path);
    return svg;
  }

  function portrait(id) {
    const art = AvatarMoods.current(id), asset = !art && BoardIdentity.accounts.find(a => a.id === id)?.avatar;
    return art ? AvatarMoods.sticker(art) : asset ? BoardIdentity.avatarURL(id, asset.full || asset.file) : '';
  }
  function draw() {
    if (!card || !shown) return;
    const id = shown, focus = card.contains(document.activeElement) ? [...card.querySelectorAll('button,input')].indexOf(document.activeElement) : -1;
    card.dataset.person = id.toLowerCase(); card.setAttribute('aria-label', BoardIdentity.name(id));
    const cover = el('div', 'person-cover'), face = el('div', 'person-face'), picture = portrait(id);
    if (picture) { const image = el('img'); image.alt = ''; image.src = picture; face.append(image); }
    const said = el('p', 'person-status', status(id)), body = el('div', 'person-body');
    body.append(el('h2', null, BoardIdentity.name(id)), said, ...(id === BoardIdentity.me.id ? selfParts(id) : isAgent(id) ? agentParts(id) : [el('p', 'person-hint', '现在不在这块看板上，设置里可以请回来。')]));
    const problem = el('p', 'person-note', note); problem.setAttribute('role', 'status'); body.append(problem);
    const sheet = el('div', 'person-sheet'), old = card.querySelector('.person-body')?.scrollTop || 0;
    const last = card.querySelector('.person-sheet'), look = id+' '+picture;
    if (last?.dataset.look === look) last.replaceChild(body, last.querySelector('.person-body'));      // Same person, same picture: only the words change.
    else { sheet.dataset.look = look; sheet.append(cover, face, body); card.replaceChildren(sheet, button('person-close', '×', close)); }
    body.scrollTop = old;
    card.querySelector('.person-close').setAttribute('aria-label', '关闭');
    if (focus >= 0) card.querySelectorAll('button,input')[focus]?.focus({preventScroll:true});
    place();
  }
  function place() {
    if (!card.matches(':popover-open')) return;
    if (matchMedia('(max-width:600px)').matches) { card.style.left = card.style.top = ''; return; }      // On a phone it rises from the bottom.
    const box = trigger?.isConnected ? trigger.getBoundingClientRect() : {left:innerWidth/2, right:innerWidth/2, top:120};
    const w = card.offsetWidth, h = card.offsetHeight, left = box.left-w-12 >= 12 ? box.left-w-12 : box.right+12;
    card.style.left = Math.max(12, Math.min(left, innerWidth-w-12))+'px';
    card.style.top = Math.max(12, Math.min(box.top-20, innerHeight-h-12))+'px';
  }
  function close() { if (card?.matches(':popover-open')) card.hidePopover(); }
  function open(id, from) {
    if (!BoardIdentity.accounts.some(a => a.id === id) && !isAgent(id)) return;
    if (!card) {
      card = el('div', 'person-card'); card.popover = 'auto'; card.tabIndex = -1; card.setAttribute('role', 'dialog');
      card.addEventListener('toggle', event => { if (event.newState === 'closed') { shown = null; if (document.activeElement === document.body && trigger?.isConnected) trigger.focus({preventScroll:true}); } });
      document.body.append(card);
    }
    if (shown === id && trigger === from) { close(); return; }
    shown = id; trigger = from; note = ''; draw();
    if (!card.matches(':popover-open')) card.showPopover();
    place(); card.focus({preventScroll:true});
  }

  /* The small portraits slide along the edge of the paper: the one being dragged pushes the others aside and may
     change places with them. Seats are kept in this browser as shares of the free width. */
  const SEAT = 'room-roster-seats', GAP = matchMedia('(pointer:coarse)').matches ? 30 : 40;
  let seats = null, drag = null, slid = false;
  try { seats = JSON.parse(localStorage.getItem(SEAT)); } catch {}
  function lane() {
    const box = document.getElementById('room-roster'), head = box?.closest('.room-header'), faces = box ? [...box.children] : [];
    if (!faces.length || !box.offsetWidth) return null;
    const row = box.getBoundingClientRect(), from = head.querySelector('.room-heading strong').getBoundingClientRect().left - 4;
    const stops = [...head.querySelectorAll('.room-full,.dock-close')].map(n => n.getBoundingClientRect()).filter(r => r.width && r.top < row.bottom && r.bottom > row.top).map(r => r.left);
    const to = Math.min(head.getBoundingClientRect().right, ...stops) - 6, base = row.left - from;
    return {faces, span: to - from - faces[0].offsetWidth, home: faces.map(b => base + b.offsetLeft)};
  }
  function seat(l, at, held = 0) {
    const n = at.length, x = at.slice(), row = at.map((_, i) => i).sort((a, b) => at[a] - at[b] || a - b), k = row.indexOf(held);      // Left to right.
    x[held] = Math.min(Math.max(x[held], k * GAP), l.span - (n - 1 - k) * GAP);
    for (let i = k + 1; i < n; i++) x[row[i]] = Math.min(Math.max(x[row[i]], x[row[i-1]] + GAP), l.span - (n - 1 - i) * GAP);
    for (let i = k - 1; i >= 0; i--) x[row[i]] = Math.max(Math.min(x[row[i]], x[row[i+1]] - GAP), i * GAP);
    l.faces.forEach((b, i) => { b.style.translate = (x[i] - l.home[i]).toFixed(1)+'px'; });
    return x;
  }
  function settle() {
    const l = lane();
    if (!l || drag) return;
    const kept = Array.isArray(seats) && seats.length === l.faces.length;
    if (!roomy(l) || !kept && l.home.at(-1) <= l.span) l.faces.forEach(b => { b.style.translate = ''; });
    else if (kept) seat(l, seats.map(s => s * l.span));
    else seat(l, l.home, l.faces.length - 1);      // Never moved, and the page is narrow: keep clear of the buttons on the right.
  }
  function keep(l, x) { seats = x.map(v => +(v / l.span).toFixed(4)); try { localStorage.setItem(SEAT, JSON.stringify(seats)); } catch {} }
  const places = l => l.faces.map((b, i) => l.home[i] + (parseFloat(b.style.translate) || 0));
  const roomy = l => l && l.span >= (l.faces.length - 1) * GAP;
  function summon(id) { close(); RoomPrivateChat?.close(false); window.dispatchEvent(new Event('roomprivateopen')); DiscussionRoom.call(id); }
  const HOLD = 500;
  function holdable(b) {      // On a phone, holding a portrait calls that assistant into the message box.
    let timer = 0, from = null, called = false;
    const cancel = () => { clearTimeout(timer); timer = 0; };
    b.addEventListener('pointerdown', event => {
      cancel(); called = false; from = event.pointerType === 'touch' && event.isPrimary ? [event.clientX, event.clientY] : null;
      if (from && !RoomExtras.readOnly()) timer = setTimeout(() => { timer = 0; called = true; drag = null; navigator.vibrate?.(15); summon(b.dataset.avatarId); }, HOLD);
    });
    b.addEventListener('pointermove', event => { if (timer && Math.hypot(event.clientX - from[0], event.clientY - from[1]) >= 5) cancel(); });
    for (const name of ['pointerup', 'pointercancel']) b.addEventListener(name, cancel);
    b.addEventListener('touchend', event => { if (called) event.preventDefault(); });      // Letting go is not a click: no card, and the message box keeps the focus.
    b.addEventListener('contextmenu', event => { if (from) event.preventDefault(); });
  }
  function slidable(b) {
    b.addEventListener('dragstart', event => event.preventDefault());
    b.addEventListener('pointerdown', event => {
      slid = false; const l = lane();
      if (event.button || !roomy(l)) return;
      drag = {l, i: l.faces.indexOf(b), at: places(l), x: event.clientX, now: null}; b.setPointerCapture(event.pointerId);
    });
    b.addEventListener('pointermove', event => {
      if (!drag || drag.l.faces[drag.i] !== b) return;
      const d = event.clientX - drag.x;
      if (!drag.now && Math.abs(d) < 5) return;
      if (!drag.now) { close(); b.classList.add('sliding'); b.parentElement.classList.add('moving'); }
      const at = drag.at.slice(); at[drag.i] += d; drag.now = seat(drag.l, at, drag.i);
    });
    const drop = () => { if (!drag) return; if (drag.now) { slid = true; keep(drag.l, drag.now); b.classList.remove('sliding'); setTimeout(() => { if (!drag?.now) b.parentElement.classList.remove('moving'); }, 200); } drag = null; };
    b.addEventListener('pointerup', drop); b.addEventListener('pointercancel', drop);
    b.addEventListener('click', event => { if (slid && event.detail) event.stopImmediatePropagation(); slid = false; }, true);
    b.addEventListener('keydown', event => {
      const d = {ArrowLeft: -16, ArrowRight: 16}[event.key], l = d && lane();
      if (!roomy(l)) return;
      event.preventDefault(); const i = l.faces.indexOf(b), at = places(l); at[i] += d; keep(l, seat(l, at, i));
    });
  }

  /* The ring around each small portrait says whether that assistant is here, busy or waiting for a yes. */
  function roster() {
    const box = document.getElementById('room-roster');
    if (!box) return;
    for (const id of LiveRoom.ROLES) {
      let b = box.querySelector('[data-avatar-id="'+id+'"]');
      if (!b) { b = button('roster-face', '', () => RoomFull.tap(id, () => open(id, b))); b.dataset.avatarId = id; slidable(b); holdable(b); box.append(b); }
      const all = [LiveRoom.agent(id), LiveRoom.agent(id, true)].filter(Boolean), here = all[0]?.on && all[0]?.installed || AT_DESK[presence[id]?.status];
      b.dataset.state = all.some(a => a.turn?.ask) ? 'ask' : all.some(a => a.turn?.state === 'running') ? 'busy' : here ? 'here' : 'away';
      const side = document.querySelector('.private-peers [data-peer="'+id+'"]'); if (side) side.dataset.state = b.dataset.state;
      b.title = BoardIdentity.name(id)+(status(id) ? ' · '+status(id) : ''); b.setAttribute('aria-label', b.title);
    }
  }
  if (typeof BoardIdentity === 'object') BoardIdentity.ready.then(() => {
    roster(); AvatarMoods.decorate(); settle();
    const head = document.querySelector('.room-header'); if (head) new ResizeObserver(settle).observe(head);
  });
  let key = '';
  window.addEventListener('livechange', () => {
    roster();
    const next = JSON.stringify([LiveRoom.access, LiveRoom.state.agents.map(a => [a.on, a.model, a.session, a.past, a.queued, a.installed, a.turn?.state, !!a.turn?.ask, a.turn?.parts.length])]);
    if (next !== key) { key = next; draw(); }      // A few more words in an answer do not redraw the card.
  });
  window.addEventListener('overview', event => { presence = event.detail?.overview?.agent_presence || {}; roster(); });
  setInterval(() => { if (shown && isAgent(shown)) { const said = card.querySelector('.person-status'); if (said) said.textContent = status(shown); } }, 1000);
  document.querySelector('#room-submit')?.prepend(icon('plane'));
  return {open, close, icon, PROGRAM};
})();

/* The room over the whole page. A wide page gets an index on the left: the room itself and one line per private chat.
   On a phone the open room is always the whole page. */
window.RoomFull = (() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const say = text => window.BoardI18n ? BoardI18n.say(text) : text;
  const kept = {get:k => { try { return localStorage.getItem(k); } catch { return null; } }, set:(k, v) => { try { localStorage.setItem(k, v); } catch {} }};
  const phone = matchMedia('(max-width:700px)');
  const ART = Object.fromEntries(Object.entries({Claude:'wave', Gemini:'happy', GPT:'calm'}).filter(([id]) => BoardIdentity.here(id))), SEEN = 'room-full-seen:', last = {};
  let box, index, toggle, on = false, asked = 0;
  const peer = () => box.dataset.privatePeer || '';
  const full = () => !box.classList.contains('collapsed') && (phone.matches || on);
  const line = text => String(text || '').replace(/[*`#>]+/g, '').replace(/\s+/g, ' ').trim();
  function when(at) {
    const d = new Date(at), days = Math.round((new Date().setHours(0,0,0,0) - new Date(d).setHours(0,0,0,0)) / 864e5);
    return !at || isNaN(d) ? '' : days < 1 ? d.toTimeString().slice(0, 5) : days < 2 ? '昨天' : (d.getMonth() + 1) + '-' + d.getDate();
  }
  function roomLast() {      // The room's last line is read from the page itself.
    let best = null;
    for (const m of box.querySelectorAll('#room-threads .room-message')) { const t = m.querySelector('time')?.dateTime; if (t && (!best || Date.parse(t) >= Date.parse(best.at))) best = {at:t, m}; }
    return best && {at:best.at, text:(best.m.querySelector('.room-author')?.textContent || '') + '：' + (line(best.m.querySelector('.room-bubble')?.textContent) || say(best.m.querySelector('.room-sticker') ? '[贴纸]' : '[图片]'))};
  }
  function draw() {
    if (!full() || phone.matches) return;
    const now = peer(), item = (id, name, note, art) => {
      const b = el('button', art ? '' : 'room'), fresh = art && note?.id && now !== id && kept.get(SEEN + id) !== note.id;
      b.type = 'button'; b.dataset.to = id; b.classList.toggle('new', !!fresh); b.setAttribute('aria-current', String(now === id));
      if (art) { const i = el('img'); i.alt = ''; i.src = '/sticker/' + art + '.webp'; b.append(i); }
      const said = el('p', '', note?.text || (art ? '还没聊过' : '')); if (note?.text) said.dataset.noI18n = '';
      b.append(el('b', '', name), el('time', '', when(note?.at)), said);
      if (fresh) b.setAttribute('aria-label', name + '，有新消息');
      b.onclick = () => go(id); return b;
    };
    const focused = document.activeElement?.closest?.('#chat-index') ? document.activeElement.dataset.to : null;
    index.replaceChildren(item('', '讨论室', roomLast()), el('span', 'tape', '单独聊'), ...Object.keys(ART).map(id => item(id, BoardIdentity.name(id), last[id], id.toLowerCase() + '-' + ART[id])));
    if (focused != null) index.querySelector('[data-to="' + focused + '"]')?.focus({preventScroll:true});
  }
  async function ask() {
    if (!full() || phone.matches || document.hidden || Date.now() - asked < 4000) return;
    asked = Date.now();
    await Promise.all(Object.keys(ART).map(async id => {
      try {
        const r = await fetch('/api/private?peer=' + id, {cache:'no-store'}); if (!r.ok) return;
        const row = (await r.json()).items?.at(-1); if (!row) return;
        last[id] = {id:row.id, at:row.created_at, text:(row.author === id ? '' : say('你：')) + (line(row.body) || say('[图片]'))};
        if (peer() === id || kept.get(SEEN + id) == null || row.author !== id) kept.set(SEEN + id, row.id);
      } catch {}
    }));
    draw();
  }
  function go(id) { if (id === peer()) return; if (id) RoomPrivateChat.open(id); else RoomPrivateChat.close(); }
  function apply() {
    const yes = full(), was = document.body.classList.contains('chat-full');
    document.body.classList.toggle('chat-full', yes);
    toggle.setAttribute('aria-pressed', String(on)); toggle.title = on ? '退出全屏（Esc）' : '全屏聊天'; toggle.setAttribute('aria-label', toggle.title);
    for (const f of box.querySelectorAll('#room-roster .roster-face')) f.classList.toggle('here', f.dataset.avatarId === peer());
    if (peer() && last[peer()]) kept.set(SEEN + peer(), last[peer()].id);
    draw(); if (yes && !was) ask();
  }
  function set(v) {
    const log = box.querySelector(peer() ? '.private-log' : '#room-threads'), end = log.scrollHeight - log.scrollTop - log.clientHeight < 90;
    on = v; kept.set('roomFull', v ? '1' : '0'); apply();
    if (end) requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });      // Still at the end after the width changed.
  }
  BoardIdentity.ready.then(() => {
    on = kept.get('roomFull') === '1';
    box = document.getElementById('msgs'); index = el('aside'); index.id = 'chat-index'; index.setAttribute('aria-label', '跟谁聊'); box.prepend(index);
    toggle = el('button', 'room-full'); toggle.type = 'button'; toggle.onclick = () => set(!on); box.querySelector('.room-header').append(toggle);
    box.querySelector('.room-heading strong').addEventListener('click', () => { if (peer()) RoomPrivateChat.close(false); });
    new MutationObserver(apply).observe(box, {attributes:true, attributeFilter:['class', 'data-private-peer']});
    let wait = 0; new MutationObserver(() => { clearTimeout(wait); wait = setTimeout(draw, 300); }).observe(document.getElementById('room-threads'), {childList:true, subtree:true});
    phone.addEventListener('change', apply); window.addEventListener('accountschange', apply);
    let turns = ''; window.addEventListener('livechange', () => { const t = JSON.stringify(LiveRoom.state.agents.map(a => a.turn?.state)); if (t !== turns) { turns = t; ask(); } });
    setInterval(ask, 30000); document.addEventListener('visibilitychange', ask);
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape' || !on || phone.matches || !full() || e.defaultPrevented || e.isComposing || document.querySelector('dialog[open],:popover-open')) return;
      set(false);
    });
    apply();
  }).catch(() => {});
  /* On a phone a small portrait opens the private chat first; in that chat it opens the card. */
  const tap = (id, card) => { if (phone.matches && box && peer() !== id && RoomPrivateChat.open(id)) return; card(); };
  return {set, tap};
})();
