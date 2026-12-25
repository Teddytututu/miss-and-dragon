"""Single-user application bound to IPv4 loopback."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from collections import defaultdict

class BoardHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128
    hub = None      # The assistants working in the room; their command lines end together with the server.
    shift = None    # Keeps an eye on the work while the owner is away.
    def server_close(self):
        super().server_close()
        if self.shift is not None:self.shift.close()
        if self.hub is not None:self.hub.close()
from urllib.parse import urlsplit,unquote,parse_qs
import base64,gzip,hashlib,html,io,json,logging,math,mimetypes,os,re,sqlite3,threading,time,uuid
from email.utils import formatdate
from . import project,storage,scheduler,contacts,task_eta,assets,onboarding,plan_checks,cadence,live_agents,live_routes,moods,night_shift,remote,roster
from .message_controls import reaction_state
ASSETS=Path(__file__).resolve().parent
STATIC={n for n in ['index.html','discussion.js','discussion.css','identity.js','identity.css','room-extras.js','room-markdown.js','room-features.css','room-collection.js','mood.js','room-collection.css','v02.js','v02.css','eta-view.js','eta-view.css','help.html']}
STATIC.update({'lifecycle-view.js','lifecycle-view.css','index-tabs.js','index-tabs.css','private-notes.js','private-notes.css'})
STATIC.update({'i18n.js','i18n.css','help.en.html'})
STATIC.update({'board.css','notebook.js','xiaolai.css',*(f'xiaolai-{n}.woff2' for n in range(7)),'favicon-32.png','apple-touch-icon.png'})
STATIC.update({'motion.css','motion.js','todo-notes.js','todo-notes.css'})
STATIC.update({'plan-checks.js','plan-checks.css','cadence.js','cadence.css'})
STATIC.update({'research-view.js','research-view.css','tree-read-sync.js'})
STATIC.update({'decisions.js','live-room.js','live-room.css','room-card.js','room-compose.js','room-paper.css','expressions.js','expressions.css','sticker-book.js','margin-stickers.js','voice-input.js','settings.js','settings.css'})
REACTIONS={'👍':'done','❤️':'care','😂':'smile','🎉':'celebrate','👀':'review','💡':'idea'}
def contained(root,relative):
    root=Path(root).resolve();p=root/relative
    if Path(relative).is_absolute() or not p.resolve().is_relative_to(root):raise ValueError('Workspace-relative file required')
    current=p
    while current!=root:
        if current.is_symlink():raise ValueError('Workspace file required')
        current=current.parent
    return p

def accounts(root):
    p=storage.read(root/'project.json');rows=[];here=['owner',*roster.present(root)]
    for name,label in [('owner',p['user_name']),*((role,role) for role in project.ASSISTANTS)]:
        generated=generated_asset(root,name,'avatar')
        file=f'generated/{name}/avatar'+(generated.suffix if generated else '')
        # Somebody who left the board keeps name and face in old messages and appears nowhere else.
        rows.append(dict(id=name,display_name=label,avatar=dict(file=file,full=file),here=name in here))
    return rows

# A custom set drawn before version 0.4 has seven pictures: the nearest one stands in for the rest.
MOOD_ALIASES={'happy':'smile','sleepy':'calm','proud':'smile','reading':'calm','heart':'shy',
              'cheer':'smile','pout':'teary','confused':'surprised','thinking':'calm','panic':'surprised'}

def generated_asset(root,who,mood):
    if mood=='avatar':
        choice=storage.read(root/'attachments/avatar-choices/selection.json',{}).get(who,{})
        name=choice.get('file','')
        if re.fullmatch(r'[a-f0-9]{64}\.png',name):
            selected=contained(root/'attachments/avatar-choices',name)
            if selected.is_file():return selected
    """Use the newest runtime format; preserve both files and original placeholders."""
    for name in dict.fromkeys([mood,MOOD_ALIASES.get(mood,mood)]):
        candidates=[contained(Path(root)/'attachments',f'generated/{who}/{name}{ext}') for ext in ['.png','.svg']]
        found=[p for p in candidates if p.is_file()]
        if found:return max(found,key=lambda p:(p.stat().st_mtime_ns,p.suffix=='.png'))
    return None

def local_reaction_catalog(root):
    return assets.reaction_catalog(root) if onboarding.emote_choice(root) == 'download' else []


def conversation(root,channel=None):
    unified=channel is None;channel=project.channel_id(channel or 'main');posts=[p for p in project.all_posts(root) if unified or p.get('channel','main')==channel]
    active=reaction_state(storage.lines(root/'attachments/discussion/reactions.jsonl'))
    catalog=local_reaction_catalog(root)
    local_keys=[row['key'] for row in catalog]
    legacy_keys=sorted({emoji for _,_,emoji in active if re.fullmatch(r'bili:[0-9]+',emoji)})
    people={p['id']:{k:p.get(k) for k in ('id','display_name','avatar')} for p in accounts(root)}
    # Build each reaction summary once instead of scanning the entire ledger
    # for every message/emoji pair. Unknown historical actors keep their counts.
    grouped=defaultdict(lambda: defaultdict(list))
    for mid,actor,emoji in sorted(active):grouped[mid][emoji].append(actor)
    faces={row['key']:row for row in moods.items(root)}
    emoji_order={emoji:index for index,emoji in enumerate((*REACTIONS,*legacy_keys,*faces))}
    from datetime import datetime,timezone
    def timestamp(p):
        d=datetime.fromisoformat(p['created_at'].replace('Z','+00:00'));return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    posts=sorted(posts,key=timestamp)
    items=[]
    for row in posts:
        value={k:row.get(k) for k in ['id','body','parent_id','author','created_at','channel','images','files','reference']};value['images']=value['images'] or [];value['files']=value['files'] or []
        value.update(project.message_metadata(row))
        value.update({k:row[k] for k in ('live','held') if row.get(k) and not row.get('deleted')})
        if row.get('sticker') and not row.get('deleted'):
            face=faces.get('expr:'+row['sticker'],{});value['sticker']=dict(id=row['sticker'],label=face.get('label','贴纸'),url=face.get('url',''))
        value.update({k:row.get(k) for k in ('deleted','deleted_by','deleted_at','delete_action','parent_deleted','reference_text')})
        value['can_delete']=not row.get('deleted',False)
        if not row.get('deleted'):value['delete_action']='withdraw' if row.get('author')=='owner' else 'delete'
        if row.get('deleted'):value.pop('reference',None)
        reactions=grouped.get(row['id'],{})
        value['reactions']=[] if row.get('deleted') else [dict(emoji=emoji,count=len(reactions[emoji]),mine='owner' in reactions[emoji],
            actors=[people[actor] for actor in reactions[emoji] if actor in people])
            for emoji in sorted(reactions,key=lambda value:emoji_order.get(value,len(emoji_order))) if emoji in emoji_order]
        items.append(value)
    result=dict(items=items,channel=channel,unified=unified,max_text=6000,reaction_emoji=[*REACTIONS,*local_keys,*faces],reaction_catalog=catalog)
    result['revision']=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest();return result

def snapshot(root,channel=None,*,read_only=False):
    overview=storage.read(root/'overview.json',{});state=storage.read(root/'attachments/state.json',{});tasks=[]
    if overview.get('patrols'):
        from .lifecycle import check
        overview['flow_issues']=check(root)
    for line in (root/'board.md').read_text(encoding='utf-8').splitlines():
        cells=[x.strip() for x in line.strip('|').split('|')]
        if len(cells)>=4 and re.fullmatch('T[0-9]+',cells[0]):tasks.append(dict(id=cells[0],title=re.sub(r'\[([^]]+)\]\([^)]+\)',r'\1',cells[1]),status=cells[2],owner=cells[3]))
    by_id={}
    for task in tasks:by_id.setdefault(task['id'],task)
    for tid,row in state.get('tasks',{}).items():
        current=by_id.get(tid)
        if current:current.update({k:row[k] for k in ['title','status','owner','current_stage'] if k in row})
        else:
            current=dict(id=tid,title=row.get('title',tid),status=row.get('status','待领'),owner=row.get('owner') or roster.lead(root),**({'current_stage':row['current_stage']} if 'current_stage' in row else {}))
            tasks.append(current);by_id[tid]=current
    for run in overview.get('runs',[]):run.update(state.get('runs',{}).get(run.get('id'),{}))
    from datetime import datetime,timedelta
    today=datetime.now().astimezone().date()
    for day in overview.get('schedule',[]):
        if type(day.get('relative_day')) is int:day['date']=(today+timedelta(days=day['relative_day'])).strftime('%m-%d')
    overview['schedule']=plan_checks.project(overview.get('schedule',[]),storage.read(root/'attachments/plan-checks.json',{}),today)
    overview=task_eta.project(root,overview)
    from . import research_view
    overview.update(research_view.view(root))
    from . import tree_reads
    overview['tree_reads']=(storage.read(tree_reads.state_path(root), {'revision':0,'versions':{}})
                            if read_only else tree_reads.snapshot(root))
    from .report_reader import catalog
    readers={str(path):url for url,path in catalog(root).items()}
    for row in overview.get('links',[]):
        value=row.get('path')
        if isinstance(value,str):
            url=readers.get(str((root/value).resolve()))
            if url:row['reader_url']=url
    from . import new_reports
    overview['recent_reports']=new_reports.newest(root,overview.get('links',[]))
    if not storage.read(root/'project.json',{}).get('onboarding_complete'):
        overview['todo']=[dict(project.FIRST_STEP)] + [r for r in overview.get('todo',[]) if r.get('what') not in ['写下一句研究问题与希望得到的成果','告诉 Claude 你的研究问题和想要的成果',project.FIRST_STEP['what']]]
    try:
        from . import cognitive_scheduler as _cog
        _cog_state=_cog.load_state(root)
        if _cog_state.get('scheduled_slots') or _cog_state.get('unsynced_deltas') or _cog_state.get('anchors'):
            _proj_labels={str(p['id']):str(p.get('title') or p.get('line')) for p in (overview.get('progress_lines') or []) if isinstance(p,dict) and p.get('id') and (p.get('title') or p.get('line'))}
            overview['schedule']=_cog.project_into_schedule(
                overview.get('schedule',[]),
                _cog_state,
                project_labels=_proj_labels,
                url_resolver=lambda p:readers.get(str((root/p).resolve())),
            )
            overview['cognition_briefings']=dict(slots=list(_cog_state.get('scheduled_slots') or []),anchors=dict(_cog_state.get('anchors') or {}))
    except Exception:
        pass
    try:
        from .session_registry import read_board_presence as _read_presence
        _reg_db = Path(root) / 'attachments' / 'night-watch' / 'native_wake.sqlite3'
        if _reg_db.is_file():
            overview['agent_presence'], overview['pending_permissions'] = _read_presence(_reg_db)
    except Exception:
        pass
    for task in tasks:task['eta']=overview.get('task_etas',{}).get(task['id'])
    from . import todo_notes
    overview.update(todo_notes.view(overview))
    result=dict(overview=overview,tasks=tasks,discussion=conversation(root,channel),project=storage.read(root/'project.json'),modified=datetime.now().astimezone().isoformat())
    result['revision']=hashlib.sha256(json.dumps({k:v for k,v in result.items() if k!='modified'},sort_keys=True).encode()).hexdigest();return result

def decode_image(value):
    from PIL import Image,ImageOps
    import warnings
    if not isinstance(value,str) or len(value)>12*1024**2:raise ValueError('Image size limit 8MiB')
    m=re.fullmatch(r'data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)',value)
    if not m:raise ValueError('Choose a supported image')
    blob=base64.b64decode(m[2],validate=True)
    if len(blob)>8*1024**2:raise ValueError('Image size limit 8MiB')
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(blob)) as im:
            if im.width*im.height>16_000_000 or im.format not in ['PNG','JPEG','WEBP','GIF']:raise ValueError('Image dimensions or type')
            image=ImageOps.exif_transpose(im).convert('RGB');image.load()
    return image

def image_upload(root,value):
    image=decode_image(value)
    name=uuid.uuid4().hex+'.png';p=root/'attachments/discussion/images'/name;p.parent.mkdir(parents=True,exist_ok=True);image.save(p,'PNG');return name

def file_upload(root,value):
    if not isinstance(value,dict) or set(value)!={'name','data'}:raise ValueError('File upload format')
    name=value['name'];data=value['data']
    if not isinstance(name,str) or not 1<=len(name)<=160 or re.search(r'[/\\<>:\x00-\x1f]',name):raise ValueError('Choose a file name')
    ext=Path(name).suffix.lower()
    if ext not in ['.pdf','.txt','.md','.csv','.json','.docx','.xlsx','.pptx','.zip','.html']:raise ValueError('Choose a document, archive or text file')
    match=re.fullmatch(r'data:[a-zA-Z0-9.+/-]*;base64,([A-Za-z0-9+/=]+)',data) if isinstance(data,str) and len(data)<=12*1024**2 else None
    if not match:raise ValueError('File encoding')
    blob=base64.b64decode(match[1],validate=True)
    if not 0<len(blob)<=8*1024**2:raise ValueError('File size limit 8MiB')
    identifier=uuid.uuid4().hex+ext;p=root/'attachments/discussion/files'/identifier;p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(blob)
    return dict(id=identifier,name=name,bytes=len(blob),url='/chat-file/'+identifier)

def shipped(route):
    """The file behind an address that comes with the board, or None."""
    if route[1:] in STATIC:return ASSETS/route[1:]
    picture=re.fullmatch(r'/(sticker|room-art|margin-img)/([a-z0-9-]+\.webp)',route)
    path=picture and ASSETS/{'sticker':'stickers','room-art':'room-art','margin-img':'margin'}[picture[1]]/picture[2]
    return path if path and path.is_file() else None

def create_server(root,port=8780,open_file=None,*,read_only=False,spawn=None):
    root=Path(root).resolve()
    from .file_cache import Addresses,FileCache
    from . import wake_store as _wake_store
    from . import session_registry as _session_registry
    media_cache=FileCache();addresses=Addresses(media_cache,shipped)
    hub=None if read_only else live_agents.Hub(root,**({'spawn':spawn} if spawn else {}))
    access=remote.Access(root)
    _bus_lock=threading.Lock()
    _bus_state=[None,None]
    def get_wake_bus():
        if read_only:return None
        with _bus_lock:
            if _bus_state[0] is None:
                _bus_state[0]=_wake_store.WakeBus(root)
            return _bus_state[0]
    def get_session_reg():
        if read_only:return None
        with _bus_lock:
            if _bus_state[0] is None:
                _bus_state[0]=_wake_store.WakeBus(root)
            if _bus_state[1] is None:
                _bus_state[1]=_session_registry.SessionRegistry(_bus_state[0].db_path)
            return _bus_state[1]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reject(self,message):
            # Consume a small, fixed-length rejected body before closing the socket.
            # Windows can otherwise reset the connection with the 403 still unread.
            fields=self.headers.get_all('Content-Length',[])
            if self.command=='POST' and len(fields)==1 and fields[0].isascii() and fields[0].isdigit() and len(fields[0])<=6 and not self.headers.get('Transfer-Encoding'):
                size=int(fields[0])
                if 0<size<=100_000:
                    previous=self.connection.gettimeout()
                    deadline=time.monotonic()+0.25
                    try:
                        while size:
                            remaining=deadline-time.monotonic()
                            if remaining<=0:break
                            self.connection.settimeout(remaining)
                            chunk=self.rfile.read1(size)
                            if not chunk:break
                            size-=len(chunk)
                    except OSError:pass
                    finally:self.connection.settimeout(previous)
            return self.respond(403,dict(error=message))
        def respond(self,status,value=b'',mime='application/json; charset=utf-8',headers=()):
            if isinstance(value,dict):value=json.dumps(value,ensure_ascii=False,allow_nan=False).encode()
            if isinstance(value,str):value=value.encode()
            if (status==200 and len(value)>2048 and not getattr(self,'local',True) and self.command!='HEAD'
                    and mime.startswith(('text/','application/json','application/javascript')) and 'gzip' in (self.headers.get('Accept-Encoding') or '')):
                value=gzip.compress(value,5)      # Only what travels to a phone is worth packing.
                headers=(*headers,('Content-Encoding','gzip'),('Vary','Accept-Encoding'))
            self.send_response(status)
            overridden={key.lower() for key,_ in headers}
            for key,val in [('Content-Type',mime),('Content-Length',str(len(value))),('Cache-Control','no-store, private'),('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")]:
                if key.lower() not in overridden:self.send_header(key,val)
            for key,val in headers:self.send_header(key,val)
            self.end_headers()
            if self.command!='HEAD':self.wfile.write(value)
        def media(self,path,mime=None,headers=()):
            value,etag=(addresses if path.is_relative_to(ASSETS) else media_cache).read(path)
            current=parse_qs(urlsplit(self.path).query).get('v')==[etag[1:13]];changed=formatdate(path.stat().st_mtime,usegmt=True)
            cache=[('Cache-Control','private, max-age=31536000, immutable' if current else 'private, max-age=60'),('ETag',etag),('Last-Modified',changed),*headers]
            tags=self.headers.get('If-None-Match')
            # Browsers take no ETag from an HTTP/1.0 server, so without the date they fetch every picture again.
            if etag in [part.strip() for part in tags.split(',')] if tags else self.headers.get('If-Modified-Since')==changed:
                return self.respond(304,b'',mime or 'application/octet-stream',headers=cache)
            return self.respond(200,value,mime or mimetypes.guess_type(path.name)[0] or 'application/octet-stream',headers=cache)
        def body(self,limit=100_000):
            fields=self.headers.get_all('Content-Length',[])
            if len(fields)!=1 or not fields[0].isdigit() or self.headers.get('Transfer-Encoding'):raise ValueError('Fixed request length required')
            size=int(fields[0])
            if not 0<size<=limit:raise ValueError('Request size limit')
            if self.headers.get_content_type()!='application/json':raise ValueError('JSON request required')
            def _no_nan(tok):raise ValueError(f'Non-finite JSON value: {tok}')
            def _finite_float(raw):
                val=float(raw)
                if not math.isfinite(val):raise ValueError('Non-finite float literal')
                return val
            raw=self.rfile.read(size)
            if len(raw)!=size:raise ValueError('Incomplete request body')
            value=json.loads(raw,parse_constant=_no_nan,parse_float=_finite_float)
            if not isinstance(value,dict):raise ValueError('JSON object required')
            return value
        def dispatch(self):
            authority=self.headers.get('Host','')
            route=unquote(urlsplit(self.path).path)
            if self.command=='POST' and self.headers.get('X-Board-Identity') not in {None,'owner'}:return self.reject('Browser identity is the project owner')
            place=access.admit(self,route,ASSETS/'login.html')
            if place is None:return
            self.local=place=='computer'
            query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
            channel=project.channel_id((query.get('channel') or ['main'])[0])
            if self.command=='POST' and read_only:return self.reject('This preview is read-only')
            if route=='/api/settings' and self.headers.get('X-Board-Identity') not in {None,'owner'}:return self.reject('Settings belong to the project owner')
            if self.command in {'GET','HEAD'} and route=='/api/avatar/catalog':
                from .plugins import asset_choices
                directory=root/'attachments/avatar-catalog'
                return self.respond(200,dict(choices=asset_choices.catalog(directory) if (directory/'catalog.json').exists() else []))
            from . import report_reader
            if report_reader.dispatch(self,root,route):return
            from . import topology_view
            if topology_view.dispatch(self,root,ASSETS,route):return
            if self.command=='GET' and route.startswith('/manual-packets/'):
                from . import research_view
                parts=route.split('/')
                if len(parts)!=4:return self.respond(404,dict(error='Choose a registered packet file'))
                try:path=research_view.packet_file(root,parts[2],parts[3])
                except (ValueError,OSError):return self.respond(404,dict(error='Choose a registered packet file'))
                if not path.is_file():return self.respond(404,dict(error='Choose an available packet file'))
                mime='text/plain; charset=utf-8' if path.suffix in {'.md','.txt','.csv'} else 'application/octet-stream'
                return self.media(path,mime)
            may_drive=live_routes.allowed(self,hub,access)
            from . import private_notes
            if private_notes.dispatch(self,root,route,query,hub.submit_private if may_drive else None):return
            if live_routes.dispatch(self,hub,access,route,query):return
            if route=='/api/agent/sessions' and self.command=='GET':
                session_reg=get_session_reg()
                if session_reg is None:return self.respond(503,dict(error='Session registry unavailable'))
                return self.respond(200,session_reg.snapshot())
            if route=='/api/permission/wait' and self.command=='GET':
                session_reg=get_session_reg()
                if session_reg is None:return self.respond(503,dict(error='Session registry unavailable'))
                _orig=self.headers.get('Origin')
                if _orig and _orig!='http://'+authority:return self.reject('Use the board page to send requests')
                req_id=(query.get('id') or [''])[0].strip()
                if not req_id:return self.respond(400,dict(error='Missing permission request id'))
                try:timeout_val=float((query.get('timeout') or ['25'])[0])
                except ValueError:timeout_val=25.0
                timeout_val=max(0.0,min(timeout_val,30.0))
                self.connection.settimeout(max(35.0,timeout_val+10.0))
                raw_gen_q=(query.get('generation') or [''])[0]
                if raw_gen_q:
                    if not (raw_gen_q.isascii() and raw_gen_q.isdigit() and len(raw_gen_q)<=18 and int(raw_gen_q)>=1):
                        return self.respond(400,dict(error='Invalid generation'))
                    want_gen=int(raw_gen_q)
                else:
                    want_gen=None
                try:return self.respond(200,dict(ok=True,permission=session_reg.wait_permission(req_id,timeout=timeout_val,expected_generation=want_gen)))
                except KeyError:return self.respond(404,dict(error='Permission request not found'))
            if route=='/api/agent/session-hook' and self.command=='POST':
                session_reg=get_session_reg()
                if session_reg is None:return self.respond(503,dict(error='Session registry unavailable'))
                p=self.body(16384)
                raw_pid=p.get('pid')
                if type(raw_pid) is not int or not (1<=raw_pid<=0x7FFFFFFF):return self.respond(400,dict(error='Positive integer pid required'))
                raw_ct=None
                if 'create_time' in p:
                    raw_ct=p['create_time']
                    if type(raw_ct) is not int or not (0<=raw_ct<=(1<<63)-1):return self.respond(400,dict(error='Invalid create_time'))
                raw_eg=None
                if 'expected_generation' in p:
                    raw_eg=p['expected_generation']
                    if type(raw_eg) is not int or not (1<=raw_eg<=(1<<63)-1):return self.respond(400,dict(error='Invalid expected_generation'))
                raw_excl=True
                if 'exclusive' in p:
                    raw_excl=p['exclusive']
                    if type(raw_excl) is not bool:return self.respond(400,dict(error='exclusive must be boolean'))
                raw_take=False
                if 'takeover' in p:
                    raw_take=p['takeover']
                    if type(raw_take) is not bool:return self.respond(400,dict(error='takeover must be boolean'))
                try:
                    res=session_reg.register_session(
                        str(p.get('agent') or ''),str(p.get('session_id') or ''),
                        transport=str(p.get('transport') or 'cli'),status=str(p.get('status') or 'idle'),
                        pid=raw_pid,create_time=raw_ct,
                        exclusive=raw_excl,takeover=raw_take,
                        expected_generation=raw_eg,
                        cwd=str(p.get('cwd') or ''),transcript_path=str(p.get('transcript_path') or ''),
                        meta=p.get('meta') if isinstance(p.get('meta'),dict) else None,
                    )
                except ValueError as exc:
                    return self.respond(400,dict(error=str(exc)))
                return self.respond(409 if res.get('conflict') else 200,res)
            if route=='/api/permission/request' and self.command=='POST':
                session_reg=get_session_reg()
                if session_reg is None:return self.respond(503,dict(error='Session registry unavailable'))
                p=self.body(16384)
                raw_pid=p.get('pid')
                if type(raw_pid) is not int or not (1<=raw_pid<=0x7FFFFFFF):return self.respond(400,dict(error='Positive integer pid required'))
                raw_ct=None
                if 'create_time' in p:
                    raw_ct=p['create_time']
                    if type(raw_ct) is not int or not (0<=raw_ct<=(1<<63)-1):return self.respond(400,dict(error='Invalid create_time'))
                raw_gen=None
                if 'generation' in p:
                    raw_gen=p['generation']
                    if type(raw_gen) is not int or not (1<=raw_gen<=(1<<63)-1):return self.respond(400,dict(error='Invalid generation'))
                raw_standalone=False
                if 'standalone' in p:
                    raw_standalone=p['standalone']
                    if type(raw_standalone) is not bool:return self.respond(400,dict(error='standalone must be boolean'))
                raw_req_id=None
                if 'request_id' in p:
                    raw_req_id=p['request_id']
                    if not isinstance(raw_req_id,str):return self.respond(400,dict(error='Invalid request_id'))
                try:
                    rec=session_reg.create_permission(
                        str(p.get('agent') or ''),str(p.get('tool_name') or 'action'),str(p.get('summary') or ''),
                        logical_key=str(p.get('logical_key') or ''),
                        generation=raw_gen,pid=raw_pid,create_time=raw_ct,
                        details=p.get('details') if isinstance(p.get('details'),dict) else None,
                        request_id=raw_req_id,
                        standalone=raw_standalone,
                    )
                except _session_registry.PermissionConflictError as exc:
                    return self.respond(409,dict(error=str(exc)))
                except ValueError as exc:
                    return self.respond(400,dict(error=str(exc)))
                return self.respond(201,dict(ok=True,permission=rec))
            if route=='/api/permission/decide' and self.command=='POST':
                session_reg=get_session_reg()
                if session_reg is None:return self.respond(503,dict(error='Session registry unavailable'))
                p=self.body(8192)
                raw_rid=p.get('request_id')
                approved=p.get('approved')
                if not isinstance(raw_rid,str) or not raw_rid.strip() or type(approved) is not bool:
                    return self.respond(400,dict(error='Provide request_id and boolean approved'))
                req_id=raw_rid.strip()
                raw_gen=None
                if 'generation' in p:
                    raw_gen=p['generation']
                    if type(raw_gen) is not int or not (1<=raw_gen<=(1<<63)-1):
                        return self.respond(400,dict(error='Invalid generation'))
                try:
                    rec=session_reg.decide_permission(
                        req_id,approved,note=str(p.get('note') or ''),
                        expected_generation=raw_gen,
                    )
                except KeyError:
                    return self.respond(404,dict(error='Permission request not found'))
                except _session_registry.PermissionConflictError as exc:
                    return self.respond(409,dict(error=str(exc)))
                if not approved:
                    try:
                        from . import cognitive_scheduler as _cog
                        _cog.record_rejection(root,reason=str(p.get('note') or 'owner_denied_permission'),item_ids=[req_id])
                    except Exception:
                        pass
                return self.respond(200,dict(ok=True,permission=rec))
            if route=='/api/room/poke' and self.command=='POST':
                wake_bus=get_wake_bus()
                if wake_bus is None:return self.respond(503,dict(error='Wake bus unavailable'))
                self.body(4096)
                return self.respond(200,dict(ok=True,seq=wake_bus.invalidate(force=True),journal_id=wake_bus.journal_id))
            if route=='/api/room/ack' and self.command=='POST':
                wake_bus=get_wake_bus()
                if wake_bus is None:return self.respond(503,dict(error='Wake bus unavailable'))
                p=self.body(4096)
                raw_jid=p.get('journal_id')
                want_jid=raw_jid.strip() if isinstance(raw_jid,str) else ''
                if not want_jid:return self.respond(400,dict(error='Missing journal_id'))
                role=str(p.get('as') or '')
                if role not in {'Claude','Gemini','GPT'}:return self.respond(400,dict(error='Specify Claude, Gemini or GPT'))
                raw_seq=p.get('seq')
                if type(raw_seq) is not int or not (0<=raw_seq<=(1<<63)-1):return self.respond(400,dict(error='Provide a valid sequence number'))
                try:
                    committed=wake_bus.ack_cursor(role,str(p.get('session') or ''),raw_seq,str(p.get('last_ts') or '') or None,expected_journal_id=want_jid)
                except _wake_store.JournalMismatchError:
                    return self.respond(409,dict(error='Journal identity mismatch'))
                return self.respond(200,dict(ok=True,seq=committed,journal_id=wake_bus.journal_id))
            if route=='/api/room/wait' and self.command=='GET':
                wake_bus=get_wake_bus()
                if wake_bus is None:return self.respond(503,dict(error='Wake bus unavailable'))
                _orig=self.headers.get('Origin')
                if _orig and _orig!='http://'+authority:return self.reject('Use the board page to send requests')
                role=(query.get('as') or [''])[0]
                if role not in {'Claude','Gemini','GPT'}:return self.respond(400,dict(error='Specify Claude, Gemini or GPT'))
                session_tag=(query.get('session') or [''])[0]
                raw_seq=(query.get('since_seq') or [''])[0]
                if raw_seq:
                    if not (raw_seq.isascii() and raw_seq.isdigit() and len(raw_seq)<=18):
                        return self.respond(400,dict(error='Invalid since_seq'))
                    since_seq=int(raw_seq)
                else:
                    since_seq=None
                since_ts=(query.get('since') or [''])[0] or None
                try:timeout_val=float((query.get('timeout') or ['25'])[0])
                except ValueError:timeout_val=25.0
                timeout_val=max(0.0,min(timeout_val,30.0))
                self.connection.settimeout(max(35.0,timeout_val+10.0))
                params_jid=(query.get('journal_id') or [''])[0].strip() or None
                try:
                    return self.respond(200,wake_bus.wait_for_events(role,session_tag,since_seq=since_seq,since_ts=since_ts,expected_journal_id=params_jid,timeout=timeout_val,advance=False,persist_init=False,strict=True))
                except _wake_store.JournalMismatchError:
                    return self.respond(409,dict(error='Journal identity mismatch'))
            if self.command=='POST':
                p=self.body(68*1024**2 if route=='/api/discussion' else 100_000)
                if route=='/api/settings':
                    hours=p.get('gpuRunwayAlertHours')
                    if set(p)!={'gpuRunwayAlertHours'} or type(hours) is not int or not 1<=hours<=336:
                        raise ValueError('Provide an integer GPU runway threshold from 1 to 336 hours')
                    with storage.locked(root):
                        overview=storage.read(root/'overview.json',{})
                        previous=overview.get('settings')
                        settings=dict(previous) if isinstance(previous,dict) else {}
                        settings['gpuRunwayAlertHours']=hours
                        overview['settings']=settings
                        storage.write(root/'overview.json',overview)
                    return self.respond(200,dict(settings=dict(gpuRunwayAlertHours=hours)))
                if route=='/api/tree/read':
                    from . import tree_reads
                    _res=tree_reads.choose(root,'owner',p)
                    if p.get('read') is True:
                        try:
                            from . import cognitive_scheduler as _cog
                            _rkey=str(p.get('key') or '')
                            _rpath=_rkey[7:] if _rkey.startswith('report:') else ''
                            _cog.record_read(root,path=_rpath,title=str(p.get('title') or ''))
                        except Exception:
                            pass
                    return self.respond(200,_res)
                if route=='/api/cognition/ack-slot':
                    _sid=str(p.get('slot_id') or '').strip() if isinstance(p,dict) else ''
                    if not _sid:
                        return self.respond(400,dict(error='Missing slot_id'))
                    from . import cognitive_scheduler as _cog
                    try:
                        return self.respond(200,_cog.acknowledge_slot(root,_sid))
                    except KeyError:
                        return self.respond(404,dict(error='Briefing slot not found or already acknowledged'))
                if route=='/api/tree/approve':
                    if not isinstance(p,dict) or not isinstance(p.get('path'),str) or not p['path'].strip() or not isinstance(p.get('approved'),bool):
                        return self.respond(400,dict(error='Provide report path and boolean approved flag'))
                    target_path=p['path'].strip()
                    approved=p['approved']
                    with storage.locked(root):
                        overview=storage.read(root/'overview.json',{})
                        matched=False
                        matched_title=''
                        matched_project=''
                        for link in overview.get('links') or []:
                            if isinstance(link,dict) and link.get('path')==target_path:
                                link['approved']=approved
                                link['draft']=not approved
                                matched=True
                                matched_title=str(link.get('title') or '')
                                matched_project=str(link.get('project_id') or '')
                        if not matched:
                            return self.respond(404,dict(error='Report link not found'))
                        storage.write(root/'overview.json',overview)
                    try:
                        from . import cognitive_scheduler as _cog
                        if approved:
                            _cog.record_approval(root, path=target_path, title=matched_title, project_id=matched_project)
                        else:
                            _cog.record_rejection(root, project_id=matched_project, reason='returned_to_draft', item_ids=[target_path])
                        _cog.sync_and_pack(root)
                    except Exception:
                        pass
                    return self.respond(200,dict(ok=True,path=target_path,approved=approved))
                if route=='/api/decision':
                    from . import decisions
                    answer=decisions.choose(root,'owner',p);row=answer['decision']
                    # Said in the room as well, so whoever asked goes on at once. Choosing the same option again says nothing new.
                    said=(f"@{row['by']} " if row['by'] in project.ASSISTANTS else '')+f"[#{row['id']} | {row['title']}] → {row['options'][row['chosen']]}"+(f"\n{row['note']}" if row['note'] else '')
                    made=[]
                    project.post(root,'owner',said,client_id='decision-'+decisions.selection_key(row)[:40],route=hub.called if may_drive else lambda *_:dict(held=True),made=made)
                    if may_drive:
                        for new in made:hub.submit(new)
                    try:
                        _wb=get_wake_bus()
                        if _wb is not None:_wb.invalidate(force=True)
                    except Exception:
                        pass
                    return self.respond(200,answer)
                if route=='/api/avatar/select':
                    from .plugins import asset_choices
                    return self.respond(200,asset_choices.select(root/'attachments/avatar-catalog',root/'attachments/avatar-choices',p.get('member','owner'),p['id'],p['crop']))
                if route in {'/api/todo/batch-decide','/api/todo/tidy-archive'}:
                    from . import batch_actions
                    _note_meta={}
                    with storage.locked(root):
                        overview=storage.read(root/'overview.json',{})
                        _nid=str(p.get('note_id') or '').strip()
                        _note_meta=next((dict(n) for n in (overview.get('todo') or []) if isinstance(n,dict) and str(n.get('id') or '')==_nid),{})
                        code,resp=(batch_actions.handle_todo_batch_decide if route=='/api/todo/batch-decide' else batch_actions.handle_todo_tidy_archive)(overview,p)
                        if code==200:storage.write(root/'overview.json',overview)
                    if code==200 and route=='/api/todo/batch-decide':
                        try:
                            from . import cognitive_scheduler as _cog
                            _proj_id=str(_note_meta.get('project_id') or '')
                            _item_kws={str(it.get('item_id') or ''):list(it.get('keywords') or []) for it in (_note_meta.get('items') or []) if isinstance(it,dict)}
                            _approved_ids=p.get('approved_item_ids') or []
                            if _approved_ids:_cog.record_approval(root,project_id=_proj_id,ticket_ids=[str(x) for x in _approved_ids])
                            _reasons=p.get('reject_reasons') or {}
                            if isinstance(_reasons,dict):
                                for _iid,_why in _reasons.items():
                                    _cog.record_rejection(root,project_id=_proj_id,reason=str(_why),keywords=_item_kws.get(str(_iid),()),item_ids=[str(_iid)])
                        except Exception:
                            pass
                    return self.respond(code,resp)
                if route=='/api/todo/action':
                    from . import todo_notes
                    return self.respond(200,todo_notes.choose(root,'owner',p))
                if route=='/api/plan/check':
                    from datetime import datetime
                    with storage.locked(root):
                        result=plan_checks.validate(storage.read(root/'overview.json',{}).get('schedule',[]),p)
                        checks=storage.read(root/'attachments/plan-checks.json',{})
                        previous=checks.setdefault('items',{}).get(result['id'],{})
                        if previous.get('completed') is not result['completed']:
                            checks['items'][result['id']]=dict(completed=result['completed'],updated_at=datetime.now().astimezone().isoformat(),actor='owner')
                        storage.write(root/'attachments/plan-checks.json',checks)
                    return self.respond(200,result)
                if route=='/api/discussion/delete':
                    if set(p)-{'message_id','channel'} or 'message_id' not in p:raise ValueError('Deletion uses a message ID and optional channel')
                    _del=project.delete_message(root,p['message_id'],'owner',channel=p.get('channel'))
                    try:
                        _wb=get_wake_bus()
                        if _wb is not None:_wb.invalidate(force=True)
                    except Exception:
                        pass
                    return self.respond(200,_del)
                if route=='/api/discussion':
                    if p.get('author','owner')!='owner':return self.respond(403,dict(error='Browser messages use the project user'))
                    channel=project.channel_id(p.get('channel','main'));images=p.get('images',[]);files=p.get('files',[])
                    if not isinstance(images,list) or not isinstance(files,list) or len(images)+len(files)>6:raise ValueError('Up to six attachments')
                    digest=hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
                    prior=next((x for x in storage.lines(project.ledger(root,channel)) if x.get('client_id')==p.get('client_id') and x['author']=='owner'),None) if p.get('client_id') else None
                    if prior:
                        if prior.get('request_digest')!=digest:raise ValueError('Retry content must match')
                        return self.respond(201,dict(post=project.project_message(root,prior)))
                    names=[image_upload(root,x) for x in images]
                    uploaded=[file_upload(root,x) for x in files]
                    made=[]
                    post=project.post(root,'owner',p.get('body',''),p.get('parent_id'),p.get('client_id'),names,channel,uploaded,digest,sticker=p.get('sticker'),
                                      route=hub.called if may_drive else lambda *_:dict(held=True),made=made)
                    if may_drive:
                        for new in made:hub.submit(new)
                    try:
                        _wb=get_wake_bus()
                        if _wb is not None:_wb.invalidate(force=True)
                    except Exception:
                        pass
                    try:
                        from . import cognitive_scheduler as _cog
                        _lines=storage.read(root/'overview.json',{}).get('progress_lines') or []
                        _cog.record_focus(root,text=str(p.get('body','')),project_lines=_lines)
                    except Exception:
                        pass
                    return self.respond(201,dict(post=post))
                if route in ['/api/bookmark','/api/favorite']:return self.respond(201,dict(post=contacts.favorite(root,p,'owner')))
                if route=='/api/reaction':
                    mid=p.get('message_id');emoji=p.get('emoji')
                    legacy_removal=(p.get('active') is False and isinstance(emoji,str) and re.fullmatch(r'bili:[0-9]+',emoji)
                                    and (mid,'owner',emoji) in reaction_state(storage.lines(root/'attachments/discussion/reactions.jsonl')))
                    local_keys={row['key'] for row in [*local_reaction_catalog(root),*moods.items(root)]}
                    if set(p)!={'message_id','emoji','active'} or not isinstance(emoji,str) or (emoji not in REACTIONS and emoji not in local_keys and not legacy_removal) or type(p.get('active')) is not bool or not any(x['id']==mid and not x.get('deleted') for x in project.all_posts(root)):raise ValueError('Choose an active conversation message and reaction')
                    with storage.locked(root):storage.append(root/'attachments/discussion/reactions.jsonl',dict(message_id=mid,emoji=emoji,active=p['active'],actor='owner'))
                    return self.respond(200,dict(message_id=mid,reactions=next(x['reactions'] for c in project.CHANNELS for x in conversation(root,c)['items'] if x['id']==mid)))
                if route=='/api/mood':return self.respond(200,moods.choose(root,p))
                if route=='/api/cadence':return self.respond(200,cadence.configure(root,p))
                if route=='/api/display-name':return self.respond(200,project.display_name(root,p.get('user_name')))
                if route=='/api/project':return self.respond(200,project.configure(root,p.get('question'),p.get('deliverable'),p.get('user_name'),p.get('name')))
                if route=='/api/quota':
                    name=p.get('agent');tier=p.get('tier')
                    if tier not in scheduler.TIERS:raise ValueError('Choose a quota band')
                    return self.respond(200,scheduler.report(root,name,tier=tier,remaining=scheduler.TIERS[tier],reset_hours=p.get('reset_hours',24),precision='band',source='manual-band-estimate',observed_at=None,reset_source='manual horizon estimate',resolution='manually selected quota band'))
                if route=='/api/open':
                    links=storage.read(root/'overview.json',{}).get('links',[]);index=p.get('i')
                    if type(index) is not int or not 0<=index<len(links):raise ValueError('Select a project file')
                    file=contained(root,links[index]['path'])
                    if any(file.is_relative_to(root/'attachments'/name) for name in ('discussion','private')):return self.respond(404,dict(error='Choose a public project file'))
                    if not file.exists():return self.respond(404,dict(error='Project file is being prepared'))
                    if open_file:open_file(file)
                    elif os.name=='nt':os.startfile(file)
                    else:raise ValueError('Open the project file using its report link')
                    return self.respond(200,dict(ok=True))
                return self.respond(404,dict(error='Choose a project action'))
            if route in ['/','/index.html']:
                text=(ASSETS/'index.html').read_text(encoding='utf-8');p=storage.read(root/'project.json')
                text=text.replace('__SITE_TITLE__',html.escape(p['name'])).replace('__GREETING_LITERAL__',json.dumps(p['user_name']+'，',ensure_ascii=False).replace('<','\\u003c')).replace('__TEAM_LITERAL__',json.dumps(hub.team if hub else roster.present(root)))
                return self.respond(200,addresses.name(text),'text/html; charset=utf-8')
            if route=='/favicon.ico':return self.respond(204,b'','image/x-icon')
            if route=='/api/me':return self.respond(200,dict(id='owner',local=self.local,listener=self.server.server_address[0],channel='main',channels=list(project.CHANNELS),conversations=True))
            if route=='/api/settings':
                from .replenish_gate import saved_runway_threshold
                return self.respond(200,dict(settings=dict(gpuRunwayAlertHours=saved_runway_threshold(storage.read(root/'overview.json',{})))))
            if route=='/api/accounts':return self.respond(200,dict(accounts=accounts(root)))
            if route=='/api/expressions':return self.respond(200,moods.snapshot(root))
            if route=='/api/board':
                value=snapshot(root,channel if 'channel' in query else None,read_only=read_only)
                if (query.get('since') or [None])[0]==value['revision']:return self.respond(204)
                return self.respond(200,value)
            if route=='/api/discussion':return self.respond(200,conversation(root,channel if 'channel' in query else None))
            if route=='/api/conversations':
                seen=json.loads((query.get('seen') or ['{}'])[0]);rows=[]
                by_channel=defaultdict(list)
                for post in project.all_posts(root):by_channel[post.get('channel','main')].append(post)
                for cid,label in project.CHANNELS.items():
                    posts=by_channel[cid];last=posts[-1] if posts else None;stamp=seen.get(cid,'') if isinstance(seen,dict) else ''
                    from datetime import datetime,timezone
                    def epoch(value):
                        try:
                            d=datetime.fromisoformat(value.replace('Z','+00:00'));return d.replace(tzinfo=timezone.utc).timestamp() if d.tzinfo is None else d.timestamp()
                        except (ValueError,TypeError,AttributeError):return 0
                    rows.append(dict(id=cid,label=label,latest=last['body'][:90] if last else '开始新会话',unread=sum(p['author']!='owner' and epoch(p['created_at'])>epoch(stamp) for p in posts),last_at=last['created_at'] if last else None))
                return self.respond(200,dict(channels=rows))
            if route=='/api/project':return self.respond(200,storage.read(root/'project.json'))
            if route=='/api/cadence':return self.respond(200,cadence.view(root))
            if route=='/api/schedule':return self.respond(200,storage.read(root/'attachments/schedule.json',{}) if read_only else scheduler.refresh(root))
            path=shipped('/help.html' if route=='/help' else route)
            if path:return self.media(path,'image/webp' if path.suffix=='.webp' else None)
            if re.fullmatch(r'/room-reactions/[0-9]+\.png',route):
                if any(row['url']==route for row in local_reaction_catalog(root)):
                    path=contained(root/'emotes',route.rsplit('/',1)[1])
                    return self.media(path,'image/png',headers=[('X-Content-Type-Options','nosniff')])
            if re.fullmatch(r'/generated/(?:owner|Claude|GPT|Gemini)/[a-z][a-z0-9-]{0,40}(?:\.(?:png|svg))?',route):
                who,mood=route.split('/')[-2:];mood=re.sub(r'\.(?:png|svg)$','',mood)
                path=generated_asset(root,who,mood)
                svg_headers=[('Content-Security-Policy',"sandbox; default-src 'none'; style-src 'unsafe-inline'")]
                if path:
                    svg=path.suffix=='.svg'
                    return self.media(path,'image/svg+xml' if svg else 'image/png',headers=svg_headers if svg else ())
                bundled=moods.bundled(who,mood)
                if bundled:return self.media(bundled,'image/webp')
                return self.respond(404,dict(error='Choose an existing picture'))
            if re.fullmatch(r'/chat-img/[a-f0-9]{32}\.png',route):
                if not any(route.rsplit('/',1)[1] in p.get('images',[]) for p in project.all_posts(root)):return self.respond(404,dict(error='Choose an active conversation image'))
                path=contained(root/'attachments/discussion/images',route.rsplit('/',1)[1])
                if path.is_file():return self.respond(200,path.read_bytes(),'image/png')
            if re.fullmatch(r'/chat-file/[a-f0-9]{32}\.[a-z0-9]+',route):
                identifier=route.rsplit('/',1)[1]
                try:meta,path=contacts.download(root,identifier)
                except ValueError:return self.respond(404,dict(error='Choose a conversation file'))
                from urllib.parse import quote
                return self.respond(200,path.read_bytes(),'application/octet-stream',headers=[('Content-Disposition',"attachment; filename*=UTF-8''"+quote(meta['name']))])
            if route.startswith('/files/'):
                path=contained(root,route[len('/files/'):]);allowed={x.get('path') for x in storage.read(root/'overview.json',{}).get('links',[]) if isinstance(x.get('path'),str)}
                if any(path.is_relative_to(root/'attachments'/name) for name in ('discussion','private')):return self.respond(404,dict(error='Choose a public project file'))
                if path.relative_to(root).as_posix() in allowed and path.is_file():
                    from urllib.parse import quote
                    return self.respond(200,path.read_bytes(),mimetypes.guess_type(path.name)[0] or 'application/octet-stream',headers=[('Content-Disposition',"attachment; filename*=UTF-8''"+quote(path.name))])
            return self.respond(404,dict(error='Choose a board page or project attachment'))
        def handle_request(self):
            self.connection.settimeout(20)
            try:self.dispatch()
            except (ValueError,TypeError,KeyError,UnicodeError):self.respond(400,dict(error='Check the project request'))
            except (OSError,TimeoutError,sqlite3.Error):
                logging.getLogger(__name__).exception('Storage unavailable at %s', urlsplit(self.path).path)
                self.respond(503,dict(error='Local storage is busy; try again shortly'))
        do_GET=do_POST=do_HEAD=handle_request
    server=BoardHTTPServer(('127.0.0.1',port),Handler);server.daemon_threads=True;server.hub=hub
    if hub is not None:
        server.shift=night_shift.NightShift(hub);server.shift.start()
    return server
