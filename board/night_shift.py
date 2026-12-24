"""Keeps the work moving while the owner is away. Off until the owner turns it on, on this computer.

Every ten minutes an ordinary program looks at the project; no model is involved. When a run finished or stands
still, a slot is free, or tasks are left and nobody is working on them, the lead gets one message about it and goes
on. The same finding is told once. If nobody could answer, for example because every quota is used up, it is told
again an hour later.
"""
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

from . import lifecycle, storage

logger = logging.getLogger(__name__)
EVERY = 10 * 60
AGAIN = 3600
WATCH = Path(__file__).resolve().parents[1] / 'scripts/night_watch.py'
WAITS_FOR_OWNER = re.compile(r'(?i)waiting (?:for|on) (?:the )?owner|等\s*(?:你|用户|大肥鱼|owner)')
OPEN = {'queued', 'running', 'rejected', 'delivered'}
FOUND = dict(
    task_complete='{task} 跑完了（{done}/{total}）。',
    process_exit='{task} 的程序停了，还没跑完（{done}/{total}）。',
    progress_stalled='{task} 好一阵没动了（{done}/{total}）。',
    available_slot_and_queue='有空位，队里还有 {queued} 件排着。',
    idle_cards_unfinished_work='空着 {available_slots} 个位子，这些还没做完：{tasks}。',
    capacity_below_floor='{task} 的磁盘快满了，先停下会写很多文件的活。')


class NightShift:
    def __init__(self, hub):
        self.hub = hub
        self.told, self.last = {}, None      # What was told and when; the last message of its own.
        self.over = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name='night-shift', daemon=True).start()

    def close(self):
        self.over.set()

    def _run(self):
        while not self.over.wait(EVERY):
            try:
                self.look()
            except Exception:
                logger.exception('The night shift could not look at the project')

    def look(self):
        """One round. Returns what it told the lead, or nothing."""
        if not self.hub.night or self.hub.busy or not self.hub.here([self.hub.lead]):
            return ''
        if self.last and self.hub.went_wrong(self.last):      # Nobody could answer: the same news counts again after a while.
            self.told = {key: at for key, at in self.told.items() if time.time() - at < AGAIN}
        self.patrol()
        news = [(key, line) for key, line in [*self.events(), *self.left_over()] if key not in self.told]
        if not news:
            return ''
        text = '\n'.join('- ' + line for _, line in news)
        self.last = self.hub.tell_lead('夜班', text)
        self.told.update({key: time.time() for key, _ in news})
        return text

    def patrol(self):
        """The project's own watch: progress files, runs and free slots become events."""
        root = self.hub.root
        subprocess.run([sys.executable, '-B', str(WATCH), '--project-root', str(root.parent), '--data-dir', root.name],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                       creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)

    def events(self):
        for event in storage.read(self.hub.root / 'attachments/night-watch/events.json', {}).get('events', []):
            if words := FOUND.get(event.get('type')):
                fields = {'done': '?', 'total': '?', **event, 'tasks': '、'.join(event.get('tasks') or [])}
                yield event['id'], words.format_map(fields) + f"（编号 {event['id']}）"

    def left_over(self):
        """Tasks somebody could go on with, as one line. It counts as news again when any of them changed."""
        board, runs = self.hub.root / 'board.md', storage.read(self.hub.root / 'attachments/state.json', {}).get('runs', {})
        moving = {name for key, run in runs.items() if isinstance(run, dict) and run.get('active') for name in (key, run.get('task_id'))}
        rows = lifecycle.parse_board(board.read_text(encoding='utf-8-sig')) if board.is_file() else []
        rows = [row for row in rows if row['task'] not in moving and lifecycle.state_of(row['status']) in OPEN
                and not WAITS_FOR_OWNER.search(row['status'])]
        if rows:
            line = '；'.join(f"{row['task']} {row['status']}" for row in rows)
            yield line, '这些还没做完，现在没人动手：' + line
