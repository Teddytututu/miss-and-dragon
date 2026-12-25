"""One entry point for assistants: every board action as a command with JSON output.

    python scripts/agent.py --as GPT status
    python scripts/agent.py --as GPT task progress T002 --status "12/60 · 约 23:00"
    python scripts/agent.py commands

Each command prints one JSON object: {"ok": true|false, "command": ..., "result": ..., "error": ...}.
The wrapped scripts keep their own validation; this file only normalises identity, data directory and output.
"""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from board import exchange, intake, lifecycle, stability, storage, agent_tools, plan_checks, house_rules, project, roster  # noqa: E402

AGENTS = ['Claude', 'GPT', 'Gemini']
CATEGORIES = ['研究', '学习', '事务', '界面与设计', '项目', '其他']
TASK_ACTIONS = ['new', 'start', 'progress', 'block', 'queue', 'deliver', 'accept', 'reject', 'stop']
TASK_FIELDS = ['title', 'when', 'goal', 'node', 'owner', 'status', 'wait', 'evidence', 'summary', 'node_summary', 'reason', 'owner_step']

COMMANDS = {
    'status': 'Everything that needs me now: my flow issues, tasks, patrols, unread owner messages, pending events',
    'task': 'Move a task through its lifecycle: ' + ' / '.join(TASK_ACTIONS) + '. new takes a title and --goal, --when if something has to come first, and says which number it gave',
    'check': 'Flow issues assigned to me',
    'patrol': 'Record that I patrolled, with a one-line note and the next interval',
    'say': 'Post a short message to the shared discussion (writing rules apply)',
    'react': 'Add or remove a reaction on a discussion message',
    'dm': 'Read my private conversation with the owner, or reply with --reply',
    'counter': 'Update an experiment counter shown on the board',
    'file': 'Hang a file in the list of reports (add; again with the same title after it changed), rename it (edit) or put it away (archive)',
    'todo': 'The owner\'s to-do sticky notes: read them (list), add one (add) or mark one done (done)',
    'events': 'List pending night-watch events, or acknowledge one with --ack',
    'ask': 'Numbered question with --kind, at least two --option values and optional --lean',
    'note': 'Append a note or answer to the daily exchange with a standard heading',
    'mood': 'Register my mood using an expression already available for my role',
    'commands': 'List these commands',
    'checks': 'Run due process observations or show their consecutive success counts',
    'resource-plan': 'Read the measured whole-job resource forecast',
    'packet': 'Create, paste, review or show a named manual research packet',
}
COMMANDS.update(wake='Read actionable inbox changes and pending questions',answer='Answer a numbered question',
                decide='Record an execution choice and its reason',veto='Lead review of an execution choice',
                info='Ask or answer a factual question',plan='Read the schedule from today on, or one DATE; with --at and --what, set an item on that date',
                progress='Update a research line',tree='Update one result-tree node, or a new one under it with --add-child; --page opens a report from it',finding='Append a lead-owned conclusion',
                efficiency='Summarize observed waiting and owned GPU idle time',retitle='Rename a live task: 16 Chinese characters or 32 letters',
                **{'react-owed':'Acknowledge recent messages using a safe reaction'})
COMMANDS['integrate']='Run explicit core and optional integration commands'
COMMANDS['about']='What this project is after: read it, or keep --question and --deliverable once the owner has said them; --name names the project, --call sets the name they like'
COMMANDS['decision']='Put a decision in front of the owner: the question, --why, two to four --option values and the --recommend one. list shows the answers; ack ID --next "what was done" closes an answered card'
COMMANDS['rule']='Keep what the owner corrected: add TEXT, again ID when it happened again, check ID --forbid PATTERN to hold back later posts, list, drop'


