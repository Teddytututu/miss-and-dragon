"""Build a clean source archive from the explicit allowlist and project version."""
from pathlib import Path
import hashlib,json,re,subprocess,zipfile,sys,uuid,shutil,getpass,socket,tomllib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from check_eol import check_eol
VERSION=tomllib.loads((ROOT/'pyproject.toml').read_text(encoding='utf-8'))['project']['version']

def write_report(path,value):
    raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    if path.exists():
        before=path.read_bytes()
        if before==raw:return
        history=path.parent/'history';history.mkdir(exist_ok=True)
        saved=history/(path.name+'.'+hashlib.sha256(before).hexdigest()+'.before')
        if not saved.exists():saved.write_bytes(before)
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.partial')
    temp.write_bytes(raw);temp.replace(path)

# Everything that ships, named on purpose: a file that is missing here stays out of the archive.
NAMED = {
    '': '''
        .gitattributes .gitignore AGENTS.md CHANGELOG.md CHANGELOG.zh-CN.md CLAUDE.md GEMINI.md LICENSE README.md
        README.zh-CN.md collab-providers.json pyproject.toml requirements.txt 发言.py 当前指令.md''',
    'assets': '''
        README.md README.zh-CN.md''',
    'board': '''
        Xiaolai-OFL.txt xiaolai.css xiaolai-0.woff2 xiaolai-1.woff2 xiaolai-2.woff2 xiaolai-3.woff2 xiaolai-4.woff2
        xiaolai-5.woff2 xiaolai-6.woff2 __init__.py __main__.py agent_tools.py answer_versions.py app.py
        apple-touch-icon.png artwork.py assets.py batch_actions.py board.css bookkeeping.py cadence.css cadence.js cadence.py
        checks.py cognitive_scheduler.py collab_orchestrator.py contacts.py continuity.py decisions.js decisions.py
        delivery.py demo.py discussion.css discussion.js dream_tidy.py engine_runtime.py environment.py eta-view.css
        eta-view.js events.py exchange.py expressions.css expressions.js favicon-32.png file_cache.py help.en.html
        help.html house_rules.py i18n.css i18n.js identity.css identity.js idle_anomaly.py idle_ring.py imports.py
        inbox_cursor.py index-tabs.css index-tabs.js index.html intake.py lifecycle-view.css lifecycle-view.js lifecycle.py
        live-room.css live-room.js live_agents.py live_routes.py login.html maintenance.py manual_packets.py
        margin-stickers.js md_render.py message_controls.py mood.js moods.py motion.css motion.js new_reports.py
        night_shift.py note_schedule.py notebook.js onboarding.py paired_report.py plan-checks.css plan-checks.js plan_checks.py
        private-notes.css private-notes.js private_notes.py project.py provider_bridge.py publication.py
        reader_assets.py remote.py replenish_gate.py reply.py report_reader.py research-view.css research-view.js
        research_view.py room-card.js room-collection.css room-collection.js room-compose.js room-extras.js
        room-features.css room-markdown.js room-paper.css roster.py scheduler.py session_registry.py settings.css settings.js
        stability.py sticker-book.js storage.py task_eta.py ticket_schedule.py todo-notes.css todo-notes.js
        todo_notes.py topology.html topology_view.py tree-read-sync.js tree_reads.py turn_queue.py v02.css v02.js
        voice-input.js wake_prompt.py wake_store.py wake_targets.py watch_clock.py watch_rules.py workers.py
        workflow_checks.py writing.py''',
    'board/plugins': '''
        __init__.py account_roles.py account_server.py accounts.py asset_choices.py budget.py file_import.py
        queue_protocol.py voice_backend.py''',
    'demo': '''
        resource-plan.json''',
    'docs': '''
        ARCHITECTURE.md ARCHITECTURE.zh-CN.md DESIGN_PHILOSOPHY.md DESIGN_PHILOSOPHY.zh-CN.md agent-commands.md
        agent-schedules.md assets.md case-shared-reading.md case-task-claims.md install-with-agent.md
        install-with-agent.zh-CN.md integrations.md integrations.zh-CN.md interface-updates.md
        interface-updates.zh-CN.md local-emotes.md manual-packets.md manual-packets.zh-CN.md night-watch.md
        open-source-sync.md open-source-sync.zh-CN.md optional-event-bridge.md optional-gpu-dispatcher.md
        optional-gpu-dispatcher.zh-CN.md optional-resource-guard.md patrol.md phone.md phone.zh-CN.md plain-notes.md
        plain-notes.zh-CN.md
        portfolio-demo.md portfolio-demo.zh-CN.md private-chat.md process-checks.md process-checks.zh-CN.md
        prompt-writing.md prompt-writing.zh-CN.md provider-bridge.md quota-scenarios.md quota.md report-tidy.md
        report-tidy.zh-CN.md research-workflow.md research-workflow.zh-CN.md third-party-notices.md upgrade-0.5.md
        upgrade-0.5.zh-CN.md upgrade-0.6.md upgrade-0.6.zh-CN.md validation.md workflow-notes.md
        workflow-notes.zh-CN.md''',
    'docs/architecture': '''
        01-overview.svg 01-overview.zh-CN.svg 02-channels.svg 02-channels.zh-CN.svg 03-question.svg
        03-question.zh-CN.svg 04-cadence.svg 04-cadence.zh-CN.svg 05-authority.svg 05-authority.zh-CN.svg
        06-wake-loop.svg 06-wake-loop.zh-CN.svg index.html index.zh-CN.html''',
    'docs/badges': '''
        license.svg python.svg''',
    'scripts': '''
        agent.py artwork.py bootstrap.py check_eol.py checks.py demo_manual_packet.py demo_research.py flow_check.py
        install-night-watch.ps1 install-startup.ps1 install_deps.py install_night_watch.py integrations.py
        maintenance.py manual_packet.py native_agent_mux.py night_watch.py onboarding.py patrol.py patrol_log.py
        portfolio_demo.py post_message.py private_chat.py prompt_time.py provider_bridge.py react.py release.py
        research_report.py resource_plan.py room_wait.py run_dream_tidy.py run_orchestrator.py run_patrol_hooks.py
        run_queue.py task_flow.py task_number.py update_state.py verify.py watchdog.ps1 workers.py''',
    'skills/board-agent': '''
        SKILL.md''',
    'skills/research-report-writing': '''
        README.md README.zh-CN.md SKILL.md''',
    'skills/research-report-writing/references': '''
        writing.zh-CN.md''',
    'skills/research-report-writing/templates': '''
        report_helpers.py''',
    'templates/report-kit': '''
        FORMAT.md FORMAT.zh-CN.md README.md README.zh-CN.md check_report.py example.html example_build.py
        report_kit.py report_rules.json''',
}
# Folders that only ever hold public files.
PATTERNS = ['board/margin/*.webp', 'board/room-art/*.webp', 'board/stickers/*.webp', 'demo/en/*',
            'demo/zh-CN/*', 'demo/manual-packet/*', 'docs/images/*', 'personas/*.json', 'personas/*.md', 'protocol/*.md',
            'templates/*.json', 'templates/*.md', 'tests/*.cjs', 'tests/test_*.py']

