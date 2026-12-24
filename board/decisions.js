/* Decisions waiting for the owner stand at the very top; under them, what the cards are running and the newest reports. */
(() => {
  const section = document.getElementById('decide'), box = document.getElementById('decide-body'), runs = document.getElementById('today-runs'), shelf = document.getElementById('latest-reports');
  if (!section) return;
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text != null) node.textContent = text; return node; };
  const button = (cls, text, run) => { const node = el('button', cls, text); node.type = 'button'; node.onclick = run; return node; };
  const own = (tag, cls, text) => { const node = el(tag, cls, text); node.dataset.noI18n = ''; return node; };      // the project's words, never translated
  const drafts = new Map();                      // a half-written note survives a refresh
  let links = [], plan = null, shown = '', shelved = '', carded = '';

  async function choose(row, option, note, buttons, status) {
    buttons.forEach(b => { b.disabled = true; }); status.textContent = '正在保存…';
    try {
      const response = await fetch('/api/decision', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:row.id, option, note}), signal:AbortSignal.timeout(15000)});
      const answer = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(answer.error || '没存上，请重试');
      drafts.delete(row.id); status.textContent = '已保存'; window.dispatchEvent(new CustomEvent('boardrefresh'));
    } catch (error) { status.textContent = error.message || '连接失败，请重试'; }
    finally { buttons.forEach(b => { b.disabled = false; }); }
  }

  /* One card: the question, why it matters, the options with the advice marked, and the background when wanted. */
  function card(row, tape) {
    const sheet = el('article', 'decide-card'), options = el('div', 'decide-opts'), note = el('input', 'decide-note'), status = el('p', 'small muted'), buttons = [];
    sheet.dataset.tape = tape; status.setAttribute('role', 'status');
    sheet.append(own('h3', 'decide-q', row.title)); if (row.why) sheet.append(own('p', 'decide-why', row.why));
    note.placeholder = '想补一句就写在这里（可不填）'; note.setAttribute('aria-label', '补充说明'); note.maxLength = 80; note.value = drafts.get(row.id) || '';
    note.oninput = () => drafts.set(row.id, note.value);
    row.options.forEach((label, index) => {
      const pick = button(index === row.recommend ? 'rec' : null, null, () => choose(row, index, note.value, buttons, status));
      pick.append(own('span', null, label)); if (index === row.recommend) pick.append(el('i', 'decide-rec', '推荐'));
      buttons.push(pick); options.append(pick);
    });
    sheet.append(options, note, status);
    const page = row.page && links.find(link => link.path === row.page);
    if (row.detail || row.task || page) {
      const more = el('details', 'decide-detail'), line = el('p', 'decide-ref'); more.append(el('summary', null, '看依据与详情'));
      if (row.detail) more.append(own('p', null, row.detail));
      if (row.task) line.append(el('span', null, '相关任务 '+row.task));
      if (page) { const open = button('decide-link', '看详情页 →', () => FileIndex.open(page, message => { open.textContent = message; })); line.append(open); }
      if (line.childElementCount) more.append(line); sheet.append(more);
    }
    return sheet;
  }

  function renderDecide(o) {
    const creators = o.decision_policy?.creators || ['Claude', 'GPT', 'Gemini'], open = (o.decisions || []).filter(d => creators.includes(d.by) && !d.acked_at);
    const stamp = JSON.stringify(open); if (stamp === shown) return; shown = stamp;
    const waiting = open.filter(d => d.chosen == null), chosen = open.filter(d => d.chosen != null), rest = waiting.length - 1;
    box.replaceChildren();
    if (waiting.length) box.append(card(waiting[0], rest ? '现在只需要你做一个决定 · 还有 '+rest+' 个' : '现在只需要你做一个决定'));
    if (rest > 0) {
      const more = el('details', 'decide-more'); more.append(el('summary', null, '另外 '+rest+' 个，不急'), ...waiting.slice(1).map(d => card(d, '等你拍板'))); box.append(more);
    }
    for (const row of chosen) {
      const line = el('p', 'decide-chosen');
      line.append(own('span', null, row.title), el('span', null, ' —— 你选了 '), own('b', null, row.options[row.chosen]), el('span', null, '，'), own('span', null, BoardIdentity.name(row.by)), el('span', null, ' 接着办'),
        button(null, '改选', () => line.replaceWith(card(row, '改选'))));
      box.append(line);
    }
  }

  /* What each card is running, read from the project's own queue plan. The plan holds the last measured progress; time moves it on. */
  function cardLine(number) {
    const jobs = plan.jobs.filter(job => job.card === number), job = jobs.find(row => row.state === 'running');
    const next = jobs.filter(row => row.state === 'scheduled').sort((a, b) => Date.parse(a.start) - Date.parse(b.start))[0];
    const line = el('div', 'gpu-card'+(job ? '' : ' idle')), what = el('span', 'gpu-card-job'), used = el('span', 'gpu-card-util'), bar = el('span', 'gpu-card-bar'), fill = el('i');
    let done = 0, words = next ? '可以开跑' : '可以排活'; line.setAttribute('role', 'listitem');
    if (job) {
      const seen = plan.observed_at * 1000, total = job.total_seconds, finish = seen + (total - job.run_elapsed_seconds) * 1000;
      done = total ? Math.max(0, Math.min(99, Math.round(100 * (job.run_elapsed_seconds + (Date.now() - seen) / 1000) / total))) : null;
      words = !total ? '还没量过要多久' : finish < Date.now() ? '预计已过，等新进度' : '整批约 '+EtaView.format(finish).replace('今天 ', '');
      what.append(own('b', null, job.title), BoardIdentity.refButton('['+[job.task && '#'+job.task, job.title].filter(Boolean).join(' | ')+']', '复制引用', {label:'复制引用：'+job.title, hover:true}));
    } else { what.append(el('b', null, '空着')); if (next) what.append(el('span', null, '下一个：'+next.title)); }
    fill.style.width = (done ?? 0)+'%'; bar.append(fill); used.append(bar, el('span', null, done == null ? '—' : done+'%'));
    line.append(el('span', 'gpu-card-no', number+' 号'), what, used, el('span', 'gpu-card-eta', words)); return line;
  }
  function renderCards() {
    runs.hidden = window.BoardSettings?.get().showGpuCards === false || !plan?.jobs?.some(job => job.state !== 'done');
    const stamp = runs.hidden ? '' : JSON.stringify([plan.jobs, plan.observed_at, Math.floor(Date.now() / 60000)]); if (stamp === carded) return; carded = stamp;
    if (runs.hidden) return runs.replaceChildren();
    const sheet = el('div', 'today-runs'), head = el('div', 'report-head'), list = el('div', 'gpu-cards'), all = el('a', null, '看时间表 →'), times = document.getElementById('resource-fold');
    all.href = '#resource-fold'; all.onclick = () => { times.open = true; }; head.append(el('h4', null, '我们的卡在跑什么')); if (times && !times.hidden) head.append(all);
    list.setAttribute('role', 'list'); for (let number = 0; number < plan.cards; number++) list.append(cardLine(number));
    sheet.append(head, list); runs.replaceChildren(sheet);
  }

  function renderReports(o) {
    const reports = (o.recent_reports || []).slice(0, 3), stamp = JSON.stringify(reports); if (stamp === shelved) return; shelved = stamp;
    shelf.replaceChildren(); shelf.hidden = !reports.length; if (!reports.length) return;
    const head = el('div', 'report-head'), all = el('a', null, '全部报告 →'), sheets = el('div', 'report-sheets');
    all.href = '#files'; head.append(el('h4', null, '新报告'), all); shelf.append(head, sheets);
    for (const link of reports) {
      const sheet = button('report-sheet', null, () => FileIndex.open(link, message => { state.textContent = message; }));
      const about = link.available === false ? '文件待补齐' : [link.made?.slice(5), link.minutes && (link.minutes > 60 ? '很长，先看开头' : '约 '+link.minutes+' 分钟读完')].filter(Boolean).join(' · ');
      const state = el('small', null, about), kind = String(link.cat || '');
      sheet.append(el('i', null, kind || '报告'), own('b', null, FileIndex.clean(link.title))); if (link.gist) sheet.append(own('span', null, link.gist));
      sheet.append(state); sheet.disabled = link.available === false; sheets.append(sheet);
    }
  }

  window.addEventListener('overview', event => {
    const o = event.detail.overview || {}; links = (o.links || []).map((link, i) => ({...link, i}));
    plan = o.resource_plan || null; renderDecide(o); renderReports(o); again();
  });
  const again = () => { renderCards(); section.hidden = !box.childElementCount && runs.hidden && shelf.hidden; };
  window.BoardSettings?.onChange(again); setInterval(() => { if (plan && !document.hidden) again(); }, 60000);
})();
