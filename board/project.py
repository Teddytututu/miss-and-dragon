"""Idempotent project setup and a file-based assistant discussion interface."""
from pathlib import Path
from datetime import datetime
import hashlib,uuid,json,re
from . import storage
CHANNELS={'main':'研究','study':'学习','library':'文件收藏'}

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
    kind='assistant' if row.get('author') in ['Claude','GPT'] else 'user'
    if kind=='assistant':
        if row.get('client_id') in ['project-kickoff-v2','builder-kickoff-v2']:kind='initialization'
        elif str(row.get('client_id') or '').startswith('demo-'):kind='demo'
    return dict(message_kind=kind,source_label={'initialization':'初始化说明'}.get(kind))

def session_message(row):return message_metadata(row)['message_kind']=='assistant'

def post(root,author,body,parent_id=None,client_id=None,images=None,channel='main',files=None,request_digest=None,task=None):
    if author not in ['owner','Claude','GPT']:raise ValueError('Choose the user, Claude or GPT')
    if not isinstance(body,str) or len(body)>6000 or not body.strip() and not images and not files:raise ValueError('Provide text or an attachment')
    if client_id is not None and (not isinstance(client_id,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,80}',client_id)):raise ValueError('Message identifier format')
    with storage.locked(root):return _post(root,author,body,parent_id,client_id,images,channel,files,request_digest=request_digest,task=task)

def _post(root,author,body,parent_id=None,client_id=None,images=None,channel='main',files=None,reference=None,request_digest=None,task=None):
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
    if author in ('Claude','GPT') and parent_id and body.strip():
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
    p=dict(id=uuid.uuid4().hex,author=author,body=body.strip(),parent_id=parent_id,client_id=client_id,images=images or [],files=files or [],channel=channel,created_at=datetime.now().astimezone().isoformat())
    if task is not None:p['task']=task
    if reference:p['reference']=reference
    if request_digest:p['request_digest']=request_digest
    storage.append(path,p);return project_message(root,p)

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

def initialize(root,name,question='',deliverable='',user_name='大肥鱼',demo=False):
    root=Path(root);name=str(name).strip()
    if not name or len(name)>120:raise ValueError('Provide a project name within 120 characters')
    with storage.locked(root):
        p=root/'project.json'
        if p.exists():
            existing=storage.read(p)
            if existing['name']!=name:raise ValueError('Use a separate --data-dir for another project')
            return existing
        value=dict(schema='research-board-project-v2',workspace_id=uuid.uuid4().hex,name=name,question=question,deliverable=deliverable,user_name=user_name,theme='default',created_at=datetime.now().astimezone().isoformat(),onboarding_complete=bool(question and deliverable))
        overview=dict(todo=[dict(what='告诉 Claude 你的研究问题和想要的成果',when='开始时',how='在讨论室告诉大小姐')],schedule=[],progress_lines=[dict(line=name,text=question or '从研究问题与具体成果开始。')],runs=[],tree=[dict(title=name,status='todo',summary=deliverable or '确定成果后开始分工',children=[])],task_groups=[],links=[dict(title='使用说明',path='/help',cat='项目',archived=False)],important_dates=[])
        if demo:
            seed=storage.read(Path(__file__).resolve().parents[1]/'demo/overview.json',{})
            overview.update({k:v for k,v in seed.items() if k!='parent_summary'})
            for filename in ('cache-findings.html','cache-results.csv','cache-notes.md'):
                target=root/'demo'/filename;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes((Path(__file__).resolve().parents[1]/'demo'/filename).read_bytes())
        storage.write(p,value);storage.write(root/'overview.json',overview)
        for n,text in {'board.md':'# '+name+'\n\n| ID | 工作 | 状态 | 负责人 |\n| --- | --- | --- | --- |\n','exchange.md':'# 研究协作\n'}.items():
            if demo and n=='board.md':text=(Path(__file__).resolve().parents[1]/'demo/board.md').read_text(encoding='utf-8')
            if not (root/n).exists():(root/n).write_text(text,encoding='utf-8')
        storage.write(root/'attachments/state.json',dict(tasks={},runs={}))
        storage.write(root/'attachments/agents.json',{n:dict(tier='plenty',remaining=.7,reset_hours=24,precision='band') for n in ['Claude','GPT']})
        path=ledger(root);path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():path.touch()
        if demo:
            # A fictional student's day in the room; each voice follows its persona card.
            day=[('owner','早 今天机器学习课要点名 下午才能看结果',None),
                 ('Claude','去上课。本小姐先把基线看完了：不压缩 63.2%，这个数站得住，下午直接看 4 档。',None),
                 ('GPT','4 档跑完 6/10 组。保留 25% 缓存是 61.4%，只掉 1.8 个点；10% 那档掉到 52.0%。剩下 4 组 17:30 前出。',None),
                 ('owner','10% 那档掉得有点多 组会前能看出是哪类题掉的吗','prev'),
                 ('Claude','能。掉的题七成要引用 2000 字以前的内容，压掉的刚好是那些远处的缓存。组会就讲这一条，别把四档挨个念一遍。','prev'),
                 ('GPT','这 41 道掉分题我单独拉了表，按引用距离分成三段，21:00 前放进报告与文件。',None),
                 ('owner','好耶 那我晚上先读 SnapKV',None),
                 ('Claude','读之前先去吃饭。SnapKV 看第 3 节就够，它挑缓存的办法和我们下一步最像。','prev'),
                 ('GPT','SnapKV 第 3 节的笔记写好了，放在报告与文件。它按最近一段的注意力挑缓存，和我们按段落分配正好能比。','prev')]
            prev=None
            for i,(author,body,reply) in enumerate(day):
                post=_post(root,author,body,parent_id=prev['id'] if reply and isinstance(prev,dict) else None,client_id=f'demo-day-{i:02d}')
                prev=post
        return value

def configure(root,question,deliverable,user_name=None):
    if not isinstance(question,str) or not isinstance(deliverable,str) or not question.strip() or not deliverable.strip() or len(question)>2000 or len(deliverable)>2000:raise ValueError('Provide one research question and a concrete deliverable')
    with storage.locked(root):
        p=storage.read(root/'project.json');first_configuration=not p.get('onboarding_complete')
        p.update(question=question.strip(),deliverable=deliverable.strip(),onboarding_complete=True)
        if user_name is not None:
            if not isinstance(user_name,str) or not 1<=len(user_name.strip())<=40:raise ValueError('Display name within 40 characters')
            p['user_name']=user_name.strip()
        storage.write(root/'project.json',p)
        if first_configuration:
            o=storage.read(root/'overview.json');o['todo']=[];o['progress_lines']=[dict(line=p['name'],text=p['question'])];o['tree'][0].update(summary=p['deliverable'],status='doing');storage.write(root/'overview.json',o)
    return p


def display_name(root,user_name):
    if not isinstance(user_name,str) or not 1<=len(user_name.strip())<=40:raise ValueError('Display name within 40 characters')
    with storage.locked(root):
        p=storage.read(root/'project.json');p['user_name']=user_name.strip();storage.write(root/'project.json',p)
    return p