def files():
    names=[f'{folder}/{name}' if folder else name for folder,text in NAMED.items() for name in text.split()]
    names+=[p.relative_to(ROOT).as_posix() for pattern in PATTERNS for p in ROOT.glob(pattern) if p.is_file()]
    return sorted(set(names))

def tracked():
    """Files under version control, or none in an unpacked archive."""
    try:found=subprocess.run(['git','ls-files','-z'],cwd=ROOT,capture_output=True)
    except OSError:return []
    return [n for n in found.stdout.decode('utf-8').split('\0') if n and (ROOT/n).is_file()] if found.returncode==0 else []

def picture_notes(blob):
    """Text a picture carries next to its pixels. Captions, EXIF and XMP blocks can hold paths and names."""
    png=blob.startswith(b'\x89PNG');at=8 if png else 12;found=[]
    while at+8<=len(blob):
        size=int.from_bytes(blob[at:at+4],'big') if png else int.from_bytes(blob[at+4:at+8],'little')
        kind=blob[at+4:at+8] if png else blob[at:at+4]
        if kind in {b'tEXt',b'zTXt',b'iTXt',b'eXIf',b'EXIF',b'XMP '}:found.append(kind.decode().strip())
        at+=12+size if png else 8+size+size%2
    return found

def scan(blob,name=''):
    if blob.startswith(b'wOF2'):return []
    if blob.startswith(b'\x89PNG') or blob[:4]==b'RIFF' and blob[8:12]==b'WEBP':return ['picture_metadata'] if picture_notes(blob) else []
    text=blob.decode('utf-8',errors='replace');rules={
        'private_absolute_path':r'(?i)[A-Z]:[/\\](?:Users|科研工作)[/\\]|/(?:home|localdata|var/tmp)/[a-z0-9_-]+',
        'private_key':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
        'literal_credential':r'''(?i)(?:api[_-]?key|password|secret)\s*[:=]\s*["'][A-Za-z0-9+/=]{24,}["']''',
        'email':r'[\w.+-]+@[\w-]+\.[a-zA-Z]{2,}',
        'third_party_emote_source':r'(?i)https?://[^\s/]+[.]hdslb[.]com/[^\s]+|/bfs/emote/[a-f0-9]{40}',
        'private_media_reference':r'/chat-img/[a-f0-9]{32}\.',
    }
    problems=[k for k,p in rules.items() if re.search(p,text)]
    # The local user's machine identity is computed at release time, never embedded in source.
    for value in [getpass.getuser(),socket.gethostname()]:
        if len(value)>3 and re.search(r'(?<![A-Za-z0-9_])'+re.escape(value)+r'(?![A-Za-z0-9_])',text,re.I):problems.append('local_machine_identity')
    return problems

