/* Requirement boundaries use production logic, with isolated state and no network. */
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../board/index.html'),'utf8');
const settingsSource=fs.readFileSync(path.join(__dirname,'../board/settings.js'),'utf8');
function block(first,next,text=source){const start=text.indexOf(first),end=text.indexOf(next,start+first.length);assert.ok(start>=0&&end>start);return text.slice(start,end);}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function filters(){const c={treeIsApproved:l=>!!l&&l.approved===true&&!l.draft,treeIsUnread:n=>n.unread===true};vm.createContext(c);vm.runInContext(block('function treeFilterState(', 'function renderTree('),c);return c.treeFilterState;}
function board(count=26){const tree=Array.from({length:count},(_,i)=>({title:'主题 '+i,reports:['report-'+i],unread:i%2===0}));const links=tree.map((node,i)=>({path:'report-'+i,title:'正式报告 '+i,approved:true,draft:false}));return {tree,links};}

test('result search is absent at 25 approved nodes and available at 26',()=>{
 const filter=filters();assert.equal(filter(board(25),{query:'missing'}).enabled,false);
 const many=filter(board(26),{query:'missing'});assert.equal(many.enabled,true);assert.equal(many.matches,0);
 const few=board(25),state=filter(few,{query:'missing'});assert.equal(state.matches,25);assert.equal(state.has(few.tree[0]),true);
});

test('draft or conflicting approval flags cannot unlock formal-report search',()=>{
 const filter=filters(),data=board(26);data.links[0].draft=true;
 assert.equal(filter(data).approvedCount,25);assert.equal(filter(data).enabled,false);
 data.links[0].draft=false;data.links[0].approved=false;assert.equal(filter(data).enabled,false);
});

test('search locates report and summary text while preserving only the matching parent chain',()=>{
 const filter=filters(),data=board(26),wanted={title:'子结果',summary:'CACHE invalidation',reports:[{path:'report-0'}]},other={title:'不相关'};
 const parent={title:'祖先',children:[wanted,other]};data.tree.push(parent);
 const state=filter(data,{query:'cache'});assert.equal(state.has(parent),true);assert.equal(state.has(wanted),true);assert.equal(state.has(other),false);
 const title=filter(data,{query:'正式报告 0'});assert.equal(title.has(wanted),true);
});

test('query, unread and approval filters must match the same node',()=>{
 const filter=filters(),data=board(26);
 const approved={title:'批准的结果',reports:['report-0'],unread:true},draft={title:'独特关键词',reports:['draft'],unread:false};
 data.links.push({path:'draft',title:'待打磨',draft:true,approved:false});
 const parent={title:'共同上游',children:[approved,draft]};data.tree.push(parent);
 const none=filter(data,{query:'独特关键词',report:'approved',unread:true});assert.equal(none.has(parent),false);
 const match=filter(data,{query:'独特关键词',report:'draft'});assert.equal(match.has(parent),true);assert.equal(match.has(approved),false);assert.equal(match.has(draft),true);
});

test('three-digit and larger task IDs are hidden without damaging ordinary model names',()=>{
 const c={};vm.createContext(c);vm.runInContext(block('function stripIds(', 'function taskNames('),c);
 for(const id of ['T001','T999','T1000','T123456R','T1000_arm2'])assert.equal(c.stripIds('实验（'+id+'） 标题').replace(/[（）]/g,''),'实验 标题');
 for(const name of ['RTX3090','Qwen3-8B','AT1000','T50','1000'])assert.equal(c.stripIds(name),name);
 assert.match(source,/const CODE = .*T\\d\{3,\}/);
});

function settings(initial={}){
 const store=new Map([['board-settings-v1',JSON.stringify(initial)]]),calls=[];
 const c={preferences:{get:k=>store.get(k),set:(k,v)=>store.set(k,v)},AbortSignal,
  fetch:(url,options)=>new Promise(resolve=>calls.push({url,options,resolve}))};
 vm.createContext(c);vm.runInContext(block('const BoardSettings = (() => {','window.BoardSettings = BoardSettings;',settingsSource)+'\nthis.api=BoardSettings;',c);
 const reply=(i,hours,ok=true)=>calls[i].resolve({ok,json:async()=>ok?{settings:{gpuRunwayAlertHours:hours}}:{error:'保存失败'}});
 return {api:c.api,calls,store,reply};
}

