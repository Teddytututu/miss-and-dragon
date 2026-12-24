/* The assistants working in the room: what is being written, which step is running, what waits for a yes, and the
   stop button. The server side is live_agents.py; how the page may ask is live_routes.py.
   The room and each private chat are separate conversations with their own message list (a "surface").
   The person card (room-card.js) reads the state and sends its buttons through this module. */
window.LiveRoom = (() => {
  const NAMES = {Bash:'运行命令', PowerShell:'运行命令', run_command:'运行命令', execute:'运行命令', Read:'读文件', view_file:'读文件', read_file:'读文件', read:'读文件',
    Edit:'改文件', edit_file:'改文件', edit:'改文件', Write:'写文件', write_file:'写文件', replace_file_content:'改文件', Grep:'搜内容', grep_search:'搜内容', search:'搜内容', Glob:'找文件',
    WebSearch:'搜网页', search_web:'搜网页', WebFetch:'看网页', fetch:'看网页', Agent:'派子代理', Task:'派子代理', Skill:'用技能', ToolSearch:'找工具', TodoWrite:'列清单', TaskCreate:'列清单', TaskUpdate:'列清单', BashOutput:'看输出', TaskOutput:'看输出'};
  const ROLES = ['Claude','Gemini','GPT'].filter(role => !window.BoardTeam || BoardTeam.includes(role));      // Who is on this board.
  const NOBODY = {agents:[], models:{}, remote:false, storm:false, permission:'ask', workspace:'', lead:window.BoardTeam?.[0] || 'Claude'};
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const button = (cls, text, run) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = run; return b; };
  const clock = seconds => seconds < 60 ? Math.max(0, Math.round(seconds))+' 秒' : Math.floor(seconds/60)+' 分 '+Math.round(seconds%60)+' 秒';
  const called = name => NAMES[name] || name.replace(/^mcp__(?:claude_ai_)?(.+?)__(.+)$/, '$1 · $2').replaceAll('_', ' ');      // A tool of a connector: whose it is, then what it does.
  const ui = node => { node.dataset.ui = ''; return node; };      // Interface words inside a message: these are translated.
  const say = text => window.BoardI18n ? BoardI18n.say(text) : text;
  const keyOf = agent => agent.role+(agent.alone ? '/private' : '');
  const cards = new Map();      // Whose conversation -> the message being written in it.
  const surfaces = {};          // room / private -> {log, atBottom, decorateAvatar, peer, ids, reload}
  let source = null, state = NOBODY, access = {allowed:false}, asked = false;

  const post = async (role, action, more = {}) => {
    const response = await fetch('/api/live', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({role, action, ...more})});
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || '没成功，再试一次。');
  };
  const agent = (role, alone = false) => state.agents.find(a => a.role === role && a.alone === alone) || null;

  /* What a visitor should know after a message that nobody here will pick up. */
  function unheard() {
    if (!access.allowed && access.local === false) return '留在讨论室了，还没有叫谁。回到电脑前，在设置里打开“手机上也能让助手动手”，下次说一句就有人接。';
    if (!access.allowed || !state.agents.length) return '';
    if (state.sample) return '这是样板，没有人会真的回。装好自己的看板，说一句就有人接。';
    if (!state.agents.some(a => a.installed)) return '已发送。这台电脑上还没有能直接动手的助手：先装好并登录 Claude Code、Codex 或 Antigravity 里的任意一个。';
    return state.agents.some(a => a.installed && a.on) ? '' : '已发送。他们现在都没在讨论室接话，点头像就能打开。';
  }

  /* ---- One step: a line; steps that changed or printed something open up ---- */
  function diff(change) {
    const pre = el('pre', 'live-diff');
    for (const line of change.split('\n')) pre.append(el('span', line[0] === '+' ? 'is-add' : line[0] === '-' ? 'is-cut' : line.startsWith('@@') ? 'is-at' : '', line+'\n'));
    return pre;
  }
  function detail(info) {
    const box = el('div', 'live-detail');
    if (info.change) box.append(diff(info.change));
    if (info.output) box.append(el('pre', 'live-output', info.output));
    if (!box.childNodes.length) box.append(el('p', null, '这一步没有留下内容。'));
    return box;
  }
  function step(name, text, mode, more) {
    const row = el(more ? 'button' : 'div', 'live-step is-'+mode), wrap = el('div', 'live-step-wrap');
    row.append(el('span', 'live-step-name', called(name)), el('span', 'live-step-detail', text || ''));
    row.title = text || '';
    wrap.append(row);
    if (more) {
      row.type = 'button'; row.setAttribute('aria-expanded', 'false');
      row.onclick = async () => {
        const open = wrap.querySelector('.live-detail');
        if (open) { open.remove(); row.setAttribute('aria-expanded', 'false'); return; }
        row.disabled = true;
        try { wrap.append(detail(await more())); row.setAttribute('aria-expanded', 'true'); }
        catch (_) { wrap.append(el('p', 'live-detail', '没取到，再点一次。')); }
        finally { row.disabled = false; }
      };
    }
    return wrap;
  }
  const get = async (url, signal) => { const r = await fetch(url, {cache:'no-store', signal}); if (!r.ok) throw new Error(); return r.json(); };

  /* ---- What stays under a finished answer: ask somebody else to check it. The steps open from the message's ⋯ menu
     (room-extras.js clicks .live-more). ---- */
  function record(live, item, reply) {
    const box = ui(el('div', 'live-record')), line = el('div', 'live-record-line'), count = Number(live.steps) || 0;
    box.append(line);
    if (live.state === 'stopped') line.append(el('span', null, '中途停下了'));
    if (count) {
      const list = el('div', 'live-body'); list.hidden = true;
      const more = button('live-more', '看步骤', async () => {
        if (!list.childNodes.length) {
          more.disabled = true;
          try { list.append(...(await get('/api/live/steps?id='+item.id)).steps.map(s => step(s.name, s.detail, s.ok ? 'done' : 'failed', s.change || s.output ? () => s : null))); }
          catch (_) { return; } finally { more.disabled = false; }
        }
        list.hidden = !list.hidden; more.setAttribute('aria-expanded', String(!list.hidden));
        if (!list.hidden) list.scrollIntoView({block:'nearest'});
      });
      more.setAttribute('aria-expanded', 'false'); more.hidden = true;
      box.append(more, list);
    }
    if (reply && access.allowed) for (const role of ROLES) if (role !== item.author && agent(role)?.installed)
      line.append(button('live-check', BoardIdentity.name(role)+' 挑错', () => reply('@'+role+' '+(window.BoardI18n?.language === 'en' ? 'What is wrong with this message? Say only what is wrong and how to fix it.' : '看看这条哪里不对：只说错在哪、该怎么改。'))));
    box.hidden = !line.childNodes.length && !count;
    return box;
  }

  /* ---- The message being written ---- */
  function open(agent, surface) {
    const {role, turn} = agent;
    const node = el('article', (agent.alone ? 'private-message ' : '')+'room-message live-message by-'+role.toLowerCase()), avatar = el('button', (agent.alone ? 'private-avatar ' : '')+'room-avatar '+role.toLowerCase(), role[0]);
    avatar.type = 'button'; surface.decorateAvatar(avatar, role);
    const content = el('div', 'room-message-content'), meta = el('div', 'room-meta'), time = el('time'), bubble = el('div', 'room-bubble');
    const body = ui(el('div', 'live-body')), ask = ui(el('div', 'live-ask')), foot = ui(el('div', 'live-foot'));
    ask.hidden = true;
    meta.append(el('span', 'room-author', BoardIdentity.name(role)), time);
    foot.append(el('span', 'live-now'), button('live-stop', '停', event => { const b = event.currentTarget; b.disabled = true; post(role, 'stop', {alone:agent.alone}).catch(() => {}).finally(() => setTimeout(() => { b.disabled = false; }, 2000)); }));
    bubble.append(body, ask, foot); content.append(meta, bubble); node.append(avatar, content);
    return {turn, node, body, ask, foot, time, drawn:[]};
  }
  /* Something important: what it wants to do, the change or the whole command, yes or no. */
  function question(ask, role, alone) {
    const answer = allow => event => {
      const both = event.currentTarget.parentElement.querySelectorAll('button');
      both.forEach(b => { b.disabled = true; });
      post(role, 'answer', {id:ask.id, allow, alone}).catch(() => both.forEach(b => { b.disabled = false; }));
    };
    const row = el('div', 'live-ask-row'), parts = [el('strong', null, '要你点头：'+called(ask.name)), el('code', null, ask.detail)];
    row.append(button('live-yes', '放行', answer(true)), button('live-no', '不行', answer(false)));
    if (ask.change) {
      const box = el('div', 'live-detail');
      box.append(called(ask.name) === '运行命令' ? el('pre', 'live-output', ask.change) : diff(ask.change));
      parts.push(box);
    }
    return [...parts, row];
  }
  /* Only the parts that changed are drawn again, so selected text and opened steps stay as they are. */
  function draw(card, agent) {
    const {turn} = card, {role, alone} = agent;
    turn.parts.forEach((part, i) => {
      const key = JSON.stringify(part);
      if (card.drawn[i] === key) return;
      card.drawn[i] = key;
      const next = part.kind === 'text' ? RoomMarkdown.render(part.text, {accounts:BoardIdentity.accounts, me:BoardIdentity.me.id})
        : step(part.name, part.detail, part.state, part.more ? () => get('/api/live/steps?key='+encodeURIComponent(keyOf(agent))+'&uid='+encodeURIComponent(part.uid)) : null);
      if (card.body.children[i]) card.body.children[i].replaceWith(next); else card.body.append(next);
    });
    const asking = turn.ask ? turn.ask.id : '';
    if (card.asking !== asking) {
      card.asking = asking; card.ask.hidden = !turn.ask;
      card.ask.replaceChildren(...(turn.ask ? question(turn.ask, role, alone) : []));
    }
    const failed = turn.state === 'failed';
    card.node.hidden = !turn.ask && !failed; card.body.hidden = card.foot.hidden = !failed;
    card.node.classList.toggle('is-failed', failed);
    card.foot.querySelector('.live-stop').hidden = turn.state !== 'running';
    if (failed) card.foot.querySelector('.live-now').textContent = '这一轮没写完：'+turn.error;
    tick(card);
  }
  const steps = (agent, n) => (agent.turn?.parts || []).filter(p => p.kind !== 'text').slice(-n).map(p => step(p.name, p.detail, p.state, null));
  function doing(turn) {
    const last = turn.parts[turn.parts.length-1];
    return turn.ask ? '等你点头' : !last ? '在想' : last.kind === 'text' ? '在写' : last.state === 'running' ? '在'+(NAMES[last.name] || '用 '+last.name) : '在想';
  }
  function tick(card) {
    if (card.turn.state !== 'running') return;
    card.time.textContent = clock(Date.now()/1000-card.turn.started);
    card.foot.querySelector('.live-now').textContent = doing(card.turn);
  }

  /* ---- News from the server ---- */
  function surfaceOf(agent) {
    if (!agent.alone) return surfaces.room;
    return surfaces.private?.peer === agent.role ? surfaces.private : null;
  }
  function show(next) {
    const before = state;
    let landed = false, alone = false;      // Whether the room or the open private chat has a finished answer to fetch.
    state = next;
    for (const agent of state.agents) {
      const surface = surfaceOf(agent), key = keyOf(agent), {turn} = agent;
      let card = cards.get(key);
      if (card && (!surface || card.turn.id !== turn?.id)) {
        if (surface) agent.alone ? alone = true : landed = true;      // One turn ended and the next began in the same update.
        card.node.remove(); cards.delete(key); card = null;
      }
      if (!surface || !turn) continue;
      if (turn.posted) { if (card) agent.alone ? alone = true : landed = true; continue; }
      if (turn.state === 'stopped' && !turn.parts.length) { card?.node.remove(); cards.delete(key); continue; }
      const stay = surface.atBottom();
      if (!card) { card = open(agent, surface); cards.set(key, card); surface.log.append(card.node); }
      card.turn = turn; draw(card, agent);
      if (stay) surface.log.scrollTop = surface.log.scrollHeight;
    }
    if (landed) collect('room');
    if (alone) collect('private');
    tell(before, state);
    window.dispatchEvent(new Event('livechange'));
  }
  /* The message being written goes away only once the saved one is in the list, so nothing flickers. */
  function settle(surface) {
    const ids = surface ? surface.ids() : [];
    for (const agent of state.agents) if (agent.turn?.posted && ids.includes(agent.turn.posted)) { cards.get(keyOf(agent))?.node.remove(); cards.delete(keyOf(agent)); }
  }
  const collecting = {};      // One fetch at a time per list; an answer that lands meanwhile asks for another round.
  async function collect(name) {
    if (collecting[name]) { collecting[name] = 'again'; return; }
    try {
      do {
        collecting[name] = 'once';
        await surfaces[name]?.reload();
        settle(surfaces[name]);
      } while (collecting[name] === 'again');
    } catch (_) {}      // The card stays; the next update tries again.
    finally { delete collecting[name]; }
  }
  /* A list was drawn again: put what is being written back at its end. */
  function attach(name, surface) {
    if (surface) surfaces[name] = surface; else delete surfaces[name];
    settle(surface);
    if (surface) for (const agent of state.agents) if (surfaceOf(agent) === surface && cards.has(keyOf(agent))) surface.log.append(cards.get(keyOf(agent)).node);
    if (name === 'private' || !asked) { if (state.agents.length) show(state); connect(); }
  }

  /* ---- A system notification while the page is not in front ---- */
  const wantsNote = () => typeof Notification === 'function' && Notification.permission === 'granted' && localStorage.getItem('live-notify') === '1';
  function tell(before, after) {
    if (!wantsNote() || (document.visibilityState === 'visible' && document.hasFocus())) return;
    for (const agent of after.agents) {
      const old = before.agents.find(a => a.role === agent.role && a.alone === agent.alone)?.turn, now = agent.turn;
      if (!now || !old) continue;
      const name = BoardIdentity.name(agent.role), next = old.id !== now.id;      // The next turn already began: only the change of turns shows.
      if (next && old.state !== 'running') continue;
      const line = next ? name+' 写好了' : now.ask && !old.ask ? name+' 等你点头' : old.state === 'running' && now.state === 'done' ? name+' 写好了' : old.state === 'running' && now.state === 'failed' ? name+' 没写完' : '';
      if (!line) continue;
      const words = next ? '' : now.ask ? now.ask.detail : now.state === 'failed' ? now.error : [...now.parts].reverse().find(p => p.kind === 'text')?.text || '';
      const note = new Notification(say(line), {body:agent.alone ? say('私聊里有新消息') : words.slice(0, 120), tag:'live-'+keyOf(agent)});
      note.onclick = () => { window.focus(); note.close(); };
    }
  }

  /* ---- The connection: a stream on this computer, long polling from a phone ---- */
  function stop() { source?.close(); source = null; }
  async function connect() {
    if (!surfaces.room || !(document.visibilityState === 'visible' || wantsNote())) { stop(); return; }
    if (source) return;
    const cut = new AbortController(), mine = source = {close() { this.closed = true; cut.abort(); }};
    const refused = answer => { access = answer; state = NOBODY; source = null; window.dispatchEvent(new Event('livechange')); };
    try {
      asked = true;
      const first = await get('/api/live');
      if (mine.closed) return;
      if (!first.allowed) return refused(first);
      access = first; show(first.state);
      if (first.local) {
        const events = source = new EventSource('/api/live/stream');
        events.onmessage = event => show(JSON.parse(event.data));
        events.onerror = () => { if (events.readyState === 2 && source === events) { source = null; setTimeout(connect, 3000); } };      // After a restart of the board the browser does not come back by itself.
      } else while (!mine.closed) {
        const more = await get('/api/live?since='+state.revision, cut.signal);
        if (mine.closed) return;
        if (!more.allowed) return refused(more);
        if (more.state) show(more.state);
      }
    } catch (_) { if (source === mine) { source = null; setTimeout(connect, 5000); } }
  }
  if (typeof window.EventSource === 'function' && typeof BoardIdentity === 'object') {
    document.addEventListener('visibilitychange', connect);      // Hidden pages hang up: a browser allows six connections per address.
    BoardIdentity.ready.then(connect);
    setInterval(() => cards.forEach(tick), 1000);
  }
  return {attach, record, post, agent, doing, steps, clock, unheard, ROLES, get state() { return state; }, get access() { return access; }};
})();