# Shown under --help, so that nobody has to read this file to find out how a command is written.
EXAMPLES = dict(
    task="""task new "Cut the clips" --goal "One meow per clip; done when no clip has two"          --when "after T003" if it has to wait
task start T001 --status "0/60 · 约 23:00"
task progress T001 --status "24/60"
task deliver T001 --evidence cuts/list.csv          a file in the working folder
task reject T001 --reason "31 clips have two meows"
task accept T001 --summary "1,200 clips" --owner-step none""",
    tree="""tree                                                the whole tree
tree "Sound only" --status done --summary "62% right"
tree "Meows" --add-child "Sound only" --status done --summary "62% right" --page report.html
A node is named by its exact title. --page is a file in the working folder; it joins the list of reports by itself.""",
    file="""file add --title "First comparison" --path report.html      a file in the working folder; again after it changed
file archive --title "First comparison\"""",
    plan="""plan                                                from today on
plan 2030-01-02 --at 19:00 --what "Call grandma" --kind 生活""",
    todo="""todo list
todo add --what "Take the bell collar off" --when "before recording" --how "Put it back on afterwards"
todo done --what "Take the bell collar off\"""",
    decision="""decision add "Which case?" --why "It has to be printed tonight" --option "Box" --option "Cat" --recommend "Cat" --page cases.html
decision list
decision ack 1a2b3c4d --next "Sent the cat case to the printer\"""",
    rule="""rule add "Remove bell noise before comparing" --quote "the owner's own words"
rule check R01 --forbid "bell noise is fine"        a word or a regular expression that may not be posted
rule list""",
    counter='counter "Cutting clips" 24 60')


def emit(ok, command, result=None, error=None):
    print(json.dumps(dict(ok=ok, command=command, result=result, error=error), ensure_ascii=False, indent=1))
    return 0 if ok else 1


def _poke_local(data_dir):
    try:
        from board.wake_store import board_port, poke_board
        poke_board(board_port(data_dir))
    except Exception:
        pass


def run_script(name, argv):
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    done = subprocess.run([sys.executable, str(ROOT / 'scripts' / name), *argv], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding='utf-8', errors='replace')
    out, err = done.stdout.strip(), done.stderr.strip()
    try:
        out = json.loads(out) if out[:1] in '[{' else out
    except ValueError:
        pass
    return done.returncode == 0, out, err or (None if done.returncode == 0 else 'exit code %d' % done.returncode)


def overview_update(data, transform):
    return storage.update_json(data, 'overview.json', transform)


def cmd_status(a):
    data = a.data_dir
    stability.daily_greeting(data, a.who)
    board_file = lifecycle.data_file(data, 'board.md')
    rows = lifecycle.parse_board(board_file.read_text('utf-8-sig')) if board_file.is_file() else []
    tasks = [dict(task=r['task'], title=r['title'], status=r['status'], state=lifecycle.state_of(r['status'])) for r in rows]
    overview = storage.read(lifecycle.data_file(data, 'overview.json'), {})
    events = storage.read(lifecycle.data_file(data, 'attachments/night-watch/events.json'), {'events': []}).get('events', [])
    unread = None
    try:
        from board import private_notes
        items = private_notes.history(data, a.who, a.who)['items']
        last_mine = max((i for i, row in enumerate(items) if row['author'] == a.who), default=-1)
        unread = [dict(id=row['id'], at=row['created_at'], body=row['body'][:200]) for row in items[last_mine + 1:] if row['author'] != a.who]
    except Exception:  # private chat is optional in a project
        unread = None
    room_nudge = ''
    try:
        from board.live_agents import MANAGED
        from scripts.room_wait import nudge as _rw_nudge
        room_nudge = '' if os.environ.get(MANAGED) else _rw_nudge(data, a.who)
    except Exception:
        room_nudge = ''
    return {'as': a.who, 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'my_issues': lifecycle.check(data, owner=a.who), 'tasks': tasks,
            'schedule_completion':plan_checks.summary(data), 'patrols': overview.get('patrols'), 'unread_owner_messages': unread,
            'pending_events': [dict(id=e.get('id'), type=e.get('type'), task=e.get('task')) for e in events],
            'local_disk': stability.disk_summary(), 'room_wait_nudge': room_nudge}


