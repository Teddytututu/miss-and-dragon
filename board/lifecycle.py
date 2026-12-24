"""File-backed task transitions, deadline checks and visible assistant patrols."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from . import cadence
import re

from . import intake, maintenance, roster, storage

LEAD_ACTIONS = {'new', 'accept', 'reject', 'stop'}
ACTIONS = LEAD_ACTIONS | {'start', 'progress', 'block', 'deliver', 'queue'}
ROLES = ('Claude', 'GPT')      # These two keep a patrol of their own.
ACTORS = (*ROLES, 'Gemini')     # Everyone who can take, deliver or review a task.
REVIEWS = {'accept', 'reject'}
TASK = re.compile(r'T\d+')
COUNTS = re.compile(r'^(\d+)\s*/\s*(\d+)(?:\s|$)')
CHINESE = re.compile('[\u3400-\u9fff]')
TOO_LONG = 'Task names use at most 16 Chinese characters or 32 letters, on one line'


def data_file(root, relative):
    path = storage.relative_file(root, relative)
    current = path
    while current != root:
        if getattr(current, 'is_junction', lambda: False)():
            raise ValueError('Project-local regular path required')
        current = current.parent
    return path


def moment(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.astimezone()
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str):
        try:
            return moment(datetime.fromisoformat(value.strip().replace('Z', '+00:00')))
        except ValueError:
            pass
    return None


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '').replace('|', '／')).strip()


def fits(title):
    """A task name is one short line: 16 Chinese characters, or 32 letters."""
    return 0 < sum(2 if CHINESE.match(letter) else 1 for letter in title) <= 32 and not re.search(r'[\r\n|]', title)


def state_of(status):
    text = str(status or '').strip()
    for state, pattern in [
        ('stopped', r'^(stopped|cancelled|已停|取消)'),
        ('accepted', r'^(accepted|通过|已完成|完成)'),
        ('delivered', r'^(delivered|已交|待验收)'),
        ('rejected', r'^(rejected|退回)'),
        ('blocked', r'^(blocked|卡住|受阻|失败)'),
        ('daily', r'^(daily|每日)'),
        ('queued', r'^(queued|排队|待领|条件满足就开工|暂停|等待|等)'),
    ]:
        if re.search(pattern, text, re.I):
            return state
    return 'running' if COUNTS.match(text) else 'unknown'


def parse_board(text):
    rows = []
    for index, line in enumerate(text.splitlines()):
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) >= 4 and TASK.fullmatch(cells[0]):
            rows.append(dict(task=cells[0], title=cells[1], status=cells[2], owner=cells[3],
                             updated_at=cells[4] if len(cells) > 4 else None, index=index, cells=cells))
    return rows


def similar_tasks(task, title, rows):
    """Advisory title overlap; the lead decides whether scopes duplicate work."""
    import unicodedata
    def plain(value):
        value = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', str(value))
        return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())
    title = plain(title)
    grams = {title[i:i+2] for i in range(len(title)-1)} - {'复测', '任务', '结果'}
    found = {}
    for row in rows:
        if row['task'] == task or row['task'] in found:
            continue
        candidate = plain(row['title'])
        shared = sum(g in candidate for g in grams)
        if title and (candidate == title or shared >= 2):
            found[row['task']] = dict(task=row['task'], title=row['title'], shared_fragments=shared)
    return sorted(found.values(), key=lambda row: (-row['shared_fragments'], row['task']))[:8]


def nodes(overview):
    def walk(node):
        yield node
        for child in node.get('children') or []:
            yield from walk(child)
    for node in overview.get('tree') or []:
        yield from walk(node)


def task_spec(root, task):
    folder = data_file(root, 'tasks')
    found = sorted(folder.glob(task + '-*.md'))
    if len(found) != 1:
        raise ValueError('Provide exactly one tasks/' + task + '-short-name.md specification')
    return data_file(root, found[0].relative_to(root))


def brief(task, title, goal, when, owner):
    """The task file for a task that was registered in one line."""
    labels, colon = (('交给', '开工条件', '做什么、怎么算做完'), '：') if CHINESE.search(title + goal) else (
        ('For', 'Starts when', 'What to do and what counts as done'), ': ')
    return f'# {task} {title}\n\n' + ''.join(f'- {label}{colon}{said}\n' for label, said in zip(labels, (owner, when, goal)))


# A clock time in a status is read and written on this computer's own clock; the tests pin a zone here.
CLOCK = None


def at_clock(day, hour, minute):
    value = datetime(day.year, day.month, day.day, hour, minute)
    return value.replace(tzinfo=CLOCK) if CLOCK else value.astimezone()


# Status text is read by the owner; internal process words belong in task files.
STATUS_JARGON = re.compile(r'attempt\d*|RAM\d+|准入|接线|代次|租约|桥接|占位|原队列|原调度|原断点|执剑者')
DECLARED_ETA = re.compile(r'(?:^|·)\s*约\s*(明天|\d{1,2}-\d{2})?\s*(\d{1,2}):(\d{2})\s*$')  # only a trailing “· 约 HH:MM” segment


def declared_eta(status, updated):
    match = DECLARED_ETA.search(status)
    if not match or updated is None:
        return None
    base = updated.astimezone(CLOCK)
    day = base.date()
    try:
        if match[1] == '明天':
            day += timedelta(days=1)
        elif match[1]:
            month, mday = match[1].split('-')
            day = day.replace(month=int(month), day=int(mday))
        result = at_clock(day, int(match[2]), int(match[3]))
    except ValueError:
        return None
    return result + timedelta(days=1) if not match[1] and result < base else result


def estimate_progress(root, task, status, at):
    """Estimate from the current counter's last twelve hours of recorded progress."""
    current = COUNTS.match(status)
    if not current:
        return None
    done, total = map(int, current.groups())
    if done >= total:
        return None
    samples = []
    for record in storage.lines(data_file(root, 'attachments/task-flow.jsonl')):
        if record.get('task') != task or record.get('action') not in {'start', 'progress'}:
            continue
        stamp = moment(record.get('at'))
        count = COUNTS.match(str(record.get('status', '')))
        if not stamp or not count or int(count[2]) != total or not 0 <= (at-stamp).total_seconds() <= 12*3600:
            continue
        completed = int(count[1])
        if not 0 <= completed <= total:
            continue
        if samples and completed < samples[-1][1]:
            samples = []  # Counter reset starts a new phase.
        samples.append((stamp, completed))
    if not samples or samples[-1][1] > done or samples[0][1] >= done:
        return None
    start, previous = samples[0]
    elapsed = (at-start).total_seconds()
    remaining = (total-done)*elapsed/(done-previous)
    return at+timedelta(seconds=remaining) if elapsed > 0 and 0 < remaining <= 7*86400 else None


