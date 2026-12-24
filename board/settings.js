/* Board settings: how often the assistants ask, the folder they work in, phone access, and the queue threshold. */
(() => {
const preferences={get:key=>{try{return localStorage.getItem(key);}catch(_){return null;}},set:(key,value)=>{try{localStorage.setItem(key,value);}catch(_){}}};
const BoardSettings = (() => {
  const KEY = 'board-settings-v1';
  const defaults = {showGpuCards: true, showGpuTimeline: true, gpuRunwayAlertHours: 24};
  let state = {...defaults};
  try {
    const raw = JSON.parse(preferences.get(KEY) || '{}');
    if (raw && typeof raw === 'object') {
      if (typeof raw.showGpuCards === 'boolean') state.showGpuCards = raw.showGpuCards;
      if (typeof raw.showGpuTimeline === 'boolean') state.showGpuTimeline = raw.showGpuTimeline;
      if (Number.isInteger(raw.gpuRunwayAlertHours) && raw.gpuRunwayAlertHours >= 1 && raw.gpuRunwayAlertHours <= 336) state.gpuRunwayAlertHours = raw.gpuRunwayAlertHours;
    }
  } catch (_) {}
  const listeners = new Set();
  let generation = 0, pending = 0, knownThreshold = state.gpuRunwayAlertHours, writes = Promise.resolve();
  let status = {message:'', error:false};
  const notify = () => listeners.forEach(fn => { try { fn(state); } catch (_) {} });
  const set = patch => { state = {...state, ...patch}; try { preferences.set(KEY, JSON.stringify(state)); } catch (_) {} notify(); };
  const validHours = hours => Number.isInteger(hours) && hours >= 1 && hours <= 336;
  return {
    get: () => ({...state}), set,
    get generation() { return generation; },
    status: () => ({...status, pending:pending > 0}),
    onChange: fn => { listeners.add(fn); },
    applyServer: (settings, requestedGeneration) => {
      const hours = settings?.gpuRunwayAlertHours;
      if (pending || requestedGeneration !== generation) return;
      if (!validHours(hours)) {
        if (hours == null && state.gpuRunwayAlertHours !== 24 && !status.message) { status = {message:'本机旧提醒线为 '+state.gpuRunwayAlertHours+'h，后台默认24h；重新选择后同步。', error:false, migration:true}; notify(); }
        return;
      }
      knownThreshold = hours;
      const clearMigration = status.migration === true; if (clearMigration) status = {message:'', error:false};
      if (hours !== state.gpuRunwayAlertHours) set({gpuRunwayAlertHours:hours}); else if (clearMigration) notify();
    },
    saveThreshold: hours => {
      if (!validHours(hours)) return Promise.resolve(false);
      const version = ++generation; pending++;
      status = {message:'正在保存…', error:false}; set({gpuRunwayAlertHours:hours});
      writes = writes.catch(() => {}).then(async () => {
        try {
          const response = await fetch('/api/settings', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({gpuRunwayAlertHours:hours}),signal:AbortSignal.timeout(15000)});
          const result = await response.json();
          if (!response.ok || !validHours(result.settings?.gpuRunwayAlertHours)) throw new Error(result.error || '设置保存失败，请重试。');
          knownThreshold = result.settings.gpuRunwayAlertHours;
          if (version === generation) { status = {message:'已保存到看板', error:false}; set({gpuRunwayAlertHours:knownThreshold}); }
          return true;
        } catch (error) {
          if (version === generation) { status = {message:error.message || '设置保存失败，请重试。', error:true}; set({gpuRunwayAlertHours:knownThreshold}); }
          return false;
        } finally { pending--; notify(); }
      });
      return writes;
    }
  };
})();
window.BoardSettings = BoardSettings;

/* ---- The panel ---------------------------------------------------------------- */
const GEAR = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/></svg>';
const GUIDE = 'https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/phone';
const nav = document.getElementById('nav'), switcher = nav?.querySelector('.theme-switch');
if (!nav || !switcher) return;

const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text != null) node.textContent = text; return node; };
const button = (cls, text, run) => { const node = el('button', cls, text); node.type = 'button'; node.onclick = run; return node; };
const field = (type, name, hint) => { const node = el('input', 'settings-field'); node.type = type; node.autocomplete = type === 'password' ? 'new-password' : 'off'; node.spellcheck = false; node.setAttribute('aria-label', name); node.placeholder = hint; return node; };
const send = async (url, body) => {
  const response = await fetch(url, body === undefined ? {cache:'no-store'} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(answer.error || '没改成，再试一次');
  return answer;
};
/* A titled switch with one line of explanation. `flip` may refuse by throwing; the switch then goes back. */
function toggle(title, words, flip) {
  const row = el('div', 'settings-row'), info = el('div', 'settings-row-info'), label = el('label', 'settings-switch'), box = el('input');
  box.type = 'checkbox'; box.setAttribute('role', 'switch'); box.setAttribute('aria-label', title);
  info.append(el('b', null, title), el('span', null, words)); label.append(box, el('i')); row.append(info, label);
  box.onchange = async () => { const wanted = box.checked; box.disabled = true; try { await flip(wanted); } catch (error) { box.checked = !wanted; say(error.message, true); } finally { box.disabled = false; } };
  return {row, box};
}
function part(title, words) {
  const section = el('section', 'settings-part');
  if (title) section.append(el('h3', null, title)); if (words) section.append(el('p', null, words));
  return section;
}

const tools = el('div'); tools.id = 'nav-tools';
const opener = button(null, null, () => show(panel.hidden)); opener.id = 'settings-toggle'; opener.innerHTML = GEAR+'<span>设置</span>';
opener.setAttribute('aria-expanded', 'false'); opener.setAttribute('aria-controls', 'settings-panel');
tools.append(opener); switcher.after(tools);

const panel = el('aside', 'settings-panel'); panel.id = 'settings-panel'; panel.hidden = true; panel.tabIndex = -1;
panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', '看板设置');
const head = el('div', 'settings-head'), closer = button('settings-close', '×', () => show(false)), status = el('p', 'settings-status');
closer.setAttribute('aria-label', '收起设置'); head.append(el('strong', null, '看板设置'), closer); status.setAttribute('role', 'status');
const say = (text, error = false) => { status.textContent = text || ''; status.classList.toggle('is-error', error); };

/* A narrow page has no room for the language choice beside the title; i18n.js puts it here. */
const tongue = el('div', 'settings-row'); tongue.id = 'settings-language'; tongue.dataset.noI18n = ''; tongue.append(el('b', null, '语言 / Language'));

/* Who is on this board. One is enough; whoever is off disappears from every part of the page. The page is written
   for its team, so it loads again and comes back to this panel. */
const AGAIN = 'boardSettingsAgain', team = part('谁在这块看板上', '有一位就够用。关掉的那位，名字、头像和贴纸都收起来，说过的话还留着。');
const members = ['Claude', 'GPT', 'Gemini'].map(role => {
  const {row, box} = toggle(BoardIdentity.name(role), '', async () => {
    await send('/api/live', {action:'team', roles:members.filter(m => m.box.checked).map(m => m.role)});
    try { sessionStorage.setItem(AGAIN, '1'); } catch (_) {}
    location.reload();
  });
  const face = el('img', 'settings-face'); face.alt = ''; row.prepend(face); team.append(row);
  return {role, row, box, face, words:row.querySelector('.settings-row-info span')};
});

/* How often they ask. The choice is kept on the computer; a phone cannot change it. */
const LEVELS = [
  ['ask', '每一步都先问我', '看文件不用问，跑命令和改文件都停下来等你放行。'],
  ['edits', '改文件直接做', '工作文件夹里的改动直接写，出了这个文件夹或要紧的命令照样问。'],
  ['auto', '让他们自己掂量', '各家自带的检查放行平常的步骤，拿不准的才来问你。'],
];
const asking = part('动手之前'), levels = el('div', 'settings-choices'); levels.setAttribute('role', 'radiogroup'); levels.setAttribute('aria-label', '动手之前');
const picks = LEVELS.map(([level, title, words]) => {
  const label = el('label', 'settings-choice'), radio = el('input'), text = el('span'); radio.type = 'radio'; radio.name = 'settings-level'; radio.value = level;
  text.append(el('b', null, title), el('span', null, words)); label.append(radio, text); levels.append(label);
  radio.onchange = async () => { try { await send('/api/live', {action:'permission', level}); say('改好了，从下一轮开始算'); } catch (error) { say(error.message, true); follow(); } };
  return radio;
});
const night = toggle('我不在也接着干', '每十分钟看一眼：有活跑完、停住，或者还没做完又没人动手，就叫带头的那一位接着干。会用掉额度；要你放行的步骤照样等你。', on => send('/api/live', {action:'night', on}));
asking.append(levels, night.row);

const place = part('在哪个文件夹干活', '助手都从这里读文件、写文件。换了文件夹，对话会重新开始。'), folder = field('text', '工作文件夹', '例如 C:\\Users\\me\\project');
const placeRow = el('form', 'settings-line'); placeRow.append(folder, Object.assign(el('button', null, '换到这里'), {type:'submit'}));
placeRow.onsubmit = async event => { event.preventDefault(); try { await send('/api/live', {action:'workspace', folder:folder.value.trim()}); say('换好了'); } catch (error) { say(error.message, true); } };
place.append(placeRow);

/* Phone access: off by default, and a second switch before a phone may start anything. */
const phone = part('手机入口', '先按说明开一条只有你能进的隧道，再把它给你的网址填在这里。');
const guide = el('a', 'settings-guide', '看说明'); guide.target = '_blank'; guide.rel = 'noopener';
const host = field('text', '手机上打开的网址', 'https://my-pc.example.ts.net'), secret = field('password', '登录密码', '登录密码，至少 10 位'), phoneRow = el('form', 'settings-line is-phone');
phoneRow.append(host, secret, Object.assign(el('button', null, '保存'), {type:'submit'}));
const reach = toggle('打开手机入口', '关着的时候，只有这台电脑能打开看板。', on => apply({...typed(), on}));
const drive = toggle('手机上也能让助手动手', '关着的时候，手机上只能看和留言。', on => apply({drive:on}));
const typed = () => ({...(host.value.trim() && host.value.trim() !== host.dataset.kept ? {host:host.value.trim()} : {}), ...(secret.value ? {password:secret.value} : {})});
function showPhone(kept) {
  host.value = host.dataset.kept = kept.host ? 'https://'+kept.host : ''; secret.value = ''; secret.placeholder = kept.password ? '密码设过了，要换就填新的' : '登录密码，至少 10 位';
  reach.box.checked = kept.on; drive.box.checked = kept.drive; drive.row.hidden = !kept.on;
}
async function apply(change) { showPhone(await send('/api/remote', change)); say(change.on === true ? '打开了，手机上用这个网址和密码进来' : change.on === false ? '关上了，手机都退出了' : change.drive === true ? '手机上也能派活了' : '保存好了'); }
phoneRow.onsubmit = async event => { event.preventDefault(); const change = typed(); if (!Object.keys(change).length) return say('没有要改的'); try { await apply(change); } catch (error) { say(error.message, true); } };
phone.append(guide, phoneRow, reach.row, drive.row);

/* Only useful with a planned compute queue, so it stays folded. */
const queue = el('details', 'settings-part settings-queue'); queue.append(el('summary', null, '算力排队'));
const cards = toggle('显示“我们的卡在跑什么”', '有排好的计算任务时，放在最上面。', on => BoardSettings.set({showGpuCards:on}));
const timeline = toggle('显示资源时间表', '有排好的计算任务时，画在“正在做”上面。', on => BoardSettings.set({showGpuTimeline:on}));
const limits = el('div', 'settings-threshold'), limitWords = el('div', 'settings-row-info'), presets = el('div', 'settings-presets'), hours = el('input');
limitWords.append(el('b', null, '排队的活少于几小时就提醒'), el('span', null, '助手会先备好下一批，等你点头再排。'));
hours.type = 'number'; hours.min = '1'; hours.max = '336'; hours.step = '1'; hours.setAttribute('aria-label', '提醒线（小时）');
const keep = value => BoardSettings.saveThreshold(value).then(ok => { if (ok) window.dispatchEvent(new CustomEvent('boardrefresh')); });
const usual = [12, 24, 48, 72].map(value => { const node = button(null, value+'h', () => keep(value)); node.dataset.h = String(value); return node; });
hours.onchange = () => keep(Math.max(1, Math.min(336, Math.round(+hours.value || 24))));
presets.append(...usual, hours); limits.append(limitWords, presets); queue.append(cards.row, timeline.row, limits);
const sync = state => {
  cards.box.checked = state.showGpuCards; timeline.box.checked = state.showGpuTimeline; hours.value = String(state.gpuRunwayAlertHours);
  usual.forEach(node => node.classList.toggle('on', +node.dataset.h === state.gpuRunwayAlertHours));
  const saved = BoardSettings.status(); if (saved.message) say(saved.message, saved.error);
};
sync(BoardSettings.get()); BoardSettings.onChange(sync);

/* Smaller things other modules add: cadence, display name, the system map. */
const more = el('div', 'settings-more'); more.id = 'settings-more';
const map = el('a', 'settings-link', '系统拓扑图'); map.id = 'topo-open'; map.href = '/topology/'; map.target = '_blank'; map.rel = 'noopener'; more.append(map);
const away = part(null, '权限、工作文件夹和手机入口在看板所在的电脑上改。');
away.append(button('settings-link', '在这台设备上退出登录', async () => { try { await send('/api/logout', {}); location.reload(); } catch (error) { say(error.message, true); } }));
panel.append(head, tongue, team, asking, place, phone, away, queue, more, status); document.body.append(panel);

function follow() {
  const live = window.LiveRoom, local = window.BoardIdentity?.me.local === true, works = local && live?.access.allowed === true;
  team.hidden = asking.hidden = place.hidden = !works; phone.hidden = queue.hidden = more.hidden = !local; away.hidden = local;
  if (!works) return;
  for (const radio of picks) radio.checked = radio.value === live.state.permission;
  night.box.checked = live.state.night === true;
  for (const {role, box, face, words} of members) {
    if (!box.disabled) box.checked = (live.state.team || BoardIdentity.team).includes(role);
    face.src ||= '/sticker/'+role.toLowerCase()+'-happy.webp'; face.classList.toggle('is-off', !box.checked);
    words.textContent = RoomCard.PROGRAM[role]+(live.state.sample ? '' : live.agent(role)?.installed ? ' · 已装好' : ' · 这台电脑上还没装');
  }
  if (document.activeElement !== folder) folder.value = live.state.workspace || '';
}
function show(open) {
  if (panel.hidden === !open) return;
  panel.hidden = !open; opener.setAttribute('aria-expanded', String(open)); say('');
  if (!open) { if (panel.contains(document.activeElement)) opener.focus({preventScroll:true}); return; }
  follow(); panel.scrollTop = 0; panel.focus({preventScroll:true});
  guide.href = GUIDE+(window.BoardI18n?.language === 'en' ? '.md' : '.zh-CN.md');
  if (window.BoardIdentity?.me.local) send('/api/remote').then(showPhone, error => say(error.message, true));
}
window.addEventListener('livechange', () => { if (!panel.hidden) follow(); });
document.addEventListener('click', event => {
  if (panel.hidden || !event.target.isConnected || event.target.closest('#settings-panel,#settings-toggle,.resource-runway,.person-link,dialog')) return;
  show(false);
});
document.addEventListener('keydown', event => { if (event.key === 'Escape' && !panel.hidden && !document.querySelector('dialog[open]')) show(false); });
BoardSettings.open = window.openBoardSettings = () => show(true);
BoardIdentity.ready.then(() => {
  for (const {role, row} of members) row.querySelector('b').textContent = BoardIdentity.name(role);
  let again = null; try { again = sessionStorage.getItem(AGAIN); sessionStorage.removeItem(AGAIN); } catch (_) {}
  if (again) show(true);
}).catch(() => {});
})();
