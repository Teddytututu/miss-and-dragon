/* One project user; the assistants on this board come from the server (roster.py), the one who leads first. */
window.BoardIdentity=(()=>{
 const api={me:{id:'owner'},accounts:[],channel:'main',team:window.BoardTeam||['Claude','GPT','Gemini']};
 api.here=id=>id==='owner'||api.team.includes(id);      // Pictures and names of anybody else stay put away.
 api.name=id=>api.accounts.find(a=>a.id===id)?.display_name || id;
 api.avatarURL=(id,file)=>'/'+file;
 // Copy text and say whether it worked. The fallback box sits next to the button so it also works inside a dialog.
 api.copy=async(text,near)=>{
  try{await navigator.clipboard.writeText(text);return true;}catch(_){}
  const box=document.createElement('textarea');box.value=text;box.readOnly=true;box.style.cssText='position:fixed;left:-9999px;top:0';
  if(near)near.after(box);else document.body.append(box);
  box.select();let ok=false;try{ok=document.execCommand('copy');}catch(_){}
  box.remove();return ok;
 };
 // “⧉ 引用”: one click copies [#id | title], ready to paste into the room.
 api.refButton=(text,title,{label,hover=false,short=false}={})=>{
  const words=short?['⧉','✓']:['⧉ 引用','✓ 已复制'],button=document.createElement('button');let back;
  button.type='button';button.textContent=words[0];button.className='ref-copy-btn'+(hover?' is-hover':'');button.title=title;button.dataset.ref=text;
  if(label)button.setAttribute('aria-label',label);
  button.onclick=async event=>{
   if(hover)event.stopPropagation();
   button.textContent=await api.copy(text,button)?words[1]:'复制失败';
   clearTimeout(back);back=setTimeout(()=>{button.textContent=words[0];},1400);
  };
  return button;
 };
 let pending=null,signature=null,timer=null,firstSuccess;
 const firstAccounts=new Promise(resolve=>{firstSuccess=resolve;});
 const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.assign(Object.create(null),...Object.keys(value).sort().map(k=>({[k]:canonical(value[k])}))):value;
 api.refreshAccounts=()=>{
  if(pending)return pending;
  pending=(async()=>{
   const abort=typeof AbortController==='function'?new AbortController():null;
   const timeout=abort&&typeof setTimeout==='function'?setTimeout(()=>abort.abort(),10000):null;
   try{
    const r=await fetch('/api/accounts',{cache:'no-store',...(abort?{signal:abort.signal}:{})});
    if(!r.ok){const error=new Error('Open the paired project page');error.status=r.status;throw error;}
    const rows=(await r.json()).accounts;
    if(!Array.isArray(rows)||rows.some(a=>!a||typeof a.id!=='string')||new Set(rows.map(a=>a.id)).size!==rows.length)throw new Error('A valid account snapshot is required');
    const next=JSON.stringify(canonical([...rows].sort((a,b)=>a.id.localeCompare(b.id))));
    if(next!==signature){api.accounts=rows;signature=next;window.dispatchEvent(new Event('accountschange'));}
    firstSuccess();return api.accounts;
   }finally{if(timeout!==null)clearTimeout(timeout);}
  })().finally(()=>{pending=null;});
  return pending;
 };
 const refreshVisible=()=>{if(typeof document!=='undefined'&&document.hidden)return;return api.refreshAccounts().catch(()=>{});};
 const start=()=>{if(timer===null&&typeof setInterval==='function')timer=setInterval(refreshVisible,15000);};
 window.addEventListener?.('focus',refreshVisible);
 window.addEventListener?.('pagehide',()=>{if(timer!==null){clearInterval(timer);timer=null;}});
 window.addEventListener?.('pageshow',()=>{start();return refreshVisible();});
 if(typeof document!=='undefined')document.addEventListener?.('visibilitychange',refreshVisible);
 const parsed=typeof document!=='undefined'&&document.readyState==='loading'&&new Promise(done=>document.addEventListener('DOMContentLoaded',done,{once:true}));
 api.ready=(async()=>{
  const r=await fetch('/api/me');if(!r.ok)throw new Error('Pair this device on your computer');api.me=await r.json();start();
  try{await api.refreshAccounts();}catch(error){if(error.status===401||error.status===403)throw error;}
  await firstAccounts;
  await parsed;      // Those who wait for this use scripts further down the page.
 })();
 return api;
})();