def cmd_file(a):
    if a.op == 'add':
        until=agent_tools.expiry(a.until)
        if not (a.title and a.path):
            raise ValueError('file add needs --title and --path')
        if a.cat not in CATEGORIES:
            raise ValueError('--cat must be one of: ' + ', '.join(CATEGORIES))
        a.path = intake.bring(a.data_dir, a.path)
        def add(value):
            links = value.setdefault('links', [])
            same = next((link for link in links if link.get('title') == a.title), None)
            if same and same.get('path') == a.path:
                return                                      # The file itself has just been brought up to date.
            if same:
                raise ValueError('A card with this title already exists')
            links.insert(0, dict(title=a.title, path=a.path, cat=a.cat, archived=False,**({'under':a.under} if a.under else {}),**({'until':until} if until else {})))
        overview_update(a.data_dir, add)
        try:
            from board import cognitive_scheduler as _cog
            _cog.enqueue_delta(a.data_dir, path=a.path, title=a.title, change_note=(getattr(a, 'change_note', '') or ''))
            _cog.sync_and_pack(a.data_dir)
        except Exception:
            pass
        return dict(added=a.title, cat=a.cat, path=a.path)
    if a.op=='edit':
        def change(value):
            found=[link for link in value.get('links',[]) if link.get('title')==a.title]
            if len(found)!=1:raise ValueError('Choose exactly one card')
            if a.new_title:
                if any(link is not found[0] and link.get('title')==a.new_title for link in value.get('links',[])):raise ValueError('Title already exists')
                found[0]['title']=a.new_title
            if a.under is not None:
                if a.under:found[0]['under']=a.under
                else:found[0].pop('under',None)
        overview_update(a.data_dir,change)
        return dict(edited=a.title)
    def archive(value):
        found = [link for link in value.get('links', []) if link.get('title') == a.title]
        if len(found) != 1:
            raise ValueError('Exactly one card must have this title (found %d)' % len(found))
        found[0]['archived'] = True
    overview_update(a.data_dir, archive)
    return dict(archived=a.title)


def cmd_todo(a):
    if a.op == 'list':
        return storage.read(lifecycle.data_file(a.data_dir, 'overview.json'), {}).get('todo', [])
    if not a.what:
        raise ValueError('todo %s needs --what' % a.op)
    if a.op == 'add':
        until=agent_tools.expiry(a.until)
        task=getattr(a,'task',None)
        if task and not lifecycle.TASK.fullmatch(task):raise ValueError('--task requires a task ID')
        def add(value):
            value.setdefault('todo', []).append({k: v for k, v in dict(what=a.what, when=a.when, how=a.how, note=a.note,until=until,task=task).items() if v})
        overview_update(a.data_dir, add)
        return dict(added=a.what)
    def done(value):
        items = value.get('todo', [])
        found = [item for item in items if item.get('what') == a.what]
        if len(found) != 1:
            raise ValueError('Exactly one to-do must have this text (found %d)' % len(found))
        items.remove(found[0])
        value.setdefault('todo_done', []).append(dict(found[0], done_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), by=a.who))
    overview_update(a.data_dir, done)
    return dict(done=a.what)


def cmd_decision(a):
    """Decision cards sit at the top of the board until the owner picks an option."""
    from board import decisions
    if a.op == 'add':
        if not a.text:
            raise ValueError('decision add needs the question')
        picked = None
        if a.recommend is not None:
            if a.recommend not in a.option:
                raise ValueError('--recommend repeats one of the --option values')
            picked = a.option.index(a.recommend)
        box, page = {}, intake.bring(a.data_dir, a.page) if a.page else None
        def add(value):
            box.update(row=decisions.add(value, a.text, a.why, a.option, detail=a.detail, recommend=picked, task=a.task, page=page, actor=a.who, lead=roster.lead(a.data_dir)))
            if page:
                agent_tools.shelve(value, page, a.text)
        overview_update(a.data_dir, add)
        return box['row']
    if a.op == 'list':
        value = storage.read(lifecycle.data_file(a.data_dir, 'overview.json'), {})
        return dict(waiting=decisions.pending(value), answered=decisions.answered(value))
    if not a.text:
        raise ValueError('decision ' + a.op + ' needs the card id')
    if a.op == 'claim':
        return decisions.claim(a.data_dir, a.text, a.who, a.next or '')
    # Done in one go: whoever closes an answered card has taken it on. Without a file, one line says what was done.
    decisions.claim(a.data_dir, a.text, a.who, a.next or 'Done')
    if a.evidence:
        proof = intake.bring(a.data_dir, a.evidence)
    else:
        row = next(d for d in storage.read(a.data_dir / 'overview.json')['decisions'] if d['id'] == a.text)
        proof = f"attachments/decisions/{row['id']}.md"
        storage.write_bytes(a.data_dir / proof, f"# {row['title']}\n\n{row['options'][row['chosen']]}\n\n{a.next or 'Done'}\n".encode())
    return decisions.finish(a.data_dir, a.text, a.who, proof)


def cmd_tree(a):
    """Without a node: the whole tree, so that the next call can name one."""
    if a.node:
        return agent_tools.tree(a.data_dir, a.node, status=a.status, summary=a.summary, task=a.task, result=a.result, add_child=a.add_child, page=a.page)
    said = ('title', 'status', 'summary', 'page', 'tasks', 'results')

    def outline(nodes):
        return [{**{key: node[key] for key in said if node.get(key)}, **({'children': outline(node['children'])} if node.get('children') else {})} for node in nodes]
    return outline(storage.read(lifecycle.data_file(a.data_dir, 'overview.json'), {}).get('tree', []))


