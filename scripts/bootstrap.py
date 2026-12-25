"""Install into a project-local environment and start one detached local board."""
from pathlib import Path
import argparse,json,os,subprocess,sys,time,urllib.request
ROOT=Path(__file__).resolve().parents[1]

def last_port():
    """The port this board had last time, if it ever ran, so that opening it again keeps its address."""
    try:return int(json.loads((ROOT/'data/service.json').read_text(encoding='utf-8'))['port'])
    except (OSError,ValueError,KeyError,TypeError):return None

def parse_args(argv=None):
    p=argparse.ArgumentParser();p.add_argument('project',nargs='?');p.add_argument('--question',default='');p.add_argument('--deliverable',default='');p.add_argument('--user-name',default='');p.add_argument('--port',type=int,default=os.environ.get('RESEARCH_BOARD_PORT') or last_port() or 8780,help='Default: the port this board had last time, or 8780');p.add_argument('--language',choices=['zh-CN','en'],default='zh-CN',help='First words on a new board')
    p.add_argument('--agent',choices=['GPT','Claude'],default=os.environ.get('RESEARCH_BOARD_AGENT') or None,help='Also set up a desktop session of this assistant that looks around at set times (optional)')
    emotes=p.add_mutually_exclusive_group()
    emotes.add_argument('--download-emotes',dest='emotes',action='store_const',const='download',help='Enable the optional local emote guide')
    emotes.add_argument('--unicode-emotes',dest='emotes',action='store_const',const='unicode',help='Use Unicode reactions (default)')
    voice=p.add_mutually_exclusive_group()
    voice.add_argument('--enable-voice',dest='voice',action='store_const',const='enable',help='Enable the optional local voice reader when hardware qualifies')
    voice.add_argument('--disable-voice',dest='voice',action='store_const',const='disable',help='Keep the optional voice reader disabled')
    night_watch=p.add_mutually_exclusive_group()
    night_watch.add_argument('--install-night-watch','--enable-night-watch',dest='night_watch',action='store_const',const='install',help='Install the optional ten-minute local night watch')
    night_watch.add_argument('--disable-night-watch',dest='night_watch',action='store_const',const='disable',help='Keep the optional night watch disabled')
    p.add_argument('--anyway',action='store_true',help="Start even inside an assistant's sandbox, where no assistant can be reached")
    a=p.parse_args(argv)
    if not 1024<=a.port<=65535:p.error('Choose a port between 1024 and 65535')
    return a

def register_night_watch(python,root,*,runner=None,dry_run=False):
    """Attempt the project installer once; failed registration leaves a runnable command."""
    relative=Path(root).resolve().relative_to(ROOT.resolve()).as_posix()
    command=[str(python),'-B',str(ROOT/'scripts/install_night_watch.py'),'--project-root',str(ROOT),'--data-dir',relative,'--python',str(python),'--install']
    manual='& '+' '.join("'"+str(value).replace("'","''")+"'" for value in command) if os.name=='nt' else __import__('shlex').join(command)
    if dry_run:command+=['--dry-run']
    try:
        result=(runner or subprocess.run)(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=45)
        if result.returncode:raise ValueError((result.stderr or result.stdout or 'Scheduler registration failed').strip())
        report=json.loads(result.stdout or '{}')
        if not isinstance(report,dict):raise ValueError('Scheduler installer returned an invalid report')
        status='registered' if report.get('status')=='installed' or report.get('registered') is True else 'preview' if dry_run else 'manual'
        return dict(status=status,report=report,manual_command=report.get('manual_command') or manual)
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        return dict(status='manual',error=str(error),manual_command=manual)


SPEAKS=dict(language='zh-CN')

def setup_message(message, fallback=None):
    """First-run words in the language of the board, readable on legacy output streams as well."""
    if SPEAKS['language']=='en' and fallback:message=fallback
    try:
        print(message,flush=True)
    except UnicodeEncodeError:
        text=fallback if fallback is not None else message
        print(text.encode('ascii','backslashreplace').decode('ascii'),flush=True)


