"""Idempotent project setup and a file-based assistant discussion interface."""
from pathlib import Path
from datetime import datetime
import hashlib,uuid,json,re
from . import storage
CHANNELS={'main':'研究','study':'学习','library':'文件收藏'}
ASSISTANTS=('Claude','GPT','Gemini')
# The first note on the wall until the project has a question; `ours` marks it as the board's own words, so it is translated.
FIRST_STEP=dict(what='说说你想做什么、想要什么成果',when='开始时',how='在讨论室里说一句就行',ours=True)

def channel_id(value='main'):
    aliases={'研究':'main','学习':'study','文件收藏':'library','research':'main','files':'library'}
    value=aliases.get(value,value)
    if value not in CHANNELS:raise ValueError('Choose research, study or file collection')
    return value

def ledger(root,channel='main'):
    name={'main':'web-main.jsonl','study':'web-study.jsonl','library':'web-library.jsonl'}[channel_id(channel)]
    return Path(root)/'attachments/discussion'/name

def raw_posts(root):return [p for c in CHANNELS for p in storage.lines(ledger(root,c))]

def all_posts(root):
    from .message_controls import marker_path,project_rows
    return project_rows(raw_posts(root),storage.lines(marker_path(root)))

def project_message(root,row):
    return next((p for p in all_posts(root) if p['id']==row['id']),row)

def delete_message(root,message_id,actor,*,assistant=False,channel=None):
    from .message_controls import delete_message as delete
    return delete(root,message_id,actor,assistant=assistant,channel=channel)

def message_metadata(row):
    """Classify historical automatic content in memory; retain ledger bytes."""
    kind='assistant' if row.get('author') in ASSISTANTS else 'user'
    if kind=='assistant':
        if row.get('client_id') in ['project-kickoff-v2','builder-kickoff-v2']:kind='initialization'
        elif str(row.get('client_id') or '').startswith('demo-'):kind='demo'
    return dict(message_kind=kind,source_label={'initialization':'初始化说明'}.get(kind))

def session_message(row):return message_metadata(row)['message_kind']=='assistant'

