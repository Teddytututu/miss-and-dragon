/* Existing paper wall, with owner-authored notes, collapsible details, and instant optimistic tear. */
(() => {
  'use strict';
  const nodes=new Map(), busy=new Set(), detailOpen=new Set();
  let config={},lastKey='',undoBar,undoTimer,announcementTimer;
  const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n;};
  const uuid=()=>crypto.randomUUID();
  const en=()=>document.documentElement.lang.startsWith('en');
  const tr=(zh,english)=>en()?english:zh;
  const timeLabel=value=>new Date(value).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit'});
  async function send(payload) {
    const response=await fetch('/api/todo/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data=await response.json();if(!response.ok)throw Error(data.error||tr('请重试保存。','Please retry saving.'));return data;
  }
  function announce(text) {
    let n=document.getElementById('note-announcement');
    if(!n){n=make('div','note-announcement');n.id='note-announcement';n.setAttribute('role','status');document.body.append(n);}
    clearTimeout(announcementTimer);
    n.textContent=text;
    announcementTimer=setTimeout(()=>n.remove(),4000);
  }
  function undo(result) {
    if(!result?.undo_token)return;
    clearTimeout(undoTimer);undoBar?.remove();
    undoBar=make('aside','note-undo');undoBar.setAttribute('role','status');
    const button=make('button','note-undo-link',tr('撤回','Undo'));button.type='button';
    undoBar.append(make('span','',tr('已撕掉 · ','Done · ')),button);document.body.append(undoBar);
    button.onclick=async()=>{
      button.disabled=true;
      try {const data=await send({op:'undo',token:result.undo_token});clearTimeout(undoTimer);undoBar.remove();render(data.todo,data.todo_done,config);config.refresh?.();}
      catch(e){announce(e.message);button.disabled=false;}
    };
    const ms=result.undo_until?Math.max(0,result.undo_until*1000-Date.now()):5000;
    undoTimer=setTimeout(()=>undoBar.remove(),ms);
  }
  async function tear(node,row) {
    if(busy.has(row.note_id))return;
    busy.add(row.note_id);node.setAttribute('aria-busy','true');
    node.classList.add('note-tearing');
    const anim=new Promise(resolve=>setTimeout(resolve,260));
    try {
      const [result]=await Promise.all([send({op:'done',id:row.note_id,client_id:uuid()}), anim]);
      render(result.todo,result.todo_done,config);undo(result);config.refresh?.();
    }catch(e){
      node.classList.remove('note-tearing');
      announce(e.message);
    }
    finally{busy.delete(row.note_id);node.removeAttribute('aria-busy');node.classList.remove('note-tearing');}
  }
  async function schedule(node,row) {
    if(busy.has(row.note_id))return;
    busy.add(row.note_id);node.setAttribute('aria-busy','true');
    try {
      const result=await send({op:'schedule',id:row.note_id,client_id:uuid()});
      render(result.todo,result.todo_done,config);config.refresh?.();announce(tr('已放进今天，等助手排时间。','Added to today for scheduling.'));
    }catch(error){announce(error.message);}
    finally{busy.delete(row.note_id);node.removeAttribute('aria-busy');}
  }
  function shortTitle(row) {
    if (row.short_title) return row.short_title;
    const raw = String(row.what || '').trim();
    if (Array.from(raw).length <= 32) return raw;
    const cut = raw.split(/[：:。；;]/)[0];
    if (Array.from(cut).length >= 6 && Array.from(cut).length <= 28) return cut;
    return Array.from(raw).slice(0, 28).join('') + '…';
  }
  function shortHow(row) {
    const raw = String(row.brief || row.how || '').trim();
    if (!raw) return '';
    const first = raw.split(/[；;。]/)[0].trim();
    return Array.from(first).length > 56 ? Array.from(first).slice(0, 54).join('') + '…' : first;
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
    detailOpen.delete(body._dom_note_id || body.note_id);
    config.refresh?.();
    return data;
  }
  function renderBatchSection(panel, row, onSubmit) {
    if (!panel || !row) return null;
    const kind = row.note_kind;
    if (kind !== 'replenish_batch' && kind !== 'dream_tidy' && kind !== 'stop_loss') return null;
    const noteKey = String(row.id || row.note_id || '');
    const wrap = make('section', 'note-batch-box');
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
    const state = items.map((it, idx) => ({
      id: String(it.item_id || it.id || idx),
      label: stripBatchTicketCode(it.label || it.title || ''),
      checked: it.checked !== false,
      reason: String(it.reject_reason || ''),
      checkbox: null,
      reasonInput: null,
    }));
    const head = make('div', 'note-batch-head'), countLabel = make('span', 'note-batch-count'), toggleBtn = make('button', 'note-batch-toggle');
    toggleBtn.type = 'button'; toggleBtn.disabled = isDone || state.length === 0;
    head.append(countLabel, toggleBtn); wrap.append(head);

    const list = make('div', 'note-batch-list');
    for (const entry of state) {
      const itemWrap = make('div', 'note-batch-item'), labelNode = make('label', 'note-batch-label'), cb = document.createElement('input');
      cb.type = 'checkbox'; cb.checked = entry.checked; cb.disabled = isDone; entry.checkbox = cb;
      labelNode.append(cb, make('span', 'note-batch-text', entry.label)); itemWrap.append(labelNode);
      if (kind === 'replenish_batch') {
        const rInput = make('input', 'note-item-reason');
        rInput.type = 'text'; rInput.placeholder = '该项单独拒绝理由（可选，留空用下方公共理由）';
        rInput.value = entry.reason; rInput.disabled = isDone; entry.reasonInput = rInput;
        rInput.addEventListener('input', () => { entry.reason = rInput.value; });
        itemWrap.append(rInput);
      }
      cb.addEventListener('change', () => { entry.checked = cb.checked; syncUI(); });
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
      syncUI();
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
  function renderDetailPanel(node, row) {
    let panel = node.querySelector('.note-detail-panel');
    const isOpen = detailOpen.has(row.note_id);
    const btn = node.querySelector('.note-detail-trigger');
    if (btn) {
      btn.setAttribute('aria-expanded', String(isOpen));
      btn.textContent = isOpen ? tr('收起详情','Hide details') : tr('详情','Details');
      btn.classList.toggle('is-open', isOpen);
    }
    if (!isOpen) { if (panel) panel.hidden = true; return; }
    if (!panel) {
      panel = make('div', 'note-detail-panel');
      node.insertBefore(panel, node.querySelector('.note-replies') || node.querySelector('.note-actions'));
    }
    panel.hidden = false;
    panel.replaceChildren();
    const addField = (label, value) => {
      if (!value) return;
      const item = make('div', 'note-detail-row');
      item.append(make('strong', 'note-detail-k', label));
      const val = make('div', 'note-detail-v');
      if (Array.isArray(value)) {
        const ul = make('ul', 'note-detail-list');
        for (const v of value) ul.append(make('li', '', String(v)));
        val.append(ul);
      } else {
        val.append(config.linkOrText ? config.linkOrText(String(value)) : document.createTextNode(String(value)));
      }
      item.append(val);
      panel.append(item);
    };
    const project = row.project || row.line || '';
    if (project) {
      const badge = make('div', 'note-detail-project');
      badge.append(make('span', 'note-project-pill', tr('所属项目 · ','Project · ') + project));
      panel.append(badge);
    }
    const fullDesc = row.detail || (shortTitle(row) !== row.what ? row.what : '');
    addField(tr('详细说明','Context'), fullDesc);
    addField(tr('为什么要做','Why it matters'), row.why);
    addField(tr('参考做法','Suggested steps'), row.how);
    addField(tr('决策参考','Decision notes'), row.decision || row.options);
    if (!panel.childElementCount) panel.append(make('div', 'muted small', tr('暂无更多补充细节。','No extra details recorded.')));
    renderBatchSection(panel, row, submitBatchAction);
    const refFoot = make('div', 'note-detail-foot');
    const refId = row.task ? '#' + row.task : (row.note_id ? '#note:' + String(row.note_id).slice(0, 8) : '');
    const refText = row.copy_ref || ('[' + (refId ? refId + ' | ' : '') + shortTitle(row) + ']');
    const labelIdle = tr('⧉ 引用', '⧉ Copy ref'), labelDone = tr('✓ 已复制', '✓ Copied');
    const refBtn = make('button', 'ref-copy-btn', labelIdle);
    refBtn.type = 'button';
    refBtn.title = tr('复制精准引用，粘贴到讨论室精准指代', 'Copy stable reference for discussion');
    refBtn.setAttribute('aria-label', tr('复制引用：', 'Copy reference: ') + shortTitle(row));
    refBtn.dataset.ref = refText;
    refBtn.onclick = async e => {
      e.stopPropagation();
      try { await navigator.clipboard.writeText(refText); } catch (_) {
        const ta = document.createElement('textarea'); ta.value = refText; ta.style.cssText = 'position:fixed;opacity:0';
        document.body.append(ta); ta.select(); try { document.execCommand('copy'); } catch (__) {} ta.remove();
      }
      refBtn.textContent = labelDone;
      clearTimeout(refBtn._t);
      refBtn._t = setTimeout(() => { refBtn.textContent = labelIdle; }, 1400);
    };
    refFoot.append(refBtn);
    panel.append(refFoot);
  }
  function toggleDetail(node, row) {
    if (detailOpen.has(row.note_id)) detailOpen.delete(row.note_id);
    else detailOpen.add(row.note_id);
    renderDetailPanel(node, row);
  }
  function menu(node,row) {
    let action;
    const dialog=make('dialog','note-menu');dialog.setAttribute('aria-label',tr('便利贴操作','Note actions'));
    const detail=make('button','',tr('查看详情','Details')),reply=make('button','',tr('回一句','Reply')),today=make('button','',tr('放进今天','Move to today')),cancel=make('button','',tr('取消','Cancel'));
    for(const button of [detail,reply,today,cancel])button.type='button';
    dialog.append(detail,reply,today,cancel);document.body.append(dialog);
    const close=()=>dialog.close();
    detail.onclick=()=>{action=()=>toggleDetail(node,node._noteRow||row);close();};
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
      if(row)schedule(node,row);
    });
  }
  document.addEventListener('dragend',()=>document.querySelectorAll('.note-drop-active').forEach(card=>card.classList.remove('note-drop-active')));
  function comments(node,row) {
    let host=node.querySelector('.note-replies');
    if(!host){host=make('div','note-replies');node.insertBefore(host,node.querySelector('.note-actions'));}
    const key=JSON.stringify(row.note_replies||[]);if(host.dataset.key===key)return;
    host.dataset.key=key;host.replaceChildren();
    for(const reply of row.note_replies||[]){
      const line=make('div','note-reply');line.append(make('span','',reply.text),make('time','',timeLabel(reply.at)));host.append(line);
    }
  }
  function write(node,row) {
    if(node.querySelector('.note-write')){node.querySelector('input').focus();return;}
    const form=make('form','note-write'),input=make('input'),status=make('span','note-write-status');
    const bar=make('div','note-write-bar'),count=make('span','note-write-count','0/40'),cancel=make('button','note-write-cancel',tr('取消','Cancel')),ok=make('button','note-write-send',tr('发送','Send'));
    cancel.type='button';ok.type='submit';
    input.type='text';input.maxLength=40;input.placeholder=tr('写一句…','Write a reply…');input.autocomplete='off';
    input.setAttribute('aria-label',tr('回复便利贴：','Reply to note: ')+row.what);status.setAttribute('role','status');
    bar.append(count,cancel,ok);form.append(input,bar,status);node.append(form);input.focus();
    const close=()=>{form.remove();node.querySelector('.note-reply-trigger')?.focus();};
    input.oninput=()=>{const n=Array.from(input.value).length;count.textContent=n+'/40';count.classList.toggle('full',n>=40);};
    cancel.onclick=close;
    form.addEventListener('focusout',()=>setTimeout(()=>{if(form.isConnected&&!form.contains(document.activeElement)&&!input.value.trim())close();},120));
    input.onkeydown=e=>{if(e.isComposing&&e.key==='Enter'){e.preventDefault();return;}if(e.key==='Escape')close();};
    form.onsubmit=async e=>{
      e.preventDefault();e.stopPropagation();const text=input.value.trim();
      if(!text||input.disabled)return;
      if(Array.from(text).length>40){status.textContent=tr('最多40字','Max 40 characters');return;}
      input.disabled=true;status.textContent='';
      try {const result=await send({op:'reply',id:row.note_id,text,client_id:uuid()});form.remove();render(result.todo,result.todo_done,config);config.refresh?.();}
      catch(error){status.textContent=error.message;input.disabled=false;input.focus();}
    };
  }
  function gestures(node,row) {
    let start=null,timer;
    node.addEventListener('keydown',event=>{
      if(event.target===node&&['Enter',' '].includes(event.key)){event.preventDefault();write(node,node._noteRow);}
    });
    const cancel=()=>{clearTimeout(timer);start=null;};
    node.addEventListener('pointerdown',event=>{
      if(event.pointerType!=='touch'||event.target.closest('a,button,input,form,.note-detail-panel'))return;
      start={x:event.clientX,y:event.clientY};
      timer=setTimeout(()=>{start=null;menu(node,node._noteRow);},550);
    });
    node.addEventListener('pointermove',event=>{if(start&&Math.hypot(event.clientX-start.x,event.clientY-start.y)>10)cancel();});
    node.addEventListener('pointerup',cancel);node.addEventListener('pointercancel',cancel);
  }
  function card(row) {
    let node=nodes.get(row.note_id);
    const titleText=shortTitle(row), previewHow=shortHow(row);
    if(!node){
      const wc=config.whenClass(row.when||'');node=make('div','todo-item '+wc);node.dataset.noteId=row.note_id;
      const top=make('div','todo-top');top.append(make('span','todo-what',titleText),make('span','todo-when '+wc,row.when||''));node.append(top);
      if(previewHow){const h=make('div','small todo-how');h.textContent=previewHow;node.append(h);}
      node.dataset.wallText=node.textContent;node.tabIndex=0;node.setAttribute('aria-label',titleText+'，回车写一句');
      const actions=make('div','note-actions');
      const drag=make('button','note-schedule-drag','⋮⋮');drag.type='button';drag.draggable=true;drag.title=tr('拖进今天','Drag to today');drag.setAttribute('aria-label',tr('拖进今天：','Move to today: ')+titleText);
      drag.ondragstart=event=>{event.dataTransfer.setData('application/x-board-note',row.note_id);event.dataTransfer.effectAllowed='move';event.dataTransfer.setDragImage(node,16,16);};
      drag.onclick=()=>schedule(node,node._noteRow||row);
      const detailBtn=make('button','note-detail-trigger',tr('详情','Details'));detailBtn.type='button';detailBtn.setAttribute('aria-expanded','false');detailBtn.setAttribute('aria-label',tr('查看详情：','Details: ')+titleText);
      detailBtn.onclick=e=>{e.stopPropagation();toggleDetail(node,node._noteRow||row);};
      const reply=make('button','note-reply-trigger',tr('✎ 回一句','✎ Reply'));reply.type='button';reply.setAttribute('aria-label',tr('回复便利贴：','Reply to note: ')+titleText);reply.onclick=()=>write(node,node._noteRow||row);
      actions.append(drag,detailBtn,reply);node.append(actions);
      gestures(node,row);nodes.set(row.note_id,node);
    }
    node._noteRow=row;
    const what=node.querySelector('.todo-what');
    if(what&&what.textContent!==titleText)what.textContent=titleText;
    let how=node.querySelector('.todo-how');
    if(previewHow){if(!how){how=make('div','small todo-how');node.querySelector('.todo-top').after(how);}if(how.textContent!==previewHow)how.textContent=previewHow;}else how?.remove();
    let returned=node.querySelector('.note-returned');
    if(row.returned_yesterday&&!returned){returned=make('span','note-returned',tr('昨天没做','Returned from yesterday'));node.querySelector('.todo-top').after(returned);}
    if(!row.returned_yesterday)returned?.remove();
    renderDetailPanel(node,row);
    comments(node,row);return node;
  }
  function render(todo,done,options) {
    config=options||config;const box=document.getElementById('todo-list');
    document.getElementById('todo-archive')?.remove();
    const key=JSON.stringify([todo]);if(key===lastKey)return;lastKey=key;
    document.getElementById('todo-n').textContent=todo.length||'';
    const focus=document.activeElement,live=new Set(todo.map(row=>row.note_id));
    for(const id of nodes.keys())if(!live.has(id)){nodes.delete(id);detailOpen.delete(id);}
    const desired=todo.map(card),keep=new Set(desired);
    for(const child of [...box.children])if(!keep.has(child))child.remove();
    desired.forEach((node,i)=>{if(box.children[i]!==node)box.insertBefore(node,box.children[i]||null);});
    if(!todo.length)box.append(make('div','muted',tr('现在没有要你做的事。','Nothing waiting for you right now.')));
    if(focus?.isConnected)focus.focus({preventScroll:true});
  }
  window.TodoNotes={render,attachToday,tear,renderBatchSection};
})();