test('server thresholds synchronize while display preferences remain local',()=>{
 const h=settings({showGpuCards:false,showGpuTimeline:true,gpuRunwayAlertHours:48});
 h.api.applyServer({gpuRunwayAlertHours:72},h.api.generation);
 assert.equal(h.api.get().gpuRunwayAlertHours,72);assert.equal(h.api.get().showGpuCards,false);assert.equal(h.api.get().showGpuTimeline,true);
 h.api.applyServer({},h.api.generation);assert.equal(h.api.get().gpuRunwayAlertHours,72);
});

test('rapid threshold changes serialize persistence and keep the last selected value',async()=>{
 const h=settings(),first=h.api.saveThreshold(48),last=h.api.saveThreshold(72);await flush();
 assert.equal(h.calls.length,1);assert.equal(h.api.get().gpuRunwayAlertHours,72);
 assert.deepEqual(JSON.parse(h.calls[0].options.body),{gpuRunwayAlertHours:48});
 h.reply(0,48);await flush();assert.equal(h.calls.length,2);assert.equal(h.api.get().gpuRunwayAlertHours,72);
 h.reply(1,72);await Promise.all([first,last]);assert.equal(h.api.get().gpuRunwayAlertHours,72);assert.equal(h.api.status().pending,false);
 assert.equal(h.calls[1].url,'/api/settings');assert.deepEqual(JSON.parse(h.calls[1].options.body),{gpuRunwayAlertHours:72});
});

test('failed threshold save restores the last confirmed value and surfaces the failure',async()=>{
 const h=settings();h.api.applyServer({gpuRunwayAlertHours:24},h.api.generation);
 const first=h.api.saveThreshold(48),last=h.api.saveThreshold(72);await flush();h.reply(0,48);await flush();h.reply(1,72,false);await Promise.all([first,last]);
 assert.equal(h.api.get().gpuRunwayAlertHours,48);assert.equal(h.api.status().error,true);
 assert.equal(JSON.parse(h.store.get('board-settings-v1')).gpuRunwayAlertHours,48);
});

test('an old board response cannot overwrite a newly selected threshold',async()=>{
 const h=settings(),old=h.api.generation,pending=h.api.saveThreshold(48);await flush();
 h.api.applyServer({gpuRunwayAlertHours:24},old);assert.equal(h.api.get().gpuRunwayAlertHours,48);
 h.reply(0,48);await pending;h.api.applyServer({gpuRunwayAlertHours:24},old);assert.equal(h.api.get().gpuRunwayAlertHours,48);
 h.api.applyServer({gpuRunwayAlertHours:72},h.api.generation);assert.equal(h.api.get().gpuRunwayAlertHours,72);
});

test('invalid threshold requests cause no write or state change',async()=>{
 const h=settings();for(const bad of [0,337,NaN,'48',1.5])assert.equal(await h.api.saveThreshold(bad),false);
 assert.equal(h.calls.length,0);assert.equal(h.api.get().gpuRunwayAlertHours,24);
});


test('archived formal reports do not unlock search and malformed stored settings fall back safely',()=>{
 const data=board(26);data.links[0].archived=true;assert.equal(filters()(data).enabled,false);
 for(const bad of [0,337,999,1.5,'48'])assert.equal(settings({gpuRunwayAlertHours:bad}).api.get().gpuRunwayAlertHours,24);
});

test('an unsynchronized legacy local threshold is labelled until an explicit save',()=>{
 const h=settings({gpuRunwayAlertHours:48});h.api.applyServer({},h.api.generation);
 assert.equal(h.api.get().gpuRunwayAlertHours,48);assert.match(h.api.status().message,/后台默认24h/);assert.equal(h.calls.length,0);
 h.api.applyServer({gpuRunwayAlertHours:72},h.api.generation);assert.equal(h.api.status().message,'');assert.equal(h.api.get().gpuRunwayAlertHours,72);
});


test('a confirmed server value clears only the old local migration notice',()=>{
 const h=settings({gpuRunwayAlertHours:48});h.api.applyServer({},h.api.generation);assert.match(h.api.status().message,/后台默认24h/);
 h.api.applyServer({gpuRunwayAlertHours:72},h.api.generation);assert.equal(h.api.get().gpuRunwayAlertHours,72);assert.equal(h.api.status().message,'');
});