def with_progress_eta(root, task, status, at):
    if DECLARED_ETA.search(status):
        return status
    estimate = estimate_progress(root, task, status, at)
    if estimate is None:
        return status
    local, current = estimate.astimezone(CLOCK), at.astimezone(CLOCK)
    days = (local.date()-current.date()).days
    day = '' if days == 0 else '明天 ' if days == 1 else local.strftime('%m-%d ')
    return re.sub(r'估不了[:：]\s*', '', status) + ' · 约 ' + day + local.strftime('%H:%M')


def newline_of(raw):
    return '\r\n' if b'\r\n' in raw else '\n'


def encode_like(text, original):
    """Retain the original BOM; callers keep existing line endings intact."""
    return (b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b'') + text.encode('utf-8')


def append_text(raw, text):
    newline = newline_of(raw)
    separator = b'' if not raw or raw.endswith(b'\n') else newline.encode()
    return raw + separator + text.replace('\r\n', '\n').replace('\n', newline).encode('utf-8')


def delivered_by(root, task):
    """Who handed this task in last."""
    rows = storage.lines(data_file(Path(root).resolve(), 'attachments/task-flow.jsonl'))
    return next((r.get('by') for r in reversed(rows) if r.get('task') == task and r.get('action') == 'deliver'), None)