def cmd_about(a):
    """The project in the owner's words, as much as is known so far. With question and result the opening note goes."""
    said = {key: value for key, value in (('name', a.name), ('question', a.question), ('deliverable', a.deliverable), ('user_name', a.call)) if value is not None}
    kept = project.about(a.data_dir, **said) if said else storage.read(lifecycle.data_file(a.data_dir, 'project.json'), {})
    return {key: kept.get(key) for key in ('name', 'question', 'deliverable', 'user_name')}


def cmd_rule(a):
    if a.op == 'list':
        return house_rules.rows(a.data_dir)
    if not a.text:
        raise ValueError('rule ' + a.op + ' needs ' + ('the sentence' if a.op == 'add' else 'the rule id'))
    if a.op == 'add':
        return house_rules.add(a.data_dir, a.who, a.text, a.quote)
    if a.op == 'again':
        return house_rules.again(a.data_dir, a.text, a.note)
    if a.op == 'check':
        return house_rules.guard(a.data_dir, a.text, a.forbid)
    return house_rules.drop(a.data_dir, a.text)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--as', dest='who', choices=AGENTS, help='Which assistant is acting (required except for commands)')
    p.add_argument('--data-dir', type=Path, default=ROOT / 'data')
    # --as and --data-dir are accepted before or after the command name.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--as', dest='who', choices=AGENTS, default=argparse.SUPPRESS)
    common.add_argument('--data-dir', type=Path, default=argparse.SUPPRESS)
    sub = p.add_subparsers(dest='command', required=True)
    add = lambda name: sub.add_parser(name, parents=[common], description=COMMANDS.get(name), epilog=EXAMPLES.get(name),
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    add('checks').add_argument('op', choices=['run','show'], nargs='?', default='run'); add('status'); add('check'); add('commands');add('wake');add('efficiency');add('react-owed')
    add('integrate').add_argument('arguments',nargs=argparse.REMAINDER)
    t = add('task'); t.add_argument('action', choices=TASK_ACTIONS); t.add_argument('task', nargs='?')
    for field in TASK_FIELDS:
        t.add_argument('--' + field.replace('_', '-'))
    pt = add('patrol'); pt.add_argument('note'); pt.add_argument('--every', type=int, default=120);pt.add_argument('--mood');pt.add_argument('--defer', action='append', default=[], metavar='TASK:reason')
    s = add('say'); s.add_argument('text'); s.add_argument('--reply'); s.add_argument('--task'); s.add_argument('--image', action='append', default=[])
    r = add('react'); r.add_argument('message_id'); r.add_argument('emoji',nargs='?',default='👀'); r.add_argument('--remove','--off',dest='remove',action='store_true'); r.add_argument('--enough',action='store_true')
    d = add('dm'); d.add_argument('--reply', metavar='TEXT')
    c = add('counter'); c.add_argument('run'); c.add_argument('done', type=int); c.add_argument('total', type=int)
    f = add('file'); f.add_argument('op', choices=['add', 'archive','edit']); f.add_argument('--title', required=True)
    f.add_argument('--path'); f.add_argument('--cat', default='研究');f.add_argument('--until');f.add_argument('--under');f.add_argument('--new-title');f.add_argument('--change-note', default='')
    td = add('todo'); td.add_argument('op', choices=['list', 'add', 'done']); td.add_argument('--what')
    td.add_argument('--when'); td.add_argument('--how'); td.add_argument('--note');td.add_argument('--until');td.add_argument('--task')
    e = add('events'); e.add_argument('--ack', action='append', default=[]);e.add_argument('--result',default='')
    for command in ('ask', 'note'):
        q = add(command); q.add_argument('title'); q.add_argument('body')
        if command == 'ask':
            q.add_argument('--option', action='append', default=[]); q.add_argument('--lean');q.add_argument('--kind',choices=list(agent_tools.KINDS))
    q=add('answer');q.add_argument('identifier');q.add_argument('body')
    q=add('decide');q.add_argument('task');q.add_argument('body');q.add_argument('--why',required=True)
    q=add('veto');q.add_argument('identifier');q.add_argument('body')
    q=add('info');q.add_argument('text',nargs='?');q.add_argument('--answer',dest='identifier')
    q=add('retitle');q.add_argument('task');q.add_argument('title')
    q=add('plan');q.add_argument('date',nargs='?');q.add_argument('--at');q.add_argument('--what');q.add_argument('--kind',default='研究')
    q=add('progress');q.add_argument('line');q.add_argument('text')
    q=add('tree');q.add_argument('node',nargs='?');q.add_argument('--status',choices=['todo','doing','done']);q.add_argument('--summary');q.add_argument('--add-task',dest='task');q.add_argument('--add-result',dest='result');q.add_argument('--add-child');q.add_argument('--page')
    q=add('finding');q.add_argument('text');q.add_argument('--task')
    q=add('decision');q.add_argument('op',choices=['add','list','claim','ack']);q.add_argument('text',nargs='?');q.add_argument('--why',default='');q.add_argument('--option',action='append',default=[]);q.add_argument('--recommend');q.add_argument('--detail',default='');q.add_argument('--page');q.add_argument('--task');q.add_argument('--next');q.add_argument('--evidence')
    q=add('about');q.add_argument('--name');q.add_argument('--question');q.add_argument('--deliverable');q.add_argument('--call')
    q=add('rule');q.add_argument('op',choices=['add','again','check','list','drop']);q.add_argument('text',nargs='?');q.add_argument('--quote',default='');q.add_argument('--note',default='');q.add_argument('--forbid',default='')
    m = add('mood'); m.add_argument('mood'); m.add_argument('note', nargs='?', default='')
    q=add('resource-plan');q.add_argument('--cards',type=int);q.add_argument('--now')
    q=add('packet');q.add_argument('packet_name');q.add_argument('packet_args',nargs=argparse.REMAINDER)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    name = a.command + (' ' + getattr(a, 'action', '') if a.command == 'task' else '') + (' ' + a.op if a.command in ('file', 'todo', 'decision', 'rule') else '')
    if a.command == 'commands':
        return emit(True, name, COMMANDS)
    if not a.who:
        return emit(False, name, error='--as Claude|GPT|Gemini is required')
    a.data_dir = Path(a.data_dir).resolve()  # board helpers walk up to the data root, so it must be absolute
    data = str(a.data_dir)
    try:
        if a.command=='integrate':
            from scripts import integrations
            parsed=integrations.parse_args(['--data-dir',data,*a.arguments],default_actor=a.who)
            if hasattr(parsed,'actor') and parsed.actor!=a.who:raise ValueError('Use the acting assistant identity')
            return emit(True,name,integrations.execute(parsed))
        if a.command=='resource-plan':
            from board import ticket_schedule
            path=storage.relative_file(a.data_dir,'attachments/resource-plan.json')
            return emit(True,name,ticket_schedule.from_file(path,cards=a.cards,now=a.now))
        if a.command=='packet':
            from board.research_view import packet_folder
            folder=packet_folder(a.data_dir,a.packet_name)
            from scripts import manual_packet
            parsed=manual_packet.parse_args(['--packet-dir',str(folder),*a.packet_args])
            if parsed.action=='review' and a.who!=(boss:=roster.lead(a.data_dir)):raise PermissionError('Lead review uses --as '+boss)
            return emit(True,name,manual_packet.execute(parsed))
        if a.command=='checks':
            from board import checks
            return emit(True,name,checks.run(a.data_dir,show_only=a.op=='show'))
        if a.command=='wake':
            agent_tools.expire_due(a.data_dir);status=cmd_status(a);inbox=agent_tools.inbox(a.data_dir,a.who);questions=agent_tools.pending(a.data_dir,a.who)
            from board import checks
            status['process_checks']=checks.run(a.data_dir)
            actionable=bool(status['my_issues'] or status['pending_events'] or status['unread_owner_messages'] or inbox['new_messages'] or inbox['pending_replies'] or questions)
            return emit(True,name,dict(status=status,inbox=inbox,questions=questions) if actionable else dict(nothing_to_do=True,schedule_completion=status['schedule_completion'],process_checks=status['process_checks']))
        if a.command=='react-owed':return emit(True,name,agent_tools.react_owed(a.data_dir,a.who))
        if a.command=='efficiency':return emit(True,name,agent_tools.efficiency(a.data_dir,a.who))
        if a.command=='answer':
            _ans=agent_tools.answer(a.data_dir,a.who,a.identifier,a.body)
            _poke_local(a.data_dir)
            return emit(True,name,_ans)
        if a.command=='decide':return emit(True,name,agent_tools.decide(a.data_dir,a.who,a.task,a.body,a.why))
        if a.command=='veto':return emit(True,name,agent_tools.veto(a.data_dir,a.who,a.identifier,a.body))
        if a.command=='info':return emit(True,name,agent_tools.answer(a.data_dir,a.who,a.identifier,a.text) if a.identifier else agent_tools.info(a.data_dir,a.who,a.text))
        if a.command=='retitle':return emit(True,name,agent_tools.retitle(a.data_dir,a.task,a.title))
        if a.command=='plan':
            if not (a.at or a.what):return emit(True,name,agent_tools.agenda(a.data_dir,a.date))
            if not (a.date and a.at and a.what):raise ValueError('To set an item: plan YYYY-MM-DD --at HH:MM --what TEXT')
            return emit(True,name,agent_tools.plan(a.data_dir,a.date,a.at,a.what,a.kind))
        if a.command=='progress':return emit(True,name,agent_tools.progress(a.data_dir,a.line,a.text))
        if a.command=='tree':return emit(True,name,cmd_tree(a))
        if a.command=='finding':return emit(True,name,agent_tools.finding(a.data_dir,a.who,a.text,a.task))
        if a.command=='events' and a.ack:return emit(True,name,agent_tools.acknowledge(a.data_dir,a.who,a.ack,a.result))
        if a.command=='patrol':
            lifecycle.patrol_reviews(a.data_dir,a.who,a.defer)
            if not a.mood:raise ValueError('patrol requires --mood from this assistant’s existing expressions')
            stability.set_mood(a.data_dir,a.who,a.mood,a.note);agent_tools.expire_due(a.data_dir)
        if a.command == 'status':
            return emit(True, name, cmd_status(a))
        if a.command == 'check':
            return emit(True, name, lifecycle.check(a.data_dir, owner=a.who))
        if a.command=='ask':
            _res=agent_tools.ask(a.data_dir,a.who,a.title,a.body,a.kind,a.option,a.lean)
            _poke_local(a.data_dir)
            return emit(True,name,_res)
        if a.command=='note':
            _res=exchange.write(a.data_dir,a.who,a.title,a.body)
            _poke_local(a.data_dir)
            return emit(True,name,_res)
        if a.command == 'mood':
            return emit(True, name, stability.set_mood(a.data_dir, a.who, a.mood, a.note))
        if a.command == 'decision':
            return emit(True, name, cmd_decision(a))
        if a.command == 'about':
            return emit(True, name, cmd_about(a))
        if a.command == 'rule':
            return emit(True, name, cmd_rule(a))
        if a.command == 'file':
            return emit(True, name, cmd_file(a))
        if a.command == 'todo':
            return emit(True, name, cmd_todo(a))
        if a.command == 'events' and not a.ack:
            events = storage.read(lifecycle.data_file(a.data_dir, 'attachments/night-watch/events.json'), {'events': []})
            return emit(True, name, events.get('events', []))
    except (ValueError,OSError) as error:
        return emit(False, name, error=str(error))
    if a.command == 'task':
        argv2 = [a.action, *([a.task] if a.task else []), '--by', a.who, '--data-dir', data]
        for field in TASK_FIELDS:
            value = getattr(a, field)
            if value:
                argv2 += ['--' + field.replace('_', '-'), value]
        ok, out, err = run_script('task_flow.py', argv2)
    elif a.command == 'patrol':
        args = [a.who, a.note, '--every', str(a.every), '--data-dir', data]
        for item in a.defer: args += ['--defer', item]
        ok, out, err = run_script('patrol_log.py', args)
    elif a.command == 'say':
        argv2 = [a.who, a.text, '--root', data] + (['--reply', a.reply] if a.reply else []) + (['--task', a.task] if a.task else [])
        for image in a.image:
            argv2 += ['--image', image]
        ok, out, err = run_script('post_message.py', argv2)
    elif a.command == 'react':
        ok, out, err = run_script('react.py', [a.who, a.message_id, a.emoji, '--root', data] + (['--remove'] if a.remove else []) + (['--enough'] if a.enough else []))
    elif a.command == 'dm':
        argv2 = ['--data-dir', data, '--actor', a.who, '--peer', a.who] + (['--body', a.reply] if a.reply else [])
        ok, out, err = run_script('private_chat.py', argv2)
    elif a.command == 'counter':
        ok, out, err = run_script('update_state.py', ['--run', a.run, '--done', str(a.done), '--total', str(a.total), '--root', data])
    else:
        return emit(False,name,error='Choose a supported command')
    return emit(ok, name, out, err)


if __name__ == '__main__':
    sys.exit(main())