function treeDOM(){
 let document;
 class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.className='';this.classList={contains:k=>this.className.split(' ').includes(k),toggle:(k,on)=>{const values=new Set(this.className.split(' ').filter(Boolean));if(on??!values.has(k))values.add(k);else values.delete(k);this.className=[...values].join(' ');},add:k=>this.classList.toggle(k,true),remove:k=>this.classList.toggle(k,false)};}
  append(...nodes){for(const node of nodes){if(node?.tag==='fragment')this.append(...node.children);else this.children.push(node);}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes);}
  get childElementCount(){return this.children.filter(node=>node instanceof Element).length;}
  setAttribute(k,v){this.attributes[k]=v;}
  addEventListener(){}
  focus(){document.activeElement=this;}
  setSelectionRange(start,end){this.selectionStart=start;this.selectionEnd=end;}
  querySelectorAll(selector){const result=[],matches=node=>selector[0]==='.'?node.classList.contains(selector.slice(1)):selector[0]==='#'?node.id===selector.slice(1):node.tag===selector;const visit=node=>{for(const child of node.children){if(!(child instanceof Element))continue;if(matches(child))result.push(child);visit(child);}};visit(this);return result;}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
 }
 const body=new Element('body'),tree=new Element('section');tree.id='tree-body';body.append(tree);
 document={body,activeElement:null,createDocumentFragment:()=>new Element('fragment'),createElement:tag=>new Element(tag),createTextNode:value=>String(value),addEventListener(){},querySelectorAll(selector){if(selector.startsWith('#tree-body '))return tree.querySelectorAll(selector.slice(11));return body.querySelectorAll(selector);},querySelector(selector){return this.querySelectorAll(selector)[0]||null;}};
 const el=(tag,cls,text)=>{const e=new Element(tag);e.className=cls||'';e.textContent=text;return e;};
 const c={document,$:selector=>document.querySelector(selector),localStorage:{getItem(){return null},setItem(){}},collapsed:new Map(),BOARD:{tasks:[]},ST:{doing:['进行中']},selKey:null,showDetail(){},el,own:el,reportName:link=>link.title,reportURL:link=>'/report/'+link.path};
 vm.createContext(c);vm.runInContext(block('let TREE_O = null;','function taskState(')+'\nthis.render=renderTree;',c);
 return {document,tree,render:c.render};
}

test('folded search renders only above 25, filters live nodes, preserves focus and closes with Escape',()=>{
 const h=treeDOM();for(const count of [24,25]){h.render(board(count),true);assert.equal(h.document.querySelector('.tree-search-toggle'),null);}
 const data=board(26);h.render(data,true);const toggle=h.document.querySelector('.tree-search-toggle');
 assert.equal(toggle.attributes['aria-expanded'],'false');assert.equal(h.document.querySelector('#tree-query'),null);
 toggle.onclick();let input=h.document.querySelector('#tree-query');assert.equal(h.document.activeElement,input);assert.equal(input.type,'search');
 input.value='主题 0';input.selectionStart=4;input.selectionEnd=4;input.oninput({isComposing:false});input=h.document.querySelector('#tree-query');
 assert.equal(h.document.activeElement,input);assert.equal(input.selectionStart,4);assert.equal(h.tree.querySelectorAll('.nd').length,1);
 assert.equal(h.tree.querySelector('.nd').dataset.title,'主题 0');
 let stopped=false;input.onkeydown({key:'Escape',stopPropagation(){stopped=true;}});assert.equal(stopped,true);
 assert.equal(h.document.querySelector('#tree-query'),null);assert.equal(h.tree.querySelectorAll('.nd').length,26);
 assert.equal(h.document.activeElement,h.document.querySelector('.tree-search-toggle'));
});

test('Chinese composition survives a board refresh and shrinking the tree hides and resets search',()=>{
 const h=treeDOM(),data=board(26);h.render(data,true);h.document.querySelector('.tree-search-toggle').onclick();
 const composing=h.document.querySelector('#tree-query');composing.oncompositionstart();composing.value='主题';
 h.render(board(27),true);assert.equal(h.document.querySelector('#tree-query'),composing);
 composing.oncompositionend();assert.notEqual(h.document.querySelector('#tree-query'),composing);assert.equal(h.tree.querySelectorAll('.nd').length,27);
 h.render(board(25),true);assert.equal(h.document.querySelector('.tree-search-toggle'),null);assert.equal(h.document.querySelector('#tree-query'),null);assert.equal(h.tree.querySelectorAll('.nd').length,25);
 h.render(board(26),true);assert.equal(h.document.querySelector('.tree-search-toggle').attributes['aria-expanded'],'false');
});