def transition(root, action, task, *, by, now=None, **fields):
    root = Path(root).resolve()
    if by not in ACTORS or action not in ACTIONS or not (TASK.fullmatch(task) if task else action == 'new'):
        raise ValueError('Valid action, assistant role and T-number required')
    boss, alone = roster.lead(root), roster.alone(root)
    author = delivered_by(root, task) if action in REVIEWS else None
    if author == by and not alone:
        raise ValueError('Someone else reviews this task: ' + by + ' delivered it')
    if action in LEAD_ACTIONS and by != boss and not (action in REVIEWS and author == boss):
        raise ValueError(action + ' requires the research lead (' + boss + ')')
    required = {'new': ('title',), 'queue': ('when',), 'start': ('status',), 'progress': ('status',),
                'block': ('wait',), 'deliver': ('evidence',), 'accept': ('summary',),
                'reject': ('reason',), 'stop': ('reason',)}[action]
    for name in required:
        if not clean(fields.get(name)):
            raise ValueError(action + ' requires --' + name)
    # Acceptance states whether the owner still has a step; a real step becomes an owner to-do.
    if action == 'accept' and not clean(fields.get('owner_step')):
        raise ValueError('accept requires --owner-step: what the owner still has to do, or none')
    if action == 'new':
        words = clean(fields['title'])
        if not fits(words):
            raise ValueError(TOO_LONG)
        fields['when'] = clean(fields.get('when')) or ('现在就能开工' if CHINESE.search(words) else 'can start now')
    if action in {'start', 'progress'}:
        match = COUNTS.match(clean(fields['status']))
        if not match or not 0 <= int(match[1]) <= int(match[2]) or int(match[2]) == 0:
            raise ValueError('Running status requires 0 <= X <= N and N > 0: X/N')
    if action == 'start' and not DECLARED_ETA.search(clean(fields['status'])) and '估不了' not in fields['status']:
        raise ValueError('Start requires an ETA: X/N · 约 HH:MM, or X/N · 估不了：specific reason')
    if action == 'block' and not re.match(r'^(waiting for\s+\S|等\s*\S)', clean(fields['wait']), re.I):
        raise ValueError('Use --wait "waiting for WHO to DO WHAT"')
    if action == 'deliver':
        fields['evidence'] = intake.bring(root, fields['evidence'])
        if not data_file(root, fields['evidence']).is_file():
            raise ValueError('Evidence requires an existing file')
    owner, goal = fields.get('owner') or roster.hand(root), clean(fields.get('goal'))
    if action == 'new' and not task:
        if not goal:
            raise ValueError('new requires --goal: what to do and what counts as done')
        task = maintenance.reserve(root, owner, clean(fields['title']))
    at = moment(now) or datetime.now().astimezone()
    stamp = at.isoformat(timespec='seconds')
    # Resolve every output before the first write, including lock and history paths.
    paths = {key: data_file(root, value) for key, value in {
        'board': 'board.md', 'archive': 'tasks/archive.md', 'overview': 'overview.json',
        'state': 'attachments/state.json', 'log': 'attachments/task-flow.jsonl',
        'lock': '.write.lock', 'history': 'history', 'task_history': 'tasks/history',
        'attachment_history': 'attachments/history',
    }.items()}
    with storage.locked(root):
        board_before = paths['board'].read_bytes()
        text = board_before.decode('utf-8-sig')
        newline = newline_of(board_before)
        rows = parse_board(text)
        matches = [row for row in rows if row['task'] == task]
        archive_before = paths['archive'].read_bytes() if paths['archive'].exists() else b'# Task archive\n\n| ID | Task | Status | Owner | Updated |\n| --- | --- | --- | --- | --- |\n'
        archive = archive_before.decode('utf-8-sig')
        archived = {row['task'] for row in parse_board(archive)}
        if len(matches) > 1 or task in archived or (action == 'new') == bool(matches):
            raise ValueError('Task must be unique and active; new requires an unused ID')
        if action == 'new' and goal and not list(data_file(root, 'tasks').glob(task + '-*.md')):
            title = clean(fields['title'])
            spec = data_file(root, f"tasks/{task}-{re.sub(r'[^\w]+', '-', title).strip('-') or 'task'}.md")
            spec_before = brief(task, title, goal, clean(fields['when']), owner).encode()
        else:
            spec = task_spec(root, task)
            spec_before = spec.read_bytes()
        spec_text = spec_before.decode('utf-8-sig')
        row = matches[0] if matches else None
        current = state_of(row['status']) if row else None
        allowed = {'new': {None}, 'start': {'queued', 'blocked', 'rejected', 'unknown'}, 'progress': {'running'},
                   'block': {'queued', 'running', 'blocked', 'rejected'},
                   'queue': {'queued', 'running', 'blocked', 'rejected', 'unknown'},
                   'deliver': {'running', 'blocked', 'rejected'}, 'accept': {'delivered'},
                   'reject': {'delivered'}, 'stop': {'queued', 'running', 'blocked', 'rejected', 'delivered', 'daily', 'unknown'}}
        if current not in allowed[action]:
            raise ValueError('Transition ' + str(current) + ' -> ' + action + ' requires a valid lifecycle state')
        if action == 'deliver' and re.search(
                r'(?:Execution spec|执行规格)\s*[:：]\s*(?:experiment-design|实验设计)/E\d',
                spec_text, re.I):
            record = data_file(root, f'attachments/{task}/experiment-record.md')
            if not record.is_file():
                raise ValueError(f'Execution spec requires attachments/{task}/experiment-record.md')
            record_text = record.read_text(encoding='utf-8-sig')
            missing = [i for i in range(1, 10)
                       if not re.search(rf'^## {i}\. ', record_text, re.M)]
            if missing:
                raise ValueError('Experiment record requires sections 1-9; missing sections: '
                                 + ', '.join(map(str, missing)))
        overview = storage.read(paths['overview'], {})
        tree = list(nodes(overview))
        attached = [n for n in tree if n.get('title') == fields.get('node')]
        if action == 'new' and fields.get('node') and len(attached) != 1:
            raise ValueError('--node requires one existing result-tree title')
        state = storage.read(paths['state'], {'tasks': {}, 'runs': {}})
        status = {'new': lambda: 'queued: ' + clean(fields['when']), 'queue': lambda: 'queued: ' + clean(fields['when']),
                  'start': lambda: clean(fields['status']), 'progress': lambda: clean(fields['status']),
                  'block': lambda: 'blocked: ' + clean(fields['wait']), 'deliver': lambda: 'delivered · awaiting review',
                  'accept': lambda: 'accepted: ' + clean(fields['summary']),
                  'reject': lambda: 'rejected: ' + clean(fields['reason']), 'stop': lambda: 'stopped: ' + clean(fields['reason'])}[action]()
        if action in {'start', 'progress'}:
            status = with_progress_eta(root, task, status, at)
        cells = list(row['cells']) if row else [task, '[' + clean(fields['title']) + '](tasks/' + spec.name + ')', '', owner]
        cells[2] = status
        if action == 'start' and (by != boss or alone):
            cells[3] = by
        if len(cells) < 5:
            cells.append(stamp)
        else:
            cells[4] = stamp
        rendered = '| ' + ' | '.join(cells) + ' |'
        lines = text.splitlines(keepends=True)
        if row:
            if action in {'accept', 'stop'}:
                del lines[row['index']]
                archive_before = append_text(archive_before, rendered + '\n')
                archived.add(task)
            else:
                previous = lines[row['index']]
                ending = '\r\n' if previous.endswith('\r\n') else '\n' if previous.endswith('\n') else ''
                lines[row['index']] = rendered + ending
        else:
            if lines and not lines[-1].endswith('\n'):
                lines[-1] += newline
            if not any(re.match(r'^\|\s*:?-+', line) for line in lines):
                lines += [newline, '| ID | Task | Status | Owner | Updated |' + newline,
                          '| --- | --- | --- | --- | --- |' + newline]
            lines.append(rendered + newline)
        if action == 'new':
            for node in attached:
                node.setdefault('tasks', []).append(task)
        changed = []
        for node in tree:
            if task in (node.get('tasks') or []) and action in {'start', 'accept', 'stop'}:
                if fields.get('node_summary'):
                    node['summary'] = clean(fields['node_summary'])
                node['status'] = 'done' if all(t in archived for t in node['tasks']) else 'doing'
                changed.append(node.get('title'))
        if action in {'accept', 'stop'}:
            overview['runs'] = [r for r in overview.get('runs', []) if task not in (r.get('id'), r.get('task_id'))]
            for section in ('tasks', 'runs'):
                state.setdefault(section, {}).pop(task, None)
                for key, value in list(state[section].items()):
                    if isinstance(value, dict) and value.get('task_id') == task:
                        del state[section][key]
        else:
            state.setdefault('tasks', {}).setdefault(task, {}).update(status=status, owner=cells[3], updated_at=stamp, lifecycle_managed=True)
        record = dict(at=stamp, task=task, action=action, by=by, status=status,
                      evidence=fields.get('evidence'), tree_nodes=changed)
        if action == 'new':
            matches = similar_tasks(task, fields['title'], rows + parse_board(archive))
            if matches:
                record['similar_tasks'] = matches
                record['warnings'] = ['Similar previous task ' + m['task'] + ': ' + m['title'] +
                    '; compare its scope before starting duplicate work.' for m in matches]

        if '## Transition history' not in spec_text:
            spec_before = append_text(spec_before, '\n## Transition history\n')
        spec_before = append_text(spec_before, '- ' + stamp + ' · ' + by + ' · ' + action + ' · ' + status + ((' · ' + fields['evidence']) if action == 'deliver' else '') + '\n')
        storage.write_bytes(paths['board'], encode_like(''.join(lines), board_before))
        if action in {'accept', 'stop'}:
            storage.write_bytes(paths['archive'], archive_before)
        step = clean(fields.get('owner_step'))
        if action == 'accept' and step.lower() not in {'none', 'no', '-', '无', '没有'}:
            items = overview.setdefault('todo', [])
            if not any(task in str(i.get('note', '')) and i.get('what') == step for i in items):
                items.append(dict(what=step, when='after review', how='Ask in the room if anything is unclear',
                                  note=task + ' was accepted; this step needs you'))
        storage.write(paths['overview'], overview)
        storage.write(paths['state'], state)
        storage.write_bytes(spec, spec_before)
        storage.append(paths['log'], record)
    if action == 'deliver':
        try:
            from . import cognitive_scheduler as _cog
            _raw_title = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', str(cells[1])) if len(cells) > 1 else ''
            _clean_title = _cog.strip_machine_ids(_raw_title)
            _cog.enqueue_delta(
                root,
                path=str(fields.get('evidence') or task),
                title=_clean_title or str(fields.get('summary') or task),
                change_note=str(fields.get('summary') or ''),
            )
            _cog.sync_and_pack(root)
        except Exception:
            pass
    return record


