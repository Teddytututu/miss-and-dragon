"""One agent entry point: identity, JSON output, lifecycle wrapping and the owner-facing board edits."""
from pathlib import Path
import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from board import lifecycle, storage, project
from board.lifecycle import check, declared_eta
from board.writing import validate_message

ROOT = Path(__file__).resolve().parents[1]
EIGHT = timezone(timedelta(hours=8))


class AgentCommand(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        project.initialize(self.root, 'Example', 'Compare methods', 'Report')
        (self.root / 'tasks').mkdir()
        (self.root / 'tasks/T001-example.md').write_text('# Example\n\nGoal and acceptance criteria.\n', encoding='utf-8')
        storage.write(self.root / 'overview.json', {'tree': [{'title': 'Study', 'status': 'todo', 'tasks': []}]})

    def agent(self, *argv):
        done = subprocess.run([sys.executable, str(ROOT / 'scripts/agent.py'), *argv, '--data-dir', str(self.root)],
                              capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
        return json.loads(done.stdout), done.returncode

    def test_commands_list_needs_no_identity(self):
        out, code = self.agent('commands')
        self.assertEqual(code, 0)
        self.assertIn('status', out['result'])
        self.assertIn('task', out['result'])

    def test_every_example_in_the_help_is_a_real_command(self):
        from scripts import agent
        self.assertLessEqual(set(agent.EXAMPLES), set(agent.COMMANDS))
        lines = [re.split(r' {3,}', line)[0] for text in agent.EXAMPLES.values() for line in text.splitlines() if line.split()[0] in agent.EXAMPLES]
        self.assertGreater(len(lines), 20)
        for line in lines:
            with self.subTest(line):
                self.assertEqual(agent.build_parser().parse_args(shlex.split(line)).command, line.split()[0])
        said = subprocess.run([sys.executable, str(ROOT / 'scripts/agent.py'), 'tree', '--help'], capture_output=True, text=True, encoding='utf-8', cwd=ROOT).stdout
        self.assertIn('--add-child "Sound only"', said)

    def test_a_new_task_may_start_with_its_title(self):
        made, code = self.agent("--as", "Claude", "task", "new", "Pick a case", '--goal', 'Two cases side by side')
        self.assertEqual(code, 0, made)
        self.assertIn('[Pick a case](', (self.root / 'board.md').read_text(encoding='utf-8'))
        self.assertIn('queued: can start now', (self.root / 'board.md').read_text(encoding='utf-8'))
        for title, ok in (('Write the opening line tonight', True), ('Write the opening line for the film', False), ('一二三四五六七八九十一二三四五六', True), ('一二三四五六七八九十一二三四五六七', False)):
            with self.subTest(title):
                self.assertEqual(self.agent('--as', 'Claude', 'task', 'new', title, '--goal', 'x')[1] == 0, ok)

    def test_identity_is_required(self):
        out, code = self.agent('status')
        self.assertEqual((out['ok'], code), (False, 1))
        self.assertIn('--as', out['error'])

    def test_lifecycle_through_one_entry_with_flags_after_the_command(self):
        out, code = self.agent('task', 'new', 'T001', '--as', 'Claude', '--title', 'Example', '--when', 'Inputs ready', '--node', 'Study')
        self.assertTrue(out['ok'], out)
        out, code = self.agent('task', 'start', 'T001', '--as', 'GPT', '--status', '0/2 · 约 23:00')
        self.assertTrue(out['ok'], out)
        out, code = self.agent('task', 'queue', 'T001', '--as', 'GPT', '--when', 'nobody is working on it')
        self.assertTrue(out['ok'], out)
        self.assertIn('queued: nobody is working on it', (self.root / 'board.md').read_text('utf-8'))
        out, code = self.agent('task', 'accept', 'T001', '--as', 'GPT', '--summary', 'x')
        self.assertFalse(out['ok'])

    def test_status_gathers_my_view(self):
        self.agent('task', 'new', 'T001', '--as', 'Claude', '--title', 'Example', '--when', 'Inputs ready')
        out, code = self.agent('status', '--as', 'GPT')
        self.assertTrue(out['ok'], out)
        self.assertEqual(out['result']['as'], 'GPT')
        self.assertEqual([t['task'] for t in out['result']['tasks']], ['T001'])
        self.assertIn('pending_events', out['result'])

    def test_file_cards_and_owner_todos(self):
        (self.root / 'attachments/a.html').write_text('<h1>A</h1>', encoding='utf-8')
        out, _ = self.agent('file', 'add', '--as', 'GPT', '--title', 'Report A', '--path', 'attachments/a.html', '--cat', '研究')
        self.assertTrue(out['ok'], out)
        out, _ = self.agent('file', 'add', '--as', 'GPT', '--title', 'Report B', '--path', 'b.html', '--cat', 'misc')
        self.assertFalse(out['ok'])
        out, _ = self.agent('file', 'archive', '--as', 'GPT', '--title', 'Report A')
        self.assertTrue(out['ok'], out)
        links = storage.read(self.root / 'overview.json')['links']
        self.assertEqual([(l['title'], l['archived']) for l in links], [('Report A', True)])
        out, _ = self.agent('todo', 'add', '--as', 'Claude', '--what', 'Send the draft', '--when', 'Friday')
        self.assertTrue(out['ok'], out)
        out, _ = self.agent('todo', 'done', '--as', 'Claude', '--what', 'Send the draft')
        self.assertTrue(out['ok'], out)
        overview = storage.read(self.root / 'overview.json')
        self.assertEqual(overview['todo'], [])
        self.assertEqual(overview['todo_done'][0]['what'], 'Send the draft')

    def test_the_day_and_the_notes_can_be_read_back(self):
        self.agent('todo', 'add', '--as', 'GPT', '--what', 'Buy cat food', '--when', 'tomorrow')
        out, _ = self.agent('todo', 'list', '--as', 'GPT')
        self.assertEqual([(row['what'], row['when']) for row in out['result']], [('Buy cat food', 'tomorrow')])
        out, _ = self.agent('todo', 'add', '--as', 'GPT')
        self.assertFalse(out['ok'])
        today = datetime.now().astimezone().date()
        for days, what in ((1, 'Read the results'), (0, 'Label twelve clips'), (-1, 'Yesterday')):
            out, _ = self.agent('plan', (today + timedelta(days=days)).isoformat(), '--as', 'GPT', '--at', '21:00', '--what', what)
            self.assertTrue(out['ok'], out)
        out, _ = self.agent('plan', '--as', 'GPT')
        self.assertEqual([(day['date'], [item['what'] for item in day['items']]) for day in out['result']],
                         [(today.isoformat(), ['Label twelve clips']), ((today + timedelta(days=1)).isoformat(), ['Read the results'])])
        self.assertEqual(out['result'][0]['items'][0]['completed'], False)
        out, _ = self.agent('plan', (today + timedelta(days=1)).isoformat(), '--as', 'GPT')
        self.assertEqual([item['what'] for day in out['result'] for item in day['items']], ['Read the results'])
        for half in (['--at', '21:00'], [today.isoformat(), '--what', 'No time'], ['someday']):
            out, _ = self.agent('plan', *half, '--as', 'GPT')
            self.assertFalse(out['ok'], half)

    def test_unreadable_status_is_reported_to_the_executor(self):
        self.agent('task', 'new', 'T001', '--as', 'Claude', '--title', 'Example', '--when', 'Inputs ready')
        self.agent('task', 'start', 'T001', '--as', 'GPT', '--status', '0/2 · attempt0 准入 RAM82 接线 · 约 23:00')
        codes = [i['code'] for i in check(self.root, owner='GPT')]
        self.assertIn('status_unreadable', codes)


class StatusRules(unittest.TestCase):
    @patch.object(lifecycle, 'CLOCK', EIGHT)
    def test_only_a_trailing_eta_segment_counts(self):
        from datetime import datetime
        updated = datetime(2030, 1, 2, 10, tzinfo=EIGHT)
        self.assertIsNone(declared_eta('134/200 · screening ends 约17:05; full text waits for disk', updated))
        self.assertEqual(declared_eta('4/20 · scoring · 约 14:00', updated).hour, 14)
        self.assertEqual(declared_eta('4/20 · scoring · 约 1-05 09:15', updated).month, 1)

    def test_internal_process_words_are_rejected_in_messages(self):
        self.assertTrue(validate_message('颜色实验20组已全部生成并收回；大预算早筛已收回54/60组'))
        self.assertEqual(validate_message('320 档收到 54/60 组，凌晨 1 点出全表。'), [])


if __name__ == '__main__':
    unittest.main()