def post(root,author,body,parent_id=None,client_id=None,images=None,channel='main',files=None,request_digest=None,task=None,route=None,made=None,sticker=None):
    """route(author, body, parent author) marks who answers this in the room (see live_agents.Hub.called); a list in
    made receives the post only when it is new, so a retry after a lost connection starts nobody twice.
    A sticker is sent on its own and starts nobody."""
    if author not in ('owner',*ASSISTANTS):raise ValueError('Choose the user, Claude, GPT or Gemini')
    if sticker is not None:
        from . import moods
        if not isinstance(sticker,str) or body or images or files or not moods.sticker(root,sticker):raise ValueError('Choose one sticker from the book')
    elif not isinstance(body,str) or len(body)>6000 or not body.strip() and not images and not files:raise ValueError('Provide text or an attachment')
    if client_id is not None and (not isinstance(client_id,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,80}',client_id)):raise ValueError('Message identifier format')
    with storage.locked(root):return _post(root,author,body,parent_id,client_id,images,channel,files,request_digest=request_digest,task=task,route=route,made=made,sticker=sticker)

def append_live(root,author,body,parent_id,channel,live,live_roles=()):
    """An answer written in the room. live says how the turn ended, how long it took and how many steps it had."""
    if author not in ASSISTANTS:raise ValueError('Choose Claude, GPT or Gemini')
    channel=channel_id(channel)
    row=dict(id=uuid.uuid4().hex,author=author,body=body,parent_id=parent_id,client_id=None,images=[],files=[],channel=channel,created_at=datetime.now().astimezone().isoformat(),live=live)
    if live_roles:row['live_roles']=list(live_roles)
    with storage.locked(root):storage.append(ledger(root,channel),row)
    return row

def _post(root,author,body,parent_id=None,client_id=None,images=None,channel='main',files=None,reference=None,request_digest=None,task=None,route=None,made=None,sticker=None,at=None):
    if task is not None and (not isinstance(task,str) or not re.fullmatch(r'T\d+',task)):raise ValueError('Task identifier format')
    channel=channel_id(channel);path=ledger(root,channel);rows=storage.lines(path)
    if parent_id and not any(p['id']==parent_id for p in (all_posts(root) if channel=='main' else rows)):raise ValueError('Reply target must exist')
    if client_id:
        previous=next((p for p in rows if p.get('client_id')==client_id and p['author']==author),None)
        if previous:
            if previous.get('task')!=task:raise ValueError('Retry task must match')
            if request_digest:
                if previous.get('request_digest')!=request_digest:raise ValueError('Retry content must match')
            elif previous['body']!=body.strip() or previous.get('parent_id')!=parent_id or previous.get('images',[])!=(images or []):raise ValueError('Retry content must match')
            return project_message(root,previous)
    # The caller holds the project lock; retries return above before this check.
    if author in ASSISTANTS and parent_id and body.strip():
        now=datetime.now().astimezone()
        for previous in all_posts(root):
            if (previous.get('author')!=author or previous.get('parent_id')!=parent_id
                    or previous.get('deleted') or not (previous.get('body') or '').strip()
                    or not session_message(previous)):
                continue
            try:
                created=datetime.fromisoformat(previous.get('created_at',''))
                if created.tzinfo is None:created=created.astimezone()
            except (TypeError,ValueError):continue
            if 0 <= (now-created).total_seconds() < 30*60:
                raise ValueError('One reply per message within 30 minutes. Say each thing once; combine new results in one update.')
    p=dict(id=uuid.uuid4().hex,author=author,body=body.strip(),parent_id=parent_id,client_id=client_id,images=images or [],files=files or [],channel=channel,created_at=(at or datetime.now().astimezone()).isoformat())
    if task is not None:p['task']=task
    if sticker is not None:p['sticker']=sticker
    if reference:p['reference']=reference
    if request_digest:p['request_digest']=request_digest
    if route and sticker is None:
        asked=next((row.get('author') for row in all_posts(root) if row['id']==parent_id),None) if parent_id else None
        p.update(route(author,p['body'],asked))
    storage.append(path,p)
    if made is not None:made.append(p)
    return project_message(root,p)

def bookmark(root,channel,message_id):
    channel=channel_id(channel)
    with storage.locked(root):
        source=next((p for p in all_posts(root) if p['id']==message_id and p.get('channel','main')==channel),None)
        if source is None or source.get('deleted'):raise ValueError('Choose an active conversation message')
        if channel=='library':return source
        ref=dict(channel=channel,message_id=message_id)
        previous=next((p for p in storage.lines(ledger(root,'library')) if p.get('reference')==ref),None)
        if previous:return project_message(root,previous)
        label=storage.read(Path(root)/'project.json',{}).get('user_name','大肥鱼') if source['author']=='owner' else source['author']
        return _post(root,'owner',f'收藏自{CHANNELS[channel]} · {label}\n\n'+source['body'],images=source.get('images'),channel='library',files=source.get('files'),reference=ref)

OWNER={'zh-CN':'大肥鱼','en':'Big Fish'}                    # What the owner is called until they choose a name.
# What a board says before it has anything of its own to say: progress line, result tree, file.
OPENING={'zh-CN':('从一个问题和一份看得见的成果开始。','想清楚要什么，就开始分工','使用说明'),
         'en':('It starts with one question and one result you can look at.','The work is shared out once that is clear','User guide')}

def initialize(root,name,question='',deliverable='',user_name='',demo=False,language='zh-CN'):
    root=Path(root);name=str(name).strip()
    if not name or len(name)>120:raise ValueError('Provide a project name within 120 characters')
    with storage.locked(root):
        p=root/'project.json'
        if p.exists():
            existing=storage.read(p)
            if existing['name']!=name:raise ValueError('Use a separate --data-dir for another project')
            return existing
        value=dict(schema='research-board-project-v2',workspace_id=uuid.uuid4().hex,name=name,question=question,deliverable=deliverable,user_name=user_name or OWNER.get(language,OWNER['zh-CN']),created_at=datetime.now().astimezone().isoformat(),onboarding_complete=bool(question and deliverable))
        start,shared,guide=OPENING.get(language,OPENING['zh-CN'])
        overview=dict(todo=[] if question and deliverable else [dict(FIRST_STEP)],schedule=[],progress_lines=[dict(line=name,text=question or start)],runs=[],tree=[dict(title=name,status='todo',summary=deliverable or shared,children=[])],task_groups=[],links=[dict(title=guide,path='/help',cat='项目',archived=False)],important_dates=[])
        storage.write(p,value);storage.write(root/'overview.json',overview)
        for n,text in {'board.md':'# '+name+'\n\n| ID | 工作 | 状态 | 负责人 |\n| --- | --- | --- | --- |\n','exchange.md':'# 研究协作\n'}.items():
            if not (root/n).exists():(root/n).write_text(text,encoding='utf-8')
        storage.write(root/'attachments/state.json',dict(tasks={},runs={}))
        storage.write(root/'attachments/agents.json',{n:dict(tier='plenty',remaining=.7,reset_hours=24,precision='band') for n in ['Claude','GPT']})
        path=ledger(root);path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():path.touch()
        if demo:
            from . import demo as sample
            storage.write(p,value|dict(assistants=list(ASSISTANTS),sample=True))      # It shows all three, whoever is installed here.
            sample.lay_out(root,sample.language_of('zh' if demo is True else demo),_post)
        return value

UNNAMED=('新研究项目','New project')                       # What a board is called until somebody names the project.
BOTH='Provide one research question and a concrete deliverable'
FACTS=dict(name=(120,'Provide a project name within 120 characters'),question=(2000,BOTH),deliverable=(2000,BOTH),user_name=(40,'Display name within 40 characters'))

def about(root,**said):
    """Keep what somebody said about the project: name, question, deliverable, user_name. Whatever is left out stays."""
    root=Path(root);said={key:value for key,value in said.items() if value is not None}
    for key,value in said.items():
        limit,wrong=FACTS[key]
        if not isinstance(value,str) or not 1<=len(value.strip())<=limit:raise ValueError(wrong)
        said[key]=value.strip()
    with storage.locked(root):
        p=storage.read(root/'project.json');old=p['name'];p.update(said)
        first=not p.get('onboarding_complete') and bool(p.get('question') and p.get('deliverable'))
        if first:p['onboarding_complete']=True
        storage.write(root/'project.json',p)
        if first or p['name']!=old:
            o=storage.read(root/'overview.json');lines=o.setdefault('progress_lines',[])
            line=next((row for row in lines if row.get('line')==old),None);top=next((node for node in o.get('tree',[])[:1] if node.get('title')==old),None)
            if first:
                # Only the opening words make room; whatever was added before the project had a question stays.
                o['todo']=[row for row in o.get('todo',[]) if row.get('what')!=FIRST_STEP['what']]
                if line is None:lines.insert(0,line:=dict(line=old))
                line['text']=p['question']
                if top:top.update(summary=p['deliverable'],status='doing')
            if line:line['line']=p['name']
            if top:top['title']=p['name']
            storage.write(root/'overview.json',o)
        if p['name']!=old:
            table=root/'board.md';head,end,rest=table.read_bytes().partition(b'\n')
            if head.decode('utf-8').strip()=='# '+old:storage.write_bytes(table,('# '+p['name']).encode()+end+rest)
    return p

def configure(root,question,deliverable,user_name=None,name=None):
    if not all(isinstance(value,str) and value.strip() for value in (question,deliverable)):raise ValueError(BOTH)
    return about(root,question=question,deliverable=deliverable,user_name=user_name,name=name)


def display_name(root,user_name):
    if not isinstance(user_name,str) or not 1<=len(user_name.strip())<=40:raise ValueError('Display name within 40 characters')
    with storage.locked(root):
        p=storage.read(root/'project.json');p['user_name']=user_name.strip();storage.write(root/'project.json',p)
    return p