def _worker_transition(root, action, lease, *, status=None):
    """Internal publication under the worker registry's existing project lock.

    Managed leases retain lifecycle status; unmanaged leases keep their generic
    compatibility fields. Public actions and Claude review authority stay separate.
    """
    root = Path(root).resolve()
    if action not in {'claim', 'heartbeat', 'release', 'status'}:
        raise ValueError('Internal worker action required')
    task_id = lease['task']
    if status is not None and (not isinstance(status, str) or not status.strip() or any(c in status for c in '\r\n|')):
        raise ValueError('Use one worker status cell')
    paths = {name: data_file(root, relative) for name, relative in {
        'state': 'attachments/state.json', 'log': 'attachments/task-flow.jsonl',
        'board': 'board.md', 'archive': 'tasks/archive.md',
        'history': 'history', 'attachment_history': 'attachments/history'}.items()}
    archive = paths['archive']
    if archive.exists() and any(r['task'] == task_id for r in parse_board(archive.read_text('utf-8-sig'))):
        if action == 'status':
            raise ValueError('Task is archived; use scripts/task_flow.py')
        return None
    state = storage.read(paths['state'], {'tasks': {}, 'runs': {}})
    task = state.setdefault('tasks', {}).get(task_id, {})
    if action == 'status':
        if task.get('lifecycle_managed'):
            raise ValueError('Managed task status uses scripts/task_flow.py with evidence and lead review')
        raw = paths['board'].read_bytes()
        matches = []
        for match in re.finditer(rb'(?m)^\|[^\r\n]*', raw):
            cells = match.group().decode('utf-8').split('|')
            if len(cells) >= 5 and cells[1].strip() == task_id:
                matches.append((match, cells))
        if len(matches) != 1:
            raise ValueError('Choose one existing board task')
        match, cells = matches[0]
        cells[3] = ' ' + status + ' '
        storage.write_bytes(paths['board'], raw[:match.start()] + '|'.join(cells).encode() + raw[match.end():])
        return None
    task = state['tasks'].setdefault(task_id, {})
    task.setdefault('owner', 'GPT')
    task.update(worker=lease['worker'], write_scopes=lease['scopes'], heartbeat_unix=lease['heartbeat'])
    if lease.get('estimated_completion'):
        task['estimated_completion'] = lease['estimated_completion']
    task['claimed_at'] = lease['started']
    managed = task.get('lifecycle_managed', False)
    state_key = 'worker_state' if managed else 'state'
    if action == 'release':
        task['released_at'] = lease['released']
        task[state_key] = 'handoff' if managed else 'review' if status == '待验收' else 'handoff'
    else:
        task[state_key] = 'in_progress'
    if status and not managed:
        task['status'] = status
    storage.write(paths['state'], state)
    if action in {'claim', 'release'}:
        record = dict(at=moment(lease['heartbeat']).isoformat(timespec='seconds'), task=task_id,
                      action=action, by='GPT', source='workers', worker=lease['worker'],
                      status=task.get('status', ''), worker_status=status)
        storage.append(paths['log'], record)
        return record
    return None


