"""What an assistant makes in the folder it works in reaches the board: reports, proofs, pages of a result, new tasks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from board import intake, lifecycle, project, report_reader, storage

ROOT = Path(__file__).resolve().parents[1]
(ROOT / 'work/tests').mkdir(parents=True, exist_ok=True)


class Intake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT / 'work/tests')
        self.addCleanup(tmp.cleanup)
        self.root, self.desk = Path(tmp.name) / 'data', Path(tmp.name) / 'desk'
        project.initialize(self.root, 'Meows', 'What does it want?', 'A report', language='en')
        storage.update_json(self.root, 'project.json', lambda value: value.update(workspace=str(self.desk)))
        self.put('report/index.html', '<h1>Result</h1><img src="plots/bar.png"><a href="../data.csv">Data</a><img src="../../secret.png">')
        self.put('report/plots/bar.png', 'picture')
        self.put('data.csv', 'a,b')
        (Path(tmp.name) / 'secret.png').write_text('elsewhere', encoding='utf-8')

    def put(self, name, text):
        path = self.desk / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def agent(self, who, *arguments):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/agent.py'), '--as', who, '--data-dir', str(self.root), *arguments],
                             capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
        self.assertTrue(run.stdout, run.stderr)
        return json.loads(run.stdout)

    def overview(self):
        return storage.read(self.root / 'overview.json')

    def test_a_report_comes_in_with_what_it_uses_and_nothing_from_elsewhere(self):
        kept = intake.bring(self.root, 'report/index.html')
        self.assertEqual(kept, 'attachments/files/report/index.html')
        self.assertEqual(sorted(p.relative_to(self.root / intake.KEPT).as_posix() for p in (self.root / intake.KEPT).rglob('*') if p.is_file()),
                         ['data.csv', 'report/index.html', 'report/plots/bar.png'])
        self.assertEqual(intake.bring(self.root, str(self.desk / 'report/index.html')), kept)
        self.assertEqual(intake.bring(self.root, kept), kept)                                       # Already the board's own.
        self.assertEqual(intake.bring(self.root, 'https://example.com/a'), 'https://example.com/a')
        for elsewhere in ('../secret.png', str(self.desk.parent / 'secret.png'), 'missing.html', 'report', ''):
            with self.subTest(elsewhere), self.assertRaisesRegex(ValueError, 'No such file'):
                intake.bring(self.root, elsewhere)

    def test_the_card_opens_the_copy_and_adding_it_again_brings_it_up_to_date(self):
        self.assertEqual(self.agent('GPT', 'file', 'add', '--title', 'First look', '--path', 'report/index.html')['result']['path'],
                         'attachments/files/report/index.html')
        card = next(link for link in self.overview()['links'] if link['title'] == 'First look')
        self.assertIn(report_reader.report_url(card['path']), report_reader.catalog(self.root))
        self.put('report/index.html', '<h1>Second look, longer</h1>')
        self.assertTrue(self.agent('GPT', 'file', 'add', '--title', 'First look', '--path', 'report/index.html')['ok'])
        self.assertIn('Second look', (self.root / card['path']).read_text('utf-8'))
        self.assertEqual(sum(link['title'] == 'First look' for link in self.overview()['links']), 1)
        self.assertIn('already exists', self.agent('GPT', 'file', 'add', '--title', 'First look', '--path', 'data.csv')['error'])
        self.assertIn('No such file', self.agent('GPT', 'file', 'add', '--title', 'Lost', '--path', 'lost.html')['error'])

    def test_a_result_hangs_on_the_tree_with_its_page(self):
        done = self.agent('GPT', 'tree', 'Meows', '--add-child', 'Sound only', '--status', 'done', '--summary', '62% right', '--page', 'report/index.html')
        self.assertTrue(done['ok'], done)
        node, links = self.overview()['tree'][0]['children'][0], self.overview()['links']
        self.assertEqual((node['title'], node['status'], node['page']), ('Sound only', 'done', 'attachments/files/report/index.html'))
        self.assertEqual([link['title'] for link in links if link['path'] == node['page']], ['Sound only'])
        self.agent('GPT', 'tree', 'Sound only', '--page', 'report/index.html')
        self.assertEqual(len(self.overview()['links']), len(links))                                 # One card per page.
        self.assertIn('Sound only', self.agent('GPT', 'tree', 'Sounds', '--status', 'done')['error'])     # It names the real ones.
        whole = self.agent('GPT', 'tree')['result']
        self.assertEqual([(node['title'], [child['title'] for child in node['children']]) for node in whole], [('Meows', ['Sound only'])])

    def test_a_decision_opens_its_page(self):
        row = self.agent('Claude', 'decision', 'add', 'Which case?', '--why', 'It decides the print', '--option', 'Box', '--option', 'Cat',
                         '--recommend', 'Cat', '--page', 'report/index.html')['result']
        self.assertEqual([link['title'] for link in self.overview()['links'] if link['path'] == row['page']], ['Which case?'])

    def test_a_task_is_registered_in_one_line_and_carried_through(self):
        self.assertIn('--goal', self.agent('Claude', 'task', 'new', '--title', 'Sort photos', '--when', 'now')['error'])
        made = self.agent('Claude', 'task', 'new', '--title', 'Sort photos', '--when', 'now', '--goal', 'One folder per day; done when none is left over')
        self.assertEqual((made['result']['task'], made['result']['status']), ('T001', 'queued: now'))
        spec = (self.root / 'tasks/T001-Sort-photos.md').read_text('utf-8')
        self.assertTrue(spec.startswith('# T001 Sort photos\n\n- For: GPT\n- Starts when: now\n- What to do and what counts as done: One folder per day'), spec)
        self.assertEqual(self.agent('Claude', 'task', 'new', '--title', '整理照片', '--when', '现在', '--goal', '按天分')['result']['task'], 'T002')
        self.assertIn('- 做什么、怎么算做完：按天分', (self.root / 'tasks/T002-整理照片.md').read_text('utf-8'))
        self.put('sorted.txt', '12 folders')
        self.assertTrue(self.agent('GPT', 'task', 'start', 'T001', '--status', '0/1 · 估不了：first time')['ok'])
        self.assertTrue(self.agent('GPT', 'task', 'deliver', 'T001', '--evidence', 'sorted.txt')['ok'])
        self.assertTrue(self.agent('Claude', 'task', 'reject', 'T001', '--reason', 'two are left over')['ok'])
        self.put('sorted.txt', '12 folders, none left over')
        self.assertEqual(self.agent('GPT', 'task', 'deliver', 'T001', '--evidence', 'sorted.txt')['result']['evidence'], 'attachments/files/sorted.txt')
        self.assertIn('none left', (self.root / 'attachments/files/sorted.txt').read_text('utf-8'))
        self.assertTrue(self.agent('Claude', 'task', 'accept', 'T001', '--summary', 'sorted', '--owner-step', 'none')['ok'])
        self.assertEqual([row['task'] for row in lifecycle.parse_board((self.root / 'board.md').read_text('utf-8'))], ['T002'])


if __name__ == '__main__':
    unittest.main()
