/* Existing paper wall, with owner-authored notes, take-down-and-enlarge details, and instant reversible tear. */
(() => {
  'use strict';
  const nodes=new Map(), busy=new Set(), pendingTears=new Set(), requests=new Map(), picks=new Map();
  let config={},lastKey='',rawTodo=[],rawDone=[],lifted=null,undoBar,undoTimer,refreshTimer,announcementTimer;
  const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n;};
  const uuid=()=>crypto.randomUUID();
  const timeLabel=value=>new Date(value).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit',hour12:false});
  async function send(payload) {
    // A lost response can be retried without posting the same reply twice.
    const retryKey=JSON.stringify([payload.op,payload.id,payload.text]);
    if(payload.client_id){payload.client_id=requests.get(retryKey)||payload.client_id;requests.set(retryKey,payload.client_id);}
    const response=await fetch('/api/todo/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data=await response.json();if(!response.ok)throw Error(data.error||'请重试保存。');requests.delete(retryKey);return data;
  }
  function announce(text) {
    let n=document.getElementById('note-announcement');
    if(!n){n=make('div','note-announcement');n.id='note-announcement';n.setAttribute('role','status');document.body.append(n);}
    clearTimeout(announcementTimer);
    n.textContent=text;
    announcementTimer=setTimeout(()=>n.remove(),4000);
  }
  function scheduleRefresh(delay=1200) {
    clearTimeout(refreshTimer);
    refreshTimer=setTimeout(()=>{if(!busy.size&&!pendingTears.size)config.refresh?.();},delay);
  }
  function showUndo(opState) {
    clearTimeout(undoTimer);undoBar?.remove();
    const bar=undoBar=make('aside','note-undo');bar.setAttribute('role','status');
    const button=make('button','note-undo-link','撤回');button.type='button';
    bar.append(make('span','','已撕掉 · '),button);document.body.append(bar);
    opState.bar=bar;opState.button=button;
    button.onclick=async()=>{
      if(opState.undoRequested)return;
      opState.undoRequested=true;button.disabled=true;
      clearTimeout(undoTimer);bar.remove();
      pendingTears.delete(opState.noteId);
      const node=nodes.get(opState.noteId);
      if(node)node.classList.remove('note-tearing');
      if(!rawTodo.some(r=>r.note_id===opState.noteId)){
        const next=rawTodo.slice();
        next.splice(Math.min(opState.index,next.length),0,opState.row);
        rawTodo=next;
      }
      paint();
      if(opState.token){
        try{
          const data=await send({op:'undo',token:opState.token});
          rawTodo=data.todo||[];rawDone=data.todo_done||[];paint();scheduleRefresh(600);
        }catch(e){announce(e.message);scheduleRefresh(100);}
      }
    };
    undoTimer=setTimeout(()=>{if(undoBar===bar)bar.remove();},5000);
  }
  async function tear(node,row) {
    if(!row||busy.has(row.note_id)||pendingTears.has(row.note_id))return;
    clearTimeout(refreshTimer);
    busy.add(row.note_id);node.setAttribute('aria-busy','true');
    const idx=Math.max(0,rawTodo.findIndex(r=>r.note_id===row.note_id));
    const opState={noteId:row.note_id,row,index:idx,token:null,undoRequested:false,failed:false,bar:null,button:null};
    // Instant frame-0 visual response + immediate badge & undo bar update.
    node.classList.add('note-tearing');
    const remainCount=rawTodo.filter(r=>r.note_id!==row.note_id&&!pendingTears.has(r.note_id)).length;
    const badge=document.getElementById('todo-n');if(badge)badge.textContent=remainCount||'';
    showUndo(opState);
    const removeTimer=setTimeout(()=>{
      if(!opState.failed&&!opState.undoRequested){
        pendingTears.add(row.note_id);
        paint();
      }
    },175);
    try {
      const result=await send({op:'done',id:row.note_id,client_id:uuid()});
      clearTimeout(removeTimer);
      if(opState.undoRequested){
        try{
          const restored=await send({op:'undo',token:result.undo_token});
          rawTodo=restored.todo||[];rawDone=restored.todo_done||[];
        }catch(err){announce(err.message);scheduleRefresh(100);}
        pendingTears.delete(row.note_id);paint();
      }else{
        opState.token=result.undo_token;
        rawTodo=result.todo||[];rawDone=result.todo_done||[];
        pendingTears.delete(row.note_id);paint();
        if(undoBar===opState.bar){
          clearTimeout(undoTimer);
          undoTimer=setTimeout(()=>{if(undoBar===opState.bar)opState.bar.remove();},Math.max(600,result.undo_until*1000-Date.now()));
        }
        scheduleRefresh(1400);
      }
    } catch(e){
      clearTimeout(removeTimer);
      opState.failed=true;
      pendingTears.delete(row.note_id);
      node.classList.remove('note-tearing');
      if(undoBar===opState.bar)opState.bar.remove();
      paint();
      announce(e.message);
    }
    finally{busy.delete(row.note_id);node.removeAttribute('aria-busy');if(!pendingTears.has(row.note_id))node.classList.remove('note-tearing');}
  }
  async function schedule(node,row) {
    if(busy.has(row.note_id))return;
    busy.add(row.note_id);node.setAttribute('aria-busy','true');
    try {
      const result=await send({op:'schedule',id:row.note_id,client_id:uuid()});
      render(result.todo,result.todo_done,config);config.refresh?.();announce('已放进今天，等助手排时间。');
    }catch(error){announce(error.message);}
    finally{busy.delete(row.note_id);node.removeAttribute('aria-busy');}
  }
  function menu(node,row) {
    let action;
    const dialog=make('dialog','note-menu');dialog.setAttribute('aria-label','便利贴操作');
    const detail=make('button','','查看详情'),reply=make('button','','回一句'),today=make('button','','放进今天'),cancel=make('button','','取消');
    for(const button of [detail,reply,today,cancel])button.type='button';
    dialog.append(detail,reply,today,cancel);document.body.append(dialog);
    const close=()=>dialog.close();
    detail.onclick=()=>{action=()=>lift(node,node._noteRow||row);close();};
    reply.onclick=()=>{action=()=>write(node,node._noteRow||row);close();};
    today.onclick=()=>{action=()=>schedule(node,node._noteRow||row);close();};
    cancel.onclick=close;
    dialog.addEventListener('close',()=>{dialog.remove();if(action)action();else if(node.isConnected)node.focus({preventScroll:true});});
    dialog.onclick=event=>{if(event.target===dialog){const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)close();}};
    dialog.showModal();
  }
  function attachToday(card) {
    card.classList.add('note-today-drop');
    const accepts=event=>Array.from(event.dataTransfer?.types||[]).includes('application/x-board-note');
    card.addEventListener('dragover',event=>{if(accepts(event)){event.preventDefault();event.dataTransfer.dropEffect='move';card.classList.add('note-drop-active');}});
    card.addEventListener('dragleave',event=>{if(!card.contains(event.relatedTarget))card.classList.remove('note-drop-active');});
    card.addEventListener('drop',event=>{
      card.classList.remove('note-drop-active');if(!accepts(event))return;event.preventDefault();
      const id=event.dataTransfer.getData('application/x-board-note'),node=nodes.get(id),row=node?._noteRow;
      if(row)schedule(node,node._noteRow||row);
    });
  }
  let noteDragActive = false;
  document.addEventListener('dragover', event => {
    if (!noteDragActive) return;
    const zone = 90, h = window.innerHeight, y = event.clientY;
    const speed = y < zone ? -Math.ceil((zone - y) * 0.5) : y > h - zone ? Math.ceil((y - (h - zone)) * 0.5) : 0;
    if (speed) window.scrollBy({top: speed, behavior: 'instant'});
  });
  document.addEventListener('dragend',()=>{
    noteDragActive = false;
    document.body.classList.remove('note-dragging');
    document.querySelectorAll('.note-drop-active').forEach(card=>card.classList.remove('note-drop-active'));
  });
  function comments(node,row) {
    let host=node.querySelector('.note-replies');
    if(!host){host=make('div','note-replies');node.insertBefore(host,node.querySelector('.note-actions'));}
    const key=JSON.stringify(row.note_replies||[]);if(host.dataset.key===key)return;
    host.dataset.key=key;host.replaceChildren();
    for(const reply of row.note_replies||[]){
      const line=make('div','note-reply');line.append(make('span','',reply.text),make('time','',timeLabel(reply.at)));host.append(line);
    }
  }
  /* A full-width character is as wide as two letters; Latin text is cut between words. */
  const wide = c => c.codePointAt(0) > 0x2e7f ? 2 : 1, span = text => Array.from(text).reduce((n, c) => n + wide(c), 0);
  function shorten(text, room) {
    if (span(text) <= room) return text;
    let out = '', used = 0;
    for (const c of text) { used += wide(c); if (used > room - 2) break; out += c; }
    return (/[\w'’]$/.test(out) ? out.replace(/\s+[\x21-\x7e’]+$/, '') : out).trimEnd() + '…';
  }
  function shortTitle(row) {
    if (row.short_title) return row.short_title;
    const raw = String(row.what || '').trim(), cut = raw.split(/[：:。；;]/)[0];
    if (span(raw) <= 56) return raw;
    return span(cut) >= 12 && span(cut) <= 52 ? cut : shorten(raw, 54);
  }
  function shortHow(row) {
    const raw = String(row.brief || row.how || '').trim();
    if (!raw) return '';
    const first = raw.split(/[；;。]/)[0].trim();
    return shorten(first, 104);
  }
  function stripBatchTicketCode(text) {
    return String(text || '').replace(/\[?#?\bT\d+\b\]?\s*[·:：|-]?\s*/gi, '').trim();
  }
  async function submitBatchAction(body) {
    const res = await fetch(body.endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || '提交失败');
    rawTodo = rawTodo.filter(row => row.note_id !== body._dom_note_id);
    await putBack('filed');
    paint();
    config.refresh?.();
    return data;
  }
  function renderBatchSection(panel, row, onSubmit) {
    if (!panel || !row) return null;
    const kind = row.note_kind;
    if (kind !== 'replenish_batch' && kind !== 'dream_tidy' && kind !== 'stop_loss') return null;
    const noteKey = String(row.id || row.note_id || '');
    const wrap = make('div', 'note-batch-box');
    const isDone = Boolean(row.done || row.status === 'done');
    const errNode = make('div', 'note-batch-err');
    errNode.hidden = true;
    const showErr = err => { errNode.textContent = err?.message || '提交失败'; errNode.hidden = false; };

    if (kind === 'stop_loss') {
      const cdText = row.cooldown_until ? '冷却保护至 ' + String(row.cooldown_until).replace('T', ' ').slice(0, 16) : '冷却保护生效中';
      wrap.append(make('div', 'note-cooldown-pill', cdText));
      const btn = make('button', 'note-batch-btn', '知悉并保持冷却');
      btn.type = 'button'; btn.disabled = isDone;
      btn.addEventListener('click', async e => {
        e.stopPropagation(); errNode.hidden = true; btn.disabled = true;
        try { await onSubmit({endpoint: '/api/todo/batch-decide', note_id: noteKey, _dom_note_id: row.note_id, note_kind: 'stop_loss', cooldown_until: row.cooldown_until || null}); }
        catch (err) { btn.disabled = false; showErr(err); }
      });
      wrap.append(errNode, btn); panel.append(wrap); return wrap;
    }

    if (kind === 'replenish_batch' && row.diff_card) {
      const dc = row.diff_card, card = make('div', 'note-diff-card');
      const pairs = [['假设', dc.hypothesis], ['证伪', dc.falsification], ['改动', dc.changes], ['预检', [dc.total_gpu_hours ? dc.total_gpu_hours + 'h' : '', dc.dry_run_summary].filter(Boolean).join(' · ')]];
      for (const [k, v] of pairs) {
        if (!v) continue;
        const line = make('div', 'note-diff-row');
        line.append(make('span', 'note-diff-key', k), make('span', 'note-diff-val', String(v)));
        card.append(line);
      }
      wrap.append(card);
    }

    const items = Array.isArray(row.items) ? row.items : [];
    const kept = picks.get(rowKey(row)) || new Map();
    const state = items.map((it, idx) => {
      const id = String(it.item_id || it.id || idx), aged = Number.isFinite(it.age_days);
      const label = stripBatchTicketCode(it.label || it.title || '');
      return {
        id,
        label: aged ? label.replace(/（已滞留\s*[\d.]+\s*天）$/, '') : label,
        age: aged ? '滞留 ' + Math.round(it.age_days) + ' 天' : '',
        checked: it.checked !== false,
        reason: String(it.reject_reason || ''),
        checkbox: null,
        reasonInput: null,
        ...kept.get(id),
      };
    });
    const keep = () => picks.set(rowKey(row), new Map(state.map(s => [s.id, {checked: s.checked, reason: s.reason}])));
    const head = make('div', 'note-batch-head'), countLabel = make('span', 'note-batch-count'), toggleBtn = make('button', 'note-batch-toggle');
    toggleBtn.type = 'button'; toggleBtn.disabled = isDone || state.length === 0;
    head.append(countLabel, toggleBtn); wrap.append(head);

    const list = make('div', 'note-batch-list');
    for (const entry of state) {
      const itemWrap = make('div', 'note-batch-item'); itemWrap.style.setProperty('--j', wobble(entry.label));
      const labelNode = make('label', 'note-batch-label'), cb = document.createElement('input');
      cb.type = 'checkbox'; cb.checked = entry.checked; cb.disabled = isDone; entry.checkbox = cb;
      labelNode.append(cb, make('span', 'note-batch-text', entry.label));
      if (entry.age) labelNode.append(make('span', 'note-batch-age', entry.age));
      itemWrap.append(labelNode);
      if (kind === 'replenish_batch') {
        const rInput = make('input', 'note-item-reason');
        rInput.type = 'text'; rInput.placeholder = '该项单独拒绝理由（可选，留空用下方公共理由）';
        rInput.value = entry.reason; rInput.disabled = isDone; entry.reasonInput = rInput;
        rInput.addEventListener('input', () => { entry.reason = rInput.value; keep(); });
        itemWrap.append(rInput);
      }
      cb.addEventListener('change', () => { entry.checked = cb.checked; keep(); syncUI(); });
      list.append(itemWrap);
    }
    wrap.append(list);

    const rejectBox = make('div', 'note-batch-reject'), defaultInput = make('input', 'note-batch-input');
    defaultInput.type = 'text'; defaultInput.placeholder = '未勾选项公共拒绝理由（存在未勾选项时必填，防重复提议）';
    defaultInput.disabled = isDone; rejectBox.append(defaultInput);
    if (kind === 'replenish_batch') wrap.append(rejectBox);

    const submitBtn = make('button', 'note-batch-btn');
    submitBtn.type = 'button'; submitBtn.disabled = isDone;
    wrap.append(errNode, submitBtn);

    function syncUI() {
      const checkedCount = state.filter(s => s.checked).length;
      const allChecked = state.length > 0 && checkedCount === state.length;
      countLabel.textContent = '已选 ' + checkedCount + ' / ' + state.length;
      toggleBtn.textContent = allChecked ? '全不选' : '全选';
      for (const s of state) if (s.reasonInput) s.reasonInput.hidden = s.checked;
      rejectBox.hidden = kind !== 'replenish_batch' || allChecked;
      if (allChecked) errNode.hidden = true;
      submitBtn.textContent = kind === 'replenish_batch' ? '确认放行所选（' + checkedCount + '/' + state.length + '）' : '归档所选';
    }
    toggleBtn.addEventListener('click', e => {
      e.stopPropagation();
      const nextVal = !state.every(s => s.checked);
      for (const s of state) { s.checked = nextVal; if (s.checkbox) s.checkbox.checked = nextVal; }
      keep(); syncUI();
    });
    submitBtn.addEventListener('click', async e => {
      e.stopPropagation(); errNode.hidden = true;
      const approvedIds = state.filter(s => s.checked).map(s => s.id);
      if (kind === 'dream_tidy') {
        submitBtn.disabled = true;
        try { await onSubmit({endpoint: '/api/todo/tidy-archive', note_id: noteKey, _dom_note_id: row.note_id, note_kind: 'dream_tidy', item_ids: approvedIds}); }
        catch (err) { submitBtn.disabled = false; showErr(err); }
        return;
      }
      const commonReason = defaultInput.value.trim(), rejectReasons = {};
      for (const s of state) {
        if (s.checked) continue;
        const reason = s.reason.trim() || commonReason;
        if (!reason) {
          errNode.textContent = '存在未勾选的候选实验，请填写公共或逐项拒绝理由。';
          errNode.hidden = false;
          (commonReason ? s.reasonInput : defaultInput)?.focus();
          return;
        }
        rejectReasons[s.id] = reason;
      }
      submitBtn.disabled = true;
      try { await onSubmit({endpoint: '/api/todo/batch-decide', note_id: noteKey, _dom_note_id: row.note_id, note_kind: 'replenish_batch', approved_item_ids: approvedIds, reject_reasons: rejectReasons, default_reject_reason: commonReason}); }
      catch (err) { submitBtn.disabled = false; showErr(err); }
    });
    syncUI(); panel.append(wrap); return wrap;
  }
  const calm = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
  const rowKey = row => String(row.id || row.what || row.note_id);
  const wobble = text => { let h = 7; for (const c of text) h = (h * 31 + c.codePointAt(0)) | 0; return (h >>> 0) % 201 / 100 - 1; };  // the slant comes from the words, so a refresh never moves it
  const contentStamp = row => JSON.stringify({...row, note_id: 0, note_replies: 0});
  function copyRef(row) {
    const refId = row.task ? '#' + row.task : (row.note_id ? '#note:' + String(row.note_id).slice(0, 8) : '');
    const text = row.copy_ref || ('[' + (refId ? refId + ' | ' : '') + shortTitle(row) + ']');
    return BoardIdentity.refButton(text, '复制精准引用，粘贴到讨论室指代这条便利贴', {label: '复制引用：' + shortTitle(row)});
  }
  function fillSheet(row) {
    const {sheet, body, scroll, aside, tab, foot} = lifted, tops = [body.scrollTop, scroll.scrollTop], main = make('div', 'note-sheet-main');
    const spots = () => [...body.querySelectorAll('a,button,input')], at = spots().indexOf(document.activeElement);
    const tags = make('div', 'note-sheet-tags'), title = make('h3', 'note-sheet-title', shortTitle(row));
    title.id = 'note-sheet-title'; tab.textContent = row.project || row.line || '';
    if (row.when) tags.append(make('span', 'todo-when ' + config.whenClass(row.when), row.when));
    scroll.replaceChildren(tags, title);
    if (row.brief) scroll.append(make('p', 'note-sheet-brief', row.brief));
    const batch = renderBatchSection(main, row, submitBatchAction);
    const fields = [['详细说明', row.detail || (shortTitle(row) !== row.what ? row.what : '')], ['为什么要做', row.why], ['参考做法', row.how], ['决策参考', row.decision || row.options]]
      .filter(([, value]) => Array.isArray(value) ? value.length : value);
    const written = list => {
      const box = make('dl', 'note-sheet-fields');
      for (const [label, value] of list) {
        const item = make('div', 'note-sheet-field'), val = make('dd');
        if (Array.isArray(value)) {
          const ul = make('ul');
          for (const v of value) ul.append(make('li', '', String(v)));
          val.append(ul);
        } else val.append(config.linkOrText ? config.linkOrText(String(value)) : document.createTextNode(String(value)));
        val.firstElementChild?.classList.remove('muted');
        item.append(make('dt', '', label), val); box.append(item);
      }
      return list.length ? [box] : [];
    };
    // The scrap beside the note: with a checklist it carries every explanation, otherwise the reason and the decision notes.
    const side = fields.filter(([label]) => batch || label === '为什么要做' || label === '决策参考');
    if (!batch && side.length === fields.length) side.shift();
    main.append(...written(fields.filter(f => !side.includes(f)))); aside.replaceChildren(...written(side));
    if (main.childElementCount) scroll.append(main);
    else if (!row.brief) scroll.append(make('p', 'note-sheet-brief', '就这一句，没有别的说明。'));
    scroll.append(make('div', 'note-replies'));
    sheet.classList.toggle('has-batch', Boolean(batch));
    foot.querySelector('.ref-copy-btn')?.remove(); foot.prepend(copyRef(row));
    lifted.stamp = contentStamp(row);
    [body.scrollTop, scroll.scrollTop] = tops; if (at >= 0) spots()[at]?.focus({preventScroll: true});
  }
  // The words on the wall travel with the sheet, together with their computed look.
  function wallFace(node) {
    const face = make('div', 'note-lift-face'), w = node.offsetWidth, h = node.offsetHeight;
    for (const part of node.querySelectorAll(':scope>.todo-top,:scope>.note-returned,:scope>.todo-how')) {
      const copy = part.cloneNode(true), to = [copy, ...copy.querySelectorAll('*')];
      [part, ...part.querySelectorAll('*')].forEach((el, i) => {
        const look = getComputedStyle(el);
        for (const name of look) to[i].style.setProperty(name, look.getPropertyValue(name));
        to[i].style.visibility = 'visible';
      });
      face.append(copy);
    }
    face.setAttribute('aria-hidden', 'true');
    face.style.cssText = `width:${w}px;height:${h}px;margin:${-h / 2}px 0 0 ${-w / 2}px;padding:${getComputedStyle(node).padding}`;
    return face;
  }
  // Four layers move together so none is stretched: sheet (place and slant), paper (size), tape, and the face that was on the wall.
  const leanOf = el => { const m = new DOMMatrix(getComputedStyle(el).transform); return Math.atan2(m.b, m.a) * 180 / Math.PI; };
  function flight(it) {
    const {node, sheet, scroll} = it, px = parseFloat, W = node.offsetWidth, H = node.offsetHeight, rest = leanOf(sheet);
    sheet.style.transform = 'none';  // measure it straight
    const wall = node.getBoundingClientRect(), big = sheet.getBoundingClientRect(), bw = big.width, bh = big.height;
    const x = wall.left + wall.width / 2 - big.left - bw / 2, y = wall.top + wall.height / 2 - big.top - bh / 2;
    const turn = px(getComputedStyle(node).getPropertyValue('--wall-rot')) || 0;
    const tape = getComputedStyle(node, '::before'), tilt = new DOMMatrix(tape.transform), tw = px(tape.width), th = px(tape.height);
    const tx = px(tape.left) + tw / 2 + tilt.e - W / 2, ty = px(tape.top) + th / 2 + tilt.f - H / 2, ta = Math.atan2(tilt.b, tilt.a);
    const bx = it.tape.offsetLeft + it.tape.offsetWidth / 2 - bw / 2, by = it.tape.offsetTop + it.tape.offsetHeight / 2 - bh / 2;
    const small = node.querySelector('.todo-what'), title = scroll.querySelector('.note-sheet-title'), at = title.getBoundingClientRect();
    const zoom = px(getComputedStyle(title).fontSize) / px(getComputedStyle(small).fontSize);
    const fx = at.left - big.left - bw / 2 - zoom * (small.offsetLeft - W / 2), fy = Math.max(at.top - big.top, 34) - bh / 2 - zoom * (small.offsetTop - H / 2);
    sheet.style.transform = '';
    return {
      lean: turn < 0 ? -1 : 1,
      flat: {sheet: `translate(0px,0px) rotate(${rest}deg)`, paper: 'scale(1,1)', tape: 'translate(0px,0px) rotate(-2.5deg) scale(1,1)', face: `translate(${fx}px,${fy}px) scale(${zoom})`},
      near: (lean, grow, rise) => ({  // a pose next to the wall: slant, size, distance
        sheet: `translate(${x}px,${y - rise}px) rotate(${turn + lean}deg)`, paper: `scale(${W * grow / bw},${H * grow / bh})`,
        tape: `translate(${tx * grow - bx}px,${ty * grow - by}px) rotate(${ta}rad) scale(${tw * grow / 122},${th * grow / 28})`, face: `translate(0px,0px) scale(${grow})`}),
    };
  }
  // Wait for the animation; in a hidden tab it never runs, so finish it on time.
  function landed(moves, duration) {
    clearTimeout(moves.due); moves.due = setTimeout(() => moves.forEach(m => { if (m.playState === 'running') m.finish(); }), duration + 300);
    return Promise.all(moves.map(m => m.finished)).catch(() => {});
  }
  function play(it, duration, steps, ink) {
    it.face?.remove(); it.sheet.append(it.face = wallFace(it.node));
    const time = {duration, fill: 'both'}, moves = [['sheet'], ['paper'], ['inner', 'paper'], ['tape'], ['face']].map(([part, like = part]) =>
      it[part].animate(steps.map(([pose, offset, easing]) => ({transform: pose[like], offset, easing})), time));
    const fade = (part, from, to, start, end) => it[part].animate([{opacity: from}, {opacity: from, offset: start}, {opacity: to, offset: end}, {opacity: to}], time);
    it.moving = [...moves, fade('face', ...ink.face), fade('inner', ...ink.inner), it.leaf.animate({backgroundColor: ink.leaf}, time)];
    if (ink.scrap) it.moving.push(it.aside.animate([{opacity: 0, translate: '26px -18px', rotate: '7deg'}, {opacity: 0, translate: '26px -18px', rotate: '7deg', offset: ink.scrap, easing: 'cubic-bezier(.3,1.3,.5,1)'}, {opacity: 1, translate: '0px 0px', rotate: '0deg'}], time));
    return landed(it.moving, duration);
  }
  function flyOut(it) {  // peel it off, then bring it to the middle
    const f = flight(it), small = 'var(--note-paper)', full = getComputedStyle(it.leaf).backgroundColor;
    return play(it, 620, [[f.near(0, 1, 0), 0, 'cubic-bezier(.4,0,.6,1)'], [f.near(5 * f.lean, 1.07, 12), .22, 'cubic-bezier(.22,1,.36,1)'], [f.flat, 1]],
      {face: [1, 0, .36, .54], inner: [0, 1, .38, .62], leaf: [small, small, full], scrap: .6}).then(() => {
      if (it.leaving) return;
      it.moving.forEach(m => m.cancel()); it.moving = null; it.face.remove();
    });
  }
  function flyHome(it, how) {
    if (it.moving && !how) { it.moving.forEach(m => m.reverse()); return landed(it.moving, 620); }  // changed your mind half way: go back the same path
    it.moving?.forEach(m => m.cancel()); it.face?.remove();
    if (how) return landed([it.sheet.animate([{transform: `rotate(${leanOf(it.sheet)}deg)`, opacity: 1}, {transform: 'translate(10px,90px) rotate(4deg) scale(.86)', opacity: 0}],  // filed away: it leaves instead of going back
      {duration: 260, easing: 'cubic-bezier(.5,0,.8,.4)', fill: 'forwards'})], 260);
    const f = flight(it), small = 'var(--note-paper)', full = getComputedStyle(it.leaf).backgroundColor;
    return play(it, 420, [[f.flat, 0, 'cubic-bezier(.5,0,.3,1)'], [f.near(2 * f.lean, 1.12, 8), .76, 'ease-in'], [f.near(0, 1.04, 0), 1]],
      {face: [0, 1, .1, .34], inner: [1, 0, 0, .26], leaf: [full, small, small]});
  }
  function lift(node, row) {
    if (lifted || busy.has(row.note_id) || pendingTears.has(row.note_id)) return;
    const dialog = make('dialog', 'note-lift'), sheet = make('div', 'note-sheet'), paper = make('div', 'note-sheet-paper'), tape = make('div', 'note-sheet-tape');
    const leaf = make('i', 'note-leaf'); paper.append(make('i', 'note-shade'), make('i', 'note-edge'), leaf, make('i', 'note-curl'));
    const inner = make('div', 'note-sheet-inner'), body = make('div', 'note-sheet-body'), scroll = make('div', 'note-sheet-scroll'), aside = make('aside', 'note-sheet-aside'), tab = make('span', 'note-sheet-tab');
    const foot = make('div', 'note-sheet-foot'), reply = make('button', 'note-reply-trigger', '✎ 回一句'), back = make('button', 'note-stick-back', '贴回去');
    // Paper, ink and tape are read from the note on the wall, so every theme works.
    const note = getComputedStyle(node), strip = getComputedStyle(node, '::before');
    sheet.style.setProperty('--note-paper', note.backgroundColor); sheet.style.setProperty('--note-ink', note.color);
    sheet.style.setProperty('--note-tape', `${strip.backgroundImage},linear-gradient(${strip.backgroundColor},${strip.backgroundColor})`);
    const turn = parseFloat(note.getPropertyValue('--wall-rot')) || 1;  // keep a little of the original slant
    sheet.style.setProperty('--lean', (Math.sign(turn) * (1.1 + .2 * wobble(rowKey(row)))).toFixed(2) + 'deg');
    const it = lifted = {id: row.note_id, key: rowKey(row), node, dialog, sheet, paper, leaf, tape, inner, tab, body, scroll, aside, foot, leaving: false};
    dialog.setAttribute('aria-labelledby', 'note-sheet-title'); scroll.tabIndex = -1; scroll.autofocus = true;  // arrow and page keys scroll the sheet
    reply.type = back.type = 'button';
    reply.onclick = () => write(sheet, it.node._noteRow); back.onclick = () => putBack();
    foot.append(reply, make('div', 'note-write-slot'), back); body.append(scroll, aside); inner.append(tab, body, foot); sheet.append(paper, inner, tape); dialog.append(sheet);
    fillSheet(row); comments(sheet, row);
    const draft = node.querySelector('.note-write'); if (draft) foot.querySelector('.note-write-slot').append(draft);  // an unfinished reply travels with the sheet
    // A click outside puts the note back; dragging a text selection out of the sheet does not.
    let outside = false;
    dialog.addEventListener('pointerdown', e => { outside = e.target === dialog; });
    dialog.addEventListener('click', e => { if (outside && e.target === dialog && !it.moving) putBack(); });
    dialog.addEventListener('cancel', e => { e.preventDefault(); putBack(); });
    dialog.addEventListener('close', () => settle(it));
    document.body.append(dialog); dialog.showModal();
    dialog.getAnimations().forEach(a => a.cancel());  // the peel replaces the round opening other dialogs have
    node.classList.add('note-lifted');
    if (!calm()) flyOut(it);
  }
  async function putBack(how) {
    const it = lifted; if (!it || it.leaving) return;
    it.leaving = true; it.dialog.classList.add('is-leaving');
    if (!calm()) await flyHome(it, how);
    settle(it, how);
  }
  function settle(it, how) {
    if (lifted !== it) return;
    lifted = null;
    const draft = it.sheet.querySelector('.note-write');
    if (draft?.querySelector('input').value.trim() && !it.node.querySelector('.note-write')) it.node.append(draft);  // an unsent reply goes back to the wall
    it.node.classList.remove('note-lifted');
    if (it.dialog.open) it.dialog.close();
    it.dialog.remove();
    if (how || !it.node.isConnected) return;
    it.node.querySelector('.note-detail-trigger')?.focus({preventScroll: true});
    if (!calm()) it.node.animate([{scale: '1.04'}, {scale: '.985', offset: .55}, {scale: '1'}], {duration: 240, easing: 'ease-out'});
  }
  // After a refresh: keep holding the same note, or let it go when it was settled elsewhere.
  function syncLift() {
    const it = lifted; if (!it || it.leaving) return;
    const row = rawTodo.find(r => r.note_id === it.id) || rawTodo.find(r => rowKey(r) === it.key), node = row && nodes.get(row.note_id);
    if (!node || pendingTears.has(row.note_id)) { announce('这张已经处理掉了。'); putBack('gone'); return; }
    if (it.node !== node) { it.node.classList.remove('note-lifted'); it.node = node; it.id = row.note_id; }
    node.classList.add('note-lifted');
    if (contentStamp(row) !== it.stamp) fillSheet(row);
    comments(it.sheet, row);
  }
  function write(node,row) {
    if(node.querySelector('.note-write')){node.querySelector('input').focus();return;}
    const form=make('form','note-write'),input=make('input'),status=make('span','note-write-status');
    const bar=make('div','note-write-bar'),count=make('span','note-write-count','0/40'),cancel=make('button','note-write-cancel','取消'),ok=make('button','note-write-send','发送');
    cancel.type='button';ok.type='submit';
    input.type='text';input.maxLength=40;input.placeholder='写一句…';input.autocomplete='off';
    input.setAttribute('aria-label','回复便利贴：'+row.what);status.setAttribute('role','status');
    bar.append(count,cancel,ok);form.append(input,bar,status);(node.querySelector('.note-write-slot')||node).append(form);input.focus();
    const close=()=>{form.remove();node.querySelector('.note-reply-trigger')?.focus();};
    input.oninput=()=>{const n=Array.from(input.value).length;count.textContent=n+'/40';count.classList.toggle('full',n>=40);};
    cancel.onclick=close;
    form.addEventListener('focusout',()=>setTimeout(()=>{if(form.isConnected&&!form.contains(document.activeElement)&&!input.value.trim())close();},120));
    input.onkeydown=e=>{if(e.isComposing&&e.key==='Enter'){e.preventDefault();return;}if(e.key==='Escape'){e.preventDefault();close();}};
    form.onsubmit=async e=>{
      e.preventDefault();e.stopPropagation();const text=input.value.trim();
      if(!text||input.disabled)return;
      if(Array.from(text).length>40){status.textContent='最多40字';return;}
      input.disabled=true;status.textContent='';
      try {const result=await send({op:'reply',id:row.note_id,text,client_id:uuid()});form.remove();render(result.todo,result.todo_done,config);config.refresh?.();}
      catch(error){status.textContent=error.message;input.disabled=false;input.focus();}
    };
  }
  function gestures(node,row,corner) {
    let start=null,timer;
    const interactive=target=>target.closest('a,button,input,form');
    node.addEventListener('dblclick',e=>{if(e.target===node&&window.getSelection()?.isCollapsed)write(node,node._noteRow||row);});
    node.addEventListener('keydown',e=>{if(e.target===node&&(e.key==='Enter'||e.key===' ')){e.preventDefault();write(node,node._noteRow||row);}});
    node.addEventListener('pointerdown',e=>{
      if(e.pointerType!=='touch'||interactive(e.target))return;
      start={x:e.clientX,y:e.clientY};timer=setTimeout(()=>{start=null;menu(node,row);},550);
    });
    node.addEventListener('pointermove',e=>{if(start&&Math.hypot(e.clientX-start.x,e.clientY-start.y)>10)clearTimeout(timer);});
    node.addEventListener('pointerup',e=>{
      clearTimeout(timer);if(start&&e.clientX-start.x < -65&&Math.abs(e.clientY-start.y)<40)tear(node,node._noteRow||row);start=null;
    });
    node.addEventListener('pointercancel',()=>{clearTimeout(timer);start=null;});
    let down=null;
    corner.addEventListener('pointerdown',e=>{
      if(e.pointerType==='mouse'&&e.button!==0)return;
      e.stopPropagation();
      down={x:e.clientX,y:e.clientY,id:e.pointerId};
      try{corner.setPointerCapture(e.pointerId);}catch(_){}
    });
    corner.addEventListener('pointerup',e=>{
      if(!down||down.id!==e.pointerId)return;
      const dy=e.clientY-down.y,dist=Math.hypot(e.clientX-down.x,dy);
      down=null;
      if(dist<18||dy>14){e.preventDefault();e.stopPropagation();tear(node,node._noteRow||row);}
    });
    corner.addEventListener('pointercancel',()=>{down=null;});
    corner.addEventListener('click',e=>{
      e.stopPropagation();
      if(e.detail===0||(!busy.has((node._noteRow||row).note_id)&&!pendingTears.has((node._noteRow||row).note_id)))tear(node,node._noteRow||row);
    });
  }
  function card(row) {
    let node=nodes.get(row.note_id);
    const titleText = shortTitle(row);
    const previewHow = shortHow(row);
    if(!node){
      const wc=config.whenClass(row.when||'');node=make('div','todo-item '+wc);node.dataset.noteId=row.note_id;
      const top=make('div','todo-top');top.append(make('span','todo-what',titleText),make('span','todo-when '+wc,row.when||''));node.append(top);
      if(previewHow){const h=make('div','small todo-how');h.textContent=previewHow;node.append(h);}
      if(row.ours)for(const part of node.querySelectorAll('.todo-what,.todo-how'))part.dataset.ui='';      // The board's own words are translated.
      node.dataset.wallText=node.textContent;node.tabIndex=0;node.setAttribute('aria-label',titleText+'，回车写一句');
      const corner=make('button','note-tear');corner.type='button';corner.setAttribute('aria-label','做完并撕掉：'+titleText);corner.title='做完并撕掉';node.append(corner);
      const actions=make('div','note-actions');
      const drag=make('button','note-schedule-drag','⋮⋮');drag.type='button';drag.draggable=true;drag.title='拖进今天';drag.setAttribute('aria-label','拖进今天：'+titleText);
      drag.ondragstart=event=>{noteDragActive=true;document.body.classList.add('note-dragging');event.dataTransfer.setData('application/x-board-note',row.note_id);event.dataTransfer.effectAllowed='move';event.dataTransfer.setDragImage(node,16,16);};
      drag.onclick=()=>schedule(node,node._noteRow||row);
      const detailBtn=make('button','note-detail-trigger','详情');detailBtn.type='button';detailBtn.title='拿下来放大看';detailBtn.setAttribute('aria-haspopup','dialog');detailBtn.setAttribute('aria-label','查看详情：'+titleText);
      detailBtn.onclick=e=>{e.stopPropagation();lift(node,node._noteRow||row);};
      const reply=make('button','note-reply-trigger','✎ 回一句');reply.type='button';reply.setAttribute('aria-label','回复便利贴：'+titleText);reply.onclick=()=>write(node,node._noteRow||row);
      actions.append(drag,detailBtn,reply);node.append(actions);
      gestures(node,row,corner);nodes.set(row.note_id,node);
    }
    node._noteRow=row;
    const wc=config.whenClass(row.when||'');
    const top=node.querySelector('.todo-top');
    const what=top.querySelector('.todo-what'), when=top.querySelector('.todo-when');
    if(what.textContent!==titleText)what.textContent=titleText;
    when.textContent=row.when||'';when.className='todo-when '+wc;
    const oldClass=node.dataset.whenClass||'';
    oldClass.split(/\s+/).filter(Boolean).forEach(c=>node.classList.remove(c));
    wc.split(/\s+/).filter(Boolean).forEach(c=>node.classList.add(c));node.dataset.whenClass=wc;
    let how=node.querySelector('.todo-how');
    if(previewHow){if(!how){how=make('div','small todo-how');top.after(how);}if(how.textContent!==previewHow)how.textContent=previewHow;}else how?.remove();
    node.setAttribute('aria-label',titleText+'，回车写一句');
    node.querySelector('.note-tear').setAttribute('aria-label','做完并撕掉：'+titleText);
    node.querySelector('.note-reply-trigger').setAttribute('aria-label','回复便利贴：'+titleText);
    node.querySelector('.note-detail-trigger').setAttribute('aria-label','查看详情：'+titleText);
    node.querySelector('.note-schedule-drag').setAttribute('aria-label','拖进今天：'+titleText);
    let returned=node.querySelector('.note-returned');
    if(row.returned_yesterday&&!returned){returned=make('span','note-returned','昨天没做');node.querySelector('.todo-top').after(returned);}
    if(!row.returned_yesterday)returned?.remove();
    comments(node,row);return node;
  }
  function paint() {
    const box=document.getElementById('todo-list');if(!box)return;
    const visible=rawTodo.filter(row=>!pendingTears.has(row.note_id));
    const key=JSON.stringify([visible]);if(key===lastKey)return;lastKey=key;
    document.getElementById('todo-n').textContent=visible.length||'';
    const focus=document.activeElement,live=new Set(rawTodo.map(row=>row.note_id));
    for(const id of nodes.keys())if(!live.has(id)&&!pendingTears.has(id))nodes.delete(id);
    const desired=visible.map(card),keep=new Set(desired);
    for(const child of [...box.children])if(!keep.has(child))child.remove();
    desired.forEach((node,i)=>{if(box.children[i]!==node)box.insertBefore(node,box.children[i]||null);});
    if(!visible.length)box.append(make('div','note-none','现在没有要你做的事。'));
    if(focus?.isConnected)focus.focus({preventScroll:true});
    for(const key of picks.keys())if(!rawTodo.some(row=>rowKey(row)===key))picks.delete(key);
    syncLift();
  }
  function render(todo,done,options) {
    config=options||config;
    rawTodo=Array.isArray(todo)?todo:[];
    rawDone=Array.isArray(done)?done:[];
    paint();
  }
  window.TodoNotes={render,attachToday,renderBatchSection};
})();