def desk(root, overview):
    """The assistants with a session of their own that looks around at set times. Only they are held to a patrol,
    a filled queue and a daily greeting; whoever works from the room alone is not."""
    here, patrols = roster.working(root), overview.get('patrols') or {}
    return [who for who in ROLES if who in here and patrols.get(who)]


def check(root, *, now=None, owner=None):
    root = Path(root).resolve()
    at = moment(now) or datetime.now().astimezone()
    def read_text(relative):
        path = data_file(root, relative)
        return path.read_text('utf-8-sig') if path.exists() else ''
    rows = parse_board(read_text('board.md'))
    archived_rows = parse_board(read_text('tasks/archive.md'))
    archived = {r['task'] for r in archived_rows}
    overview = storage.read(data_file(root, 'overview.json'), {})
    state = storage.read(data_file(root, 'attachments/state.json'), {})
    issues, patrolling = [], desk(root, overview)
    def add(who, task, code, what, fix):
        issues.append(dict(owner=who, task=task, code=code, what=what, fix=fix))
    # A task waiting on the owner needs a matching owner to-do, otherwise the owner never sees the pending step.
    todo_text = ' '.join(f"{t.get('what', '')} {t.get('note', '')}" for t in overview.get('todo', []))
    for row in rows:
        if re.search(r'(?i)(waiting (for|on) (the )?owner|等\s*(你|用户|大肥鱼|owner))', row.get('status', '')) and row['task'] not in todo_text:
            add('Claude', row['task'], 'owner_step_hidden', 'Task waits on the owner but no owner to-do names it',
                'Add an owner to-do whose note names the task')
    seen = set()
    for row in rows:
        task, status = row['task'], state_of(row['status'])
        if task in seen or task in archived:
            add('Claude', task, 'duplicate_task', 'Task ID occurs more than once', 'Review board and archive history')
        seen.add(task)
        if status in {'accepted', 'stopped'}:
            add('Claude', task, 'closed_on_board', 'Closed task remains active', 'Archive with task_flow.py')
        elif status == 'unknown':
            add('GPT', task, 'status_format', 'Task status requires the lifecycle format', 'Use task_flow.py')
        if status != 'rejected':
            body = DECLARED_ETA.sub('', row['status']).strip()
            jargon = sorted(set(STATUS_JARGON.findall(row['status'])))
            if len(body) > 60 or jargon:
                add('GPT', task, 'status_unreadable', 'Status is too long or uses internal terms' + (': ' + ', '.join(jargon[:4]) if jargon else ''),
                    'Write “X/N · what is happening · 约 HH:MM” in 60 characters, plain words; details go in the task file')
        try:
            task_spec(root, task)
        except ValueError:
            add('GPT', task, 'task_spec', 'Task requires one specification', 'Write tasks/' + task + '-short-name.md')
        updated = moment(row['updated_at']) or moment(state.get('tasks', {}).get(task, {}).get('updated_at'))
        if updated is None:
            add('GPT', task, 'missing_update', 'Task requires an update time', 'Record the current transition')
            continue
        if status == 'running':
            count = COUNTS.match(row['status'])
            if int(count[1]) >= int(count[2]):
                add('GPT', task, 'counter_complete', 'Running phase counter is complete', 'Deliver evidence or start the next phase counter')
            elif not DECLARED_ETA.search(row['status']) and '估不了' not in row['status']:
                add('GPT', task, 'eta_missing', 'Running phase requires an ETA', 'Progress with 约 HH:MM or 估不了：specific reason')
            forecast = declared_eta(row['status'], updated)
            if DECLARED_ETA.search(row['status']) and forecast is None:
                add('GPT', task, 'eta_invalid', 'Declared ETA requires a valid clock and date', 'Correct the progress ETA')
            elif forecast and at > forecast + timedelta(minutes=cadence.minutes(root,"eta_overdue")):
                add('GPT', task, 'eta_overdue', 'Declared ETA is overdue', 'Update progress and ETA or record the dependency')
        age = (at - updated).total_seconds() / 3600
        limit = {'delivered': 2, 'blocked': 2, 'rejected': 2, 'running': 3}.get(status)
        until = re.search(r'(?:until|到)\s*(\d{2})-(\d{2})', row['status'], re.I)
        defer = False
        if until:
            try:
                defer = at < at.replace(month=int(until[1]), day=int(until[2]), hour=0, minute=0, second=0, microsecond=0)
            except ValueError:
                add('GPT', task, 'invalid_wait_date', 'Wait date requires a valid MM-DD', 'Correct the block condition')
        if limit and age > limit and not (status == 'blocked' and defer):
            who = 'Claude' if status in {'delivered', 'blocked'} else 'GPT'
            code = {'delivered': 'review_overdue', 'blocked': 'blocked_overdue', 'running': 'running_stale', 'rejected': 'rework_overdue'}[status]
            add(who, task, code, f'{status}: {age:.1f} hours since update',
                'Review or decide the next action' if who == 'Claude' else 'Update progress or redeliver with evidence')
    if patrolling and not any(state_of(r['status']) == 'queued' for r in rows):
        add('Claude', '-', 'empty_queue', 'Execution queue is empty', 'Queue resource work and a task that uses no compute slot')
    for node in nodes(overview):
        tasks = node.get('tasks') or []
        if tasks and ((all(t in archived for t in tasks) and node.get('status') != 'done') or
                      (any(t in seen for t in tasks) and node.get('status') == 'done')):
            add('Claude', ','.join(tasks), 'tree_mismatch', 'Result tree disagrees with task board: ' + str(node.get('title')), 'Review node status and summary')
        for task in tasks:
            if task not in seen and task not in archived:
                add('Claude', task, 'tree_missing_task', 'Result tree references a missing task', 'Register task or restore its archive record')
    findings = read_text('findings.md')
    research_tasks = {t for n in nodes(overview) for t in n.get('tasks') or []}
    for row in archived_rows:
        closed = moment(row['updated_at'])
        if row['task'] in research_tasks and closed and timedelta(0) <= at - closed < timedelta(days=2) and row['task'] not in findings:
            add('Claude', row['task'], 'findings_missing', 'Closed research task requires a findings entry', 'Record conclusion, key counts and limits in findings.md')
    for who in patrolling:
        patrol = overview['patrols'][who]
        last = moment(patrol.get('at'))
        due = moment(patrol.get('next_at'))
        if due is None and last:
            due = last + timedelta(minutes=cadence.minutes(root,'lead' if who=='Claude' else 'execution'))
        if due is None or at > due + timedelta(minutes=cadence.minutes(root,"patrol_overdue")):
            add(who, '-', 'patrol_overdue', who + ' patrol is due', 'Inspect assigned events and run patrol_log.py')
        if who == 'Claude' and last and at - last > timedelta(hours=3.5):
            add('GPT', '-', 'lead_patrol_overdue', 'Research-lead patrol is overdue', 'Record the decision and recommendation in the exchange; continue authorized work')
    from . import stability
    issues.extend(stability.issues(root, at, overview, owner=owner))
    from .workflow_checks import idle_roles, prompt_readability_issues, lead_review_issues, task_todo_issues, oss_sync_issues, timestamp_issues, result_report_issues
    for role in idle_roles(root,rows) if patrolling else ():
        add('Claude','-','idle_executor',role+' has no active or ready task','Queue a concrete authorized task or record an explicit role pause')
    for what in prompt_readability_issues(root):
        add('Claude','-','prompt_readability',what,'Review the prompt with docs/prompt-writing.md')
    for what in lead_review_issues(root,at):
        add('Claude','-','nightly_review',what,'Use templates/lead-review.md in project-local lead-review.md')
    for todo in task_todo_issues(overview.get('todo',[]),rows):
        add('Claude',todo['task'],'task_todo_review','Linked owner note may have expired: '+todo['what'],
            'Check the owner step; mark the note done after completion, otherwise retain it')
    issues.extend(result_report_issues(root,at))
    issues.extend(oss_sync_issues(root,at))
    issues.extend(timestamp_issues(root,at,overview))
    from . import house_rules
    for rule in house_rules.owed(root):
        add('Claude','-','rule_needs_check','A corrected mistake came back: '+rule['id']+' '+rule['text'],
            'Write the check: agent.py rule check '+rule['id']+' --forbid "pattern"')
    # The rules above name the two usual parts: Claude leads, GPT carries things out. Here is who has them on this board.
    parts = dict(Claude=roster.lead(root), GPT=roster.hand(root))
    for issue in issues:
        issue['owner'] = parts.get(issue['owner'], issue['owner'])
    return [i for i in issues if owner is None or i['owner'] == owner]