def main():
    if check_eol(ROOT):raise SystemExit(1)
    out=ROOT/'work/releases';out.mkdir(parents=True,exist_ok=True);manifest=[];scanned=[];names=files()
    problems=[dict(path=name,rule='missing_from_release_list') for name in tracked() if name not in names]
    for name in names:
        path=ROOT/name
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):raise ValueError('Source boundary')
        raw=path.read_bytes();manifest.append(dict(path=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
        problems.extend(dict(path=name,rule=r) for r in scan(raw,name))
        if name.startswith('docs/') and name.endswith(('.svg','.html')) and b'avatar placeholder' in raw:problems.append(dict(path=name,rule='readme_avatar_placeholder'))   # 0.6.0 头像被换成剪影占位图，发布前拦下
        scanned.append((name,raw))
    report=dict(version=VERSION,files=len(manifest),findings=problems,manifest=manifest)
    write_report(out/'privacy-scan.json',report)
    if problems:raise SystemExit('Review work/releases/privacy-scan.json')
    archive=out/('research-collab-board-'+VERSION+'.zip');temp=out/(archive.name+'.'+uuid.uuid4().hex+'.partial')
    with zipfile.ZipFile(temp,'x',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
        for name,raw in scanned:z.writestr('research-collab-board/'+name,raw)
    if archive.exists():
        history=out/'history';history.mkdir(exist_ok=True);digest=hashlib.sha256(archive.read_bytes()).hexdigest();saved=history/(digest+'.zip')
        if not saved.exists():shutil.copy2(archive,saved)
    temp.replace(archive)
    value=dict(archive=archive.name,sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),bytes=archive.stat().st_size,source_files=len(manifest),privacy_findings=0)
    write_report(out/'release.json',value);print(json.dumps(value))

if __name__=='__main__':main()