def _voice_setup(root,choice=None):
    sys.path.insert(0,str(ROOT))
    from board import onboarding
    voice=onboarding.configure_voice(root,choice)
    if voice.get('show_prompt'):
        setup_message(onboarding.VOICE_PROMPT+'要开就加 --enable-voice。',
                      'Optional, off by default: local voice reading. Add --enable-voice to turn it on.')
    if voice.get('mode')=='enabled':
        setup_message('语音朗读推荐 CosyVoice（Apache-2.0）：'+voice['project_url']+'；安装说明：'+voice['install_url'],
                      'Voice reader: CosyVoice (Apache-2.0) '+voice['project_url']+'; installation '+voice['install_url'])
    return voice


def first_run_options(python,root,choice=None,voice_choice=None,night_watch_choice=None,*,detect_voice=False):
    sys.path.insert(0,str(ROOT))
    from board import onboarding,storage
    preferences=onboarding.configure_emotes(root,choice)
    if preferences['show_prompt']:
        setup_message(onboarding.EMOTE_PROMPT+'要装就加 --download-emotes，按 '+onboarding.EMOTE_GUIDE+' 操作。',
                      'Optional, off by default: Bilibili emotes (reactions use Unicode). Add --download-emotes and follow '+onboarding.EMOTE_GUIDE+'.')
    if preferences['guide']:
        setup_message('请安装者 AI 按 '+preferences['guide']+' 操作，本机数据目录：'+str(Path(root).resolve()),
                      'Installer AI: follow '+preferences['guide']+' using this project data directory: '+str(Path(root).resolve()))
    voice=_voice_setup(root,voice_choice) if detect_voice else onboarding.voice_preferences(root,detect_hardware=False)
    voice.setdefault('show_prompt',False)
    watch=onboarding.configure_night_watch(root,night_watch_choice)
    if watch.get('show_prompt'):
        setup_message(onboarding.NIGHT_WATCH_PROMPT+'要装就加 --install-night-watch。',
                      'Optional, off by default: the night watch checks the board every 10 minutes. Add --install-night-watch to install it.')
    if watch.get('choice')=='install' and watch.get('status') not in ['installed','registered','manual','preview']:
        show_prompt=watch.get('show_prompt',False)
        watch=register_night_watch(python,root)
        watch.update(choice='install',prompt_shown=True)
        storage.update_json(root,onboarding.PREFERENCES,lambda settings:settings.update(night_watch=watch))
        watch=onboarding.night_watch_preferences(root)
        watch['show_prompt']=show_prompt
    if watch.get('status')=='manual':
        command=watch['manual_command']
        fallback='Night watch manual setup: '+command if command.isascii() else 'Night watch needs manual setup. The exact command is saved in the project data: attachments/onboarding.json -> night_watch.manual_command. Installer: scripts/install_night_watch.py --install.'
        setup_message('守夜人手动接入：'+command,fallback)
        if watch.get('error'):setup_message(watch['error'])
        report=watch.get('report',{})
        for key in ['prepare_command','detail']:
            if report.get(key):setup_message(report[key])
    return dict(emotes=preferences,voice=voice,night_watch=watch)


def who_is_here(root):
    """Which assistants this computer has. One is enough; the board works with whoever is there."""
    sys.path.insert(0,str(ROOT))
    from board import roster
    able=roster.installed(root);names=lambda roles:', '.join(role+' ('+roster.COMMANDS[role]+')' for role in roles)
    missing=[role for role in roster.LEADS if role not in able]
    if able:
        out=roster.signed_out(able)
        return ('Assistants: '+names(able)+' - '+able[0]+' leads.'+(' Not installed: '+names(missing)+'.' if missing else '')
                +''.join('\nNot signed in: '+role+'. The owner runs "'+roster.SIGN_IN[role]+'" in a terminal.' for role in out))
    return 'No assistant yet. Install and sign in to one of '+names(missing)+'; the board picks it up by itself.'


FENCED='''This shell may not use the network: it runs inside an assistant's sandbox. A board started from here could not reach
any assistant. Run the same command again outside the sandbox (in Codex: ask to run it with escalated permissions).
To start a board that only shows its records, add --anyway.'''