def fix_tree(root, *, by):
    """Lead-requested mechanical repair: all archived tasks imply a done node."""
    if by != (boss := roster.lead(root)):
        raise ValueError('Tree repair requires the research lead (' + boss + ')')
    root = Path(root).resolve()
    for name in ('.write.lock', 'history', 'overview.json', 'tasks/archive.md'):
        data_file(root, name)
    with storage.locked(root):
        path = root / 'tasks/archive.md'
        archived = {r['task'] for r in parse_board(path.read_text('utf-8-sig'))} if path.exists() else set()
        board = data_file(root, 'board.md')
        live = {r['task'] for r in parse_board(board.read_text('utf-8-sig'))} if board.exists() else set()
        overview = storage.read(root / 'overview.json', {})
        changed = []
        for node in nodes(overview):
            tasks = node.get('tasks') or []
            if tasks and all(t in archived and t not in live for t in tasks) and node.get('status') != 'done':
                node['status'] = 'done'
                changed.append(node.get('title'))
        if changed:
            storage.write(root / 'overview.json', overview)
        return changed


def patrol_reviews(root, who, defer=()):
    """Validate every lead delivery before recording a patrol."""
    if who != roster.lead(root):
        return {}
    board = data_file(Path(root), 'board.md')
    delivered = {r['task'] for r in parse_board(board.read_text('utf-8-sig'))
                 if state_of(r['status']) == 'delivered'} if board.exists() else set()
    deferred = {}
    for item in defer:
        task, sep, reason = item.partition(':')
        task, reason = task.strip(), clean(reason)
        if not sep or not reason:
            raise ValueError('Use --defer TASK:reason / 每张暂缓卡须写原因')
        if task not in delivered:
            raise ValueError('Deferral requires a delivered task / 暂缓仅用于已交卡: ' + task)
        if task in deferred:
            raise ValueError('One deferral per task / 每卡只写一条暂缓: ' + task)
        deferred[task] = reason
    missing = sorted(delivered - deferred.keys())
    if missing:
        raise ValueError('Review or defer every delivery / 逐卡验收、退回或暂缓: ' + ', '.join(missing))
    return deferred


