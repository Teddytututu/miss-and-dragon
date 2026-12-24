const FileIndex = (() => {
  // The order follows CATEGORIES in scripts/agent.py; an unknown category keeps its own shelf before the last one.
  const SHELVES = ['最近', '研究', '学习', '事务', '界面与设计', '项目', '其他'];
  const FIRST = 14;      // rows shown before “turn the page”
  const two = n => String(n).padStart(2, '0');

  /* A date written in the title wins, because saving a file again moves its own date. */
  function day(link, today) {
    const valid = (y, m, d) => { const s = y+'-'+two(m)+'-'+two(d); return +m >= 1 && +m <= 12 && +d >= 1 && +d <= 31 && s <= today ? s : ''; };
    const title = link.title || '', year = today.slice(0, 4), found = [];
    for (const m of title.matchAll(/(20\d\d)-(\d\d)-(\d\d)/g)) found.push(valid(m[1], m[2], m[3]));
    if (!found.some(Boolean)) for (const m of title.matchAll(/(?<![\d-])(\d{1,2})(?:-|月)(\d{1,2})(?![\d-])/g)) found.push(valid(year, m[1], m[2]));
    if (!found.some(Boolean)) for (const m of (title+' '+(link.path || '')).matchAll(/-(\d\d)(\d\d)(?=$|[\s./\\-])/g)) found.push(valid(year, m[1], m[2]));
    return found.filter(Boolean).at(-1) || (link.made && link.made <= today ? link.made : '');
  }
  /* The day stands at the right edge, so a trailing date in the title is not repeated. */
  function clean(title) {
    const out = String(title || '').replace(/^\s*(?:★\s*|【[^】]*】\s*)+/, '').replace(/\s*(?:[（(]\d{1,2}-\d{2}[）)]|·\s*20\d\d-\d\d-\d\d|-\d{4}|\s\d{1,2}-\d{2})\s*$/, '');
    return out || String(title || '');
  }
  function shelf(link) { return String(link.cat || '').trim() || '其他'; }
  function shelves(list) {
    const used = new Set(list.filter(row => !row.archived).map(row => row.shelf)), own = [...used].filter(name => !SHELVES.includes(name));
    return [...SHELVES.slice(0, -1).filter(name => name === '最近' || used.has(name)), ...own, ...(used.has('其他') ? ['其他'] : [])];
  }
  function heading(value, today, shelfName) {
    if (!value) return '没写日期';
    if (shelfName !== '最近') return +value.slice(5, 7)+' 月';
    const gap = Math.round((Date.parse(today)-Date.parse(value))/86400000);
    return gap <= 0 ? '今天' : gap === 1 ? '昨天' : gap < 7 ? '这几天' : '更早';
  }
  /* One contents page: newest first, cut into a few stretches of time. */
  function pages(rows, name, needle, today) {
    const words = needle.toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const picked = rows.filter(r => words.length ? words.every(w => r.text.includes(w)) : !r.archived && (name === '最近' || r.shelf === name));
    picked.sort((a, b) => (a.archived - b.archived) || b.day.localeCompare(a.day));
    const parts = [];
    for (const row of picked) {
      const label = row.archived ? '收起来的旧材料' : heading(row.day, today, name);
      if (parts.at(-1)?.label !== label) parts.push({label, rows:[]});
      parts.at(-1).rows.push(row);
    }
    return {parts, total:picked.length};
  }

  /* Every listed file becomes one row; supporting files hang under the report they belong to. `i` is the place in the
     board's own list, which is how the computer is asked to open something. */
  function entries(links) {
    const type = p => p === '/help' ? '' : /^https?:/i.test(p) ? '网址' : /\.(?:html?|md)$/i.test(p) ? '' : /\.\w{1,5}$/.test(p) ? p.split('.').pop().toUpperCase() : '文件夹';
    const list = (links || []).map((link, i) => ({...link, i, archived:Boolean(link.archived)})).filter(link => link.path);
    const parents = new Set(list.filter(link => !link.archived && !link.under).map(link => link.path)), hung = link => link.under && !link.archived && parents.has(link.under);
    return list.filter(link => !hung(link)).map(link => ({...link, type:type(link.path), kids:list.filter(kid => hung(kid) && kid.under === link.path)}));
  }
  /* A report opens in a new tab; any other file is opened by the board's own computer. */
  function open(link, say) {
    const url = link.path === '/help' ? (window.BoardI18n?.language === 'en' ? '/help.en.html' : '/help.html')
      : link.reader_url?.startsWith('/report/') ? link.reader_url : /^https?:\/\//i.test(link.path) ? link.path : '';
    if (url) { window.open(url, '_blank', 'noopener'); return Promise.resolve(true); }
    return fetch('/api/open', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({i:link.i})})
      .then(r => { say(r.ok ? '已打开' : r.status === 403 ? '只能在电脑上打开' : '找不到这个文件', r.ok); return r.ok; }, () => { say('打开失败', false); return false; });
  }

  let rows = [], name = '最近', all = false, box = null, filter = null;
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const button = (cls, text, run) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = run; return b; };
  const now = () => { const d = new Date(); return d.getFullYear()+'-'+two(d.getMonth()+1)+'-'+two(d.getDate()); };
  const query = () => (filter?.value || '').trim();

  function line(row, tagged) {
    const item = el('li', 'toc-row'+(row.archived ? ' is-old' : '')), opener = button('toc-open', null), when = el('time', 'toc-day', row.day ? row.day.slice(5) : '');
    const say = (message, ok) => { when.textContent = message; when.classList.toggle('is-bad', !ok); setTimeout(() => { when.textContent = row.day ? row.day.slice(5) : ''; when.classList.remove('is-bad'); }, 1600); };
    opener.title = [row.title, row.summary || row.description].filter(text => typeof text === 'string' && text).join('\n'); opener.onclick = () => open(row, say);
    opener.append(el('span', 'toc-title', row.name), el('span', 'toc-dots'));
    if (row.type) opener.append(el('span', 'toc-tag', row.type));
    if (tagged) opener.append(el('span', 'toc-tag', row.shelf));
    opener.append(when); item.append(opener);
    const copy = button('toc-copy', '⧉', async () => say(await BoardIdentity.copy(row.path) ? '已复制' : '没复制成', true));
    copy.title = '复制路径'; copy.setAttribute('aria-label', '复制路径：'+row.name); item.append(copy);
    if (row.kids.length) { const more = el('div', 'toc-kids'); for (const kid of row.kids) more.append(button('toc-kid', kid.title, () => open(kid, say))); item.append(more); }
    return item;
  }
  function draw() {
    const needle = query(), {parts, total} = pages(rows, name, needle, now()), list = box.querySelector('.toc-list'), limit = all ? Infinity : FIRST;
    for (const tab of box.querySelectorAll('.toc-tab')) { const on = !needle && tab.dataset.shelf === name; tab.setAttribute('aria-selected', String(on)); tab.tabIndex = tab.dataset.shelf === name ? 0 : -1; }
    list.replaceChildren(); let shown = 0;
    for (const part of parts) {
      if (shown >= limit) break;
      const block = el('section', 'toc-part'), items = el('ul');
      for (const row of part.rows.slice(0, limit-shown)) { items.append(line(row, Boolean(needle) || name === '最近')); shown++; }
      block.append(el('h3', 'toc-when', part.label), items); list.append(block);
    }
    if (!total) list.append(el('p', 'toc-none', needle ? '没找到“'+needle+'”' : '这一页还空着'));
    else if (total > shown) list.append(button('toc-next', '往后翻，还有 '+(total-shown)+' 份', () => { all = true; draw(); }));
  }
  function pick(next, focus) {
    name = next; all = false; try { localStorage.setItem('ftab', next); } catch (_) {}
    if (filter) filter.value = '';
    draw(); if (focus) box.querySelector('[data-shelf="'+CSS.escape(next)+'"]').focus();
  }
  function build(host) {
    box = host; box.replaceChildren(); filter = document.getElementById('file-filter');
    try { const saved = localStorage.getItem('ftab'); if (saved) name = saved; } catch (_) {}
    const tabs = el('div', 'toc-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', '报告分类');
    const sheet = el('div', 'toc-sheet'), find = el('label', 'toc-find'), list = el('div', 'toc-list'); list.id = 'toc-list'; list.setAttribute('role', 'tabpanel');
    if (filter) { filter.placeholder = '找一份，旧的也能搜到'; filter.setAttribute('aria-controls', 'toc-list'); filter.oninput = () => { all = false; draw(); }; find.append(filter); }
    sheet.append(find, list); box.append(tabs, sheet);
  }
  function render(host, next) {
    if (box !== host || !host.querySelector('.toc-sheet')) build(host);
    rows = entries(next); const today = now();
    for (const row of rows) { row.day = day(row, today); row.shelf = shelf(row); row.name = clean(row.title); row.text = [row.title, row.shelf, row.path.split(/[\\/]/).pop(), ...row.kids.map(k => k.title)].join(' ').toLocaleLowerCase(); }
    const have = shelves(rows); if (!have.includes(name)) name = '最近';
    const tabs = box.querySelector('.toc-tabs'), held = tabs.contains(document.activeElement);
    tabs.replaceChildren(...have.map(s => { const tab = button('toc-tab', s, () => pick(s)); tab.dataset.shelf = s; tab.setAttribute('role', 'tab'); tab.setAttribute('aria-controls', 'toc-list'); return tab; }));
    tabs.onkeydown = event => {
      const at = have.indexOf(name), to = {ArrowLeft:at-1, ArrowRight:at+1, Home:0, End:have.length-1}[event.key];
      if (to != null) { event.preventDefault(); pick(have[(to+have.length)%have.length], true); }
    };
    draw(); if (held) tabs.querySelector('[data-shelf="'+CSS.escape(name)+'"]').focus({preventScroll:true});
  }
  return {day, clean, shelf, shelves, pages, entries, open, render, SHELVES};
})();
if (typeof module === 'object' && module.exports) module.exports = FileIndex; else window.FileIndex = FileIndex;