def is_ours(port,workspace):
    """Whether the board that answers on this port keeps this very project."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/project',timeout=2) as response:return json.load(response).get('workspace_id')==workspace
    except (OSError,ValueError):return False


def last_words(log):
    try:return log.read_text(encoding='utf-8',errors='replace').strip().splitlines()[-1]
    except (OSError,IndexError):return '(empty)'


def main():
    a=parse_args();SPEAKS.update(language=getattr(a,'language','zh-CN'))
    if not getattr(a,'anyway',False):
        sys.path.insert(0,str(ROOT))
        from board import roster
        if roster.fenced():raise SystemExit(FENCED)
    env=ROOT/'.venv';python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.exists():subprocess.run([sys.executable,'-m','venv','--without-pip',str(env)],check=True)
    ready=subprocess.run([str(python),'-B','-c','import PIL'],capture_output=True)
    if ready.returncode and subprocess.run([str(python),'-B',str(ROOT/'scripts/install_deps.py')],cwd=ROOT).returncode:
        setup_message('Pillow 没装上，原因在上面。网断了，就把同一条命令再运行一次；总是很慢，先把 PIP_INDEX_URL 设成近一点的镜像，例如 https://pypi.tuna.tsinghua.edu.cn/simple。',
            'Pillow was not installed; the reason is above. If the connection broke, run the same command again. If it stays slow, set PIP_INDEX_URL to a mirror near you first.')
        raise SystemExit(1)
    start=[str(python),'-B','-m','board','start'];command=start+['--port',str(a.port)]
    said=[a.project] if a.project else []
    for option,value in [('--question',a.question),('--deliverable',a.deliverable),('--user-name',a.user_name)]:
        if value:said+=[option,value]
    if subprocess.run(start+said+['--language',getattr(a,'language','zh-CN'),'--init-only'],cwd=ROOT,stdin=subprocess.DEVNULL).returncode:raise SystemExit(1)
    first_run_options(python,ROOT/'data',getattr(a,'emotes',None),getattr(a,'voice',None),getattr(a,'night_watch',None))
    if a.agent:subprocess.run([str(python),'-B',str(ROOT/'scripts/patrol.py'),a.agent,'--auto'],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
    def next_steps():
        print(who_is_here(ROOT/'data'),flush=True)
        if a.agent:subprocess.run([str(python),'-B',str(ROOT/'scripts/onboarding.py'),'status',a.agent],cwd=ROOT,check=True)
    root=ROOT/'data';local=json.loads((root/'project.json').read_text(encoding='utf-8'));url=f'http://127.0.0.1:{a.port}';before=last_port()
    if before and before!=a.port and is_ours(before,local.get('workspace_id')):
        raise SystemExit(f'This board is already open at http://127.0.0.1:{before}. Stop it first to give it another port.')
    try:
        with urllib.request.urlopen(url+'/api/project',timeout=2) as response:running=json.load(response)
        if running.get('workspace_id')!=local.get('workspace_id'):raise SystemExit('Port belongs to another project; choose --port')
        with urllib.request.urlopen(url+'/api/me',timeout=2) as response:identity=json.load(response)
        if identity.get('listener')!='127.0.0.1':raise SystemExit('Restart this project with the current loopback-only entry')
        _voice_setup(root,getattr(a,'voice',None));print(url);next_steps();return
    except OSError:pass
    with (root/'server.log').open('ab') as log:
        child=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    sys.path.insert(0,str(ROOT));from board import storage
    storage.write(root/'service.json',dict(pid=child.pid,command=command,port=a.port,started=time.time()))
    for _ in range(80):
        if child.poll() is not None:raise SystemExit('The board did not start. The end of data/server.log: '+last_words(root/'server.log'))
        try:
            with urllib.request.urlopen(url+'/api/project',timeout=1) as response:running=json.load(response)
            if running.get('workspace_id')==local.get('workspace_id'):
                _voice_setup(root,getattr(a,'voice',None));print(url,flush=True);next_steps();return
        except OSError:time.sleep(.1)
    raise SystemExit('Startup is taking longer; inspect data/server.log')

if __name__=='__main__':main()