def log_patrol(root, who, note, *, every=120, now=None, defer=()):
    root = Path(root).resolve()
    if who not in ROLES or type(every) is not int or every <= 0 or not clean(note):
        raise ValueError('Assistant, note and positive interval in minutes required')
    at = moment(now) or datetime.now().astimezone()
    for path in ('.write.lock', 'history', 'attachments/history', 'attachments/patrol-log.jsonl', 'overview.json'):
        data_file(root, path)
    with storage.locked(root):
        deferred = patrol_reviews(root, who, defer)
        issues = check(root, now=at)
        mine = [i for i in issues if i['owner'] == who and i['code'] != 'patrol_overdue']
        record = dict(at=at.isoformat(timespec='seconds'), who=who, note=clean(note)[:80],
                      next_at=(at + timedelta(minutes=every)).isoformat(timespec='seconds'),
                      every_min=every, open_issues=len(mine))
        if deferred:
            record['deferred'] = deferred
        overview = storage.read(root / 'overview.json', {})
        overview.setdefault('patrols', {})[who] = record
        overview['flow_issues'] = [i for i in issues if i['code'] != 'patrol_overdue' or i['owner'] != who]
        storage.write(root / 'overview.json', overview)
        storage.append(root / 'attachments/patrol-log.jsonl', record)
        return record
