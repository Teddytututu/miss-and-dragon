"""What the board promises a newcomer: a lead whoever is installed, decisions, rules, reports, faces and a sample day."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from board import app, decisions, demo, house_rules, lifecycle, moods, new_reports, project, roster, storage

ROOT = Path(__file__).resolve().parents[1]
(ROOT / 'work/tests').mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(ROOT / 'work/tests')
CJK = re.compile(r'[\u3400-\u9fff]')


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data'
        project.initialize(self.root, 'Example', 'Which method works', 'A report')

    def only(self, *roles):
        """Pretend that exactly these assistants are installed."""
        found = patch.object(roster, 'installed', return_value=[r for r in roster.LEADS if r in roles])
        found.start()
        self.addCleanup(found.stop)

    def agent(self, who, *arguments):
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/agent.py'), '--as', who, '--data-dir', str(self.root), *arguments],
                             capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
        self.assertTrue(run.stdout, run.stderr)
        return json.loads(run.stdout)


class Lead(Scratch):
    def move(self, action, by, **fields):
        return lifecycle.transition(self.root, action, 'T001', by=by, **fields)

    def task(self):
        (self.root / 'tasks').mkdir(exist_ok=True)
        (self.root / 'tasks/T001-example.md').write_text('# Example\n', encoding='utf-8')
        (self.root / 'proof.md').write_text('Counts\n', encoding='utf-8')

    def owner_of_the_task(self):
        return lifecycle.parse_board((self.root / 'board.md').read_text(encoding='utf-8'))[0]['cells'][3]

    def test_the_first_one_installed_leads(self):
        with patch.dict(os.environ, {roster.REAL: '1'}):
            for present, lead, alone in [({'claude', 'codex', 'agy'}, 'Claude', False), ({'codex', 'agy'}, 'GPT', False),
                                         ({'codex'}, 'GPT', True), ({'agy'}, 'Gemini', True), (set(), 'Claude', False)]:
                with patch('board.roster.shutil.which', side_effect=lambda name, path=None: name if name in present else None):
                    self.assertEqual((roster.lead(self.root), roster.alone(self.root)), (lead, alone), present)

    def test_a_scratch_board_never_asks_the_computer(self):
        with patch.dict(os.environ, {roster.REAL: ''}), patch('board.roster.shutil.which', return_value='found'):
            self.assertEqual((roster.installed(self.root), roster.lead(self.root)), ([], 'Claude'))

    def test_one_installed_after_the_board_started_is_found(self):
        name = 'agy.cmd' if os.name == 'nt' else 'agy'
        (self.root / name).write_text('', encoding='utf-8')
        (self.root / name).chmod(0o755)
        with patch.dict(os.environ, {roster.REAL: '1', 'PATH': str(self.root / 'elsewhere')}), patch.object(roster, 'USUAL', ()):
            with patch.object(roster, 'path_now', return_value=[]):
                self.assertEqual(roster.installed(self.root), [])
            roster._where.cache_clear()
            with patch.object(roster, 'path_now', return_value=[str(self.root)]):
                self.assertEqual((roster.installed(self.root), roster.lead(self.root)), (['Gemini'], 'Gemini'))
                self.assertEqual(roster.reach().split(os.pathsep), [str(self.root / 'elsewhere'), str(self.root)])

    def test_the_sandbox_of_an_assistant_is_noticed(self):
        for error, fenced in ((PermissionError(), True), (TimeoutError(), False), (ConnectionRefusedError(), False), (None, False)):
            with patch.object(roster.socket, 'socket') as made:
                made.return_value.__enter__.return_value.connect.side_effect = error
                self.assertEqual(roster.fenced(), fenced, error)

    def test_without_claude_the_lead_still_registers_and_reviews(self):
        self.only('GPT', 'Gemini')
        self.task()
        with self.assertRaisesRegex(ValueError, r'research lead \(GPT\)'):
            self.move('new', 'Gemini', title='Example', when='now')
        self.move('new', 'GPT', title='Example', when='now')
        self.move('start', 'Gemini', status='0/2 · 约 23:00')
        self.assertEqual(self.owner_of_the_task(), 'Gemini')
        self.move('deliver', 'Gemini', evidence='proof.md')
        with self.assertRaisesRegex(ValueError, 'Someone else reviews'):
            self.move('accept', 'Gemini', summary='Fine', owner_step='none')
        self.move('reject', 'GPT', reason='two files are missing')
        self.move('deliver', 'Gemini', evidence='proof.md')
        self.move('accept', 'GPT', summary='Complete', owner_step='none')

    def test_one_assistant_by_itself_is_not_stuck(self):
        self.only('GPT')
        self.task()
        self.move('new', 'GPT', title='Example', when='now')
        self.move('start', 'GPT', status='0/2 · 约 23:00')
        self.assertEqual(self.owner_of_the_task(), 'GPT')
        self.move('deliver', 'GPT', evidence='proof.md')
        self.move('accept', 'GPT', summary='Complete', owner_step='none')
        (self.root / 'board.md').write_text((self.root / 'board.md').read_text(encoding='utf-8') + '| T002 | Left behind | who knows | GPT |\n', encoding='utf-8')
        self.assertEqual({issue['owner'] for issue in lifecycle.check(self.root)}, {'GPT'})
        self.only('Gemini')
        self.assertEqual({issue['owner'] for issue in lifecycle.check(self.root)}, {'Gemini'})


class Team(Scratch):
    def test_any_one_of_the_three_is_enough(self):
        for role in roster.LEADS:
            self.only(role)
            self.assertEqual((roster.present(self.root), roster.lead(self.root), roster.hand(self.root), roster.alone(self.root)), ([role], role, role, True))
            self.assertEqual({row['id'] for row in app.accounts(self.root) if row['here']}, {'owner', role})
            self.assertEqual(lifecycle.check(self.root), [])      # Nobody waits for somebody who is not there.
            status = self.agent(role, 'status')
            self.assertEqual((status['ok'], status['result']['my_issues']), (True, []))

    def test_the_owner_picks_and_the_first_who_can_work_leads(self):
        self.only('Claude', 'GPT')
        everyone = roster.installed(self.root)
        roster.pick(self.root, ['Gemini', 'GPT'], everyone)
        self.assertEqual((roster.present(self.root), roster.lead(self.root), roster.alone(self.root)), (['GPT', 'Gemini'], 'GPT', True))
        roster.pick(self.root, ['Claude', 'GPT', 'Gemini'], everyone)
        self.assertEqual((roster.present(self.root), roster.working(self.root)), (['Claude', 'GPT', 'Gemini'], ['Claude', 'GPT']))
        with self.assertRaises(ValueError):
            roster.pick(self.root, ['Somebody'], everyone)

    def test_picking_exactly_who_is_installed_leaves_room_for_the_next_one(self):
        self.only('Claude')
        roster.pick(self.root, ['Claude'], ['Claude'])
        self.assertNotIn('assistants', storage.read(self.root / 'project.json'))
        self.only('Claude', 'Gemini')
        self.assertEqual(roster.present(self.root), ['Claude', 'Gemini'])


class LookOnly(Scratch):
    def test_nobody_real_ever_starts_in_the_sample(self):
        root = self.root / 'sample'
        project.initialize(root, 'Understanding meows', demo='en', language='en')
        with patch.object(roster, 'scratch', return_value=False), patch.dict(os.environ), patch.object(roster.shutil, 'which', return_value='x'):
            os.environ.pop(roster.REAL, None)
            self.assertEqual((roster.installed(root), roster.present(root)), ([], ['Claude', 'GPT', 'Gemini']))
            self.assertEqual(roster.installed(self.root), ['Claude', 'GPT', 'Gemini'])      # A board of one's own.
            os.environ[roster.REAL] = '1'                                                   # Somebody asks for it on purpose.
            self.assertEqual(roster.installed(root), ['Claude', 'GPT', 'Gemini'])


class About(Scratch):
    """What the project is after, once the owner has said it in the room."""

    def test_the_first_words_clear_the_opening_note_and_keep_everything_else(self):
        root = self.root / 'blank'
        project.initialize(root, 'Understanding meows', language='en')
        self.assertEqual(storage.read(root / 'project.json')['user_name'], 'Big Fish')
        storage.update_json(root, 'overview.json', lambda o: (o['todo'].append(dict(what='Buy a microphone')), o['progress_lines'].append(dict(line='Course', text='week 2'))))
        run = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/agent.py'), '--as', 'GPT', '--data-dir', str(root), 'about',
                              '--question', 'What does a meow mean?', '--deliverable', 'One page', '--call', 'Captain'],
                             capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(json.loads(run.stdout)['result'], dict(name='Understanding meows', question='What does a meow mean?',
                                                                deliverable='One page', user_name='Captain'))
        kept = storage.read(root / 'overview.json')
        self.assertEqual([row['what'] for row in kept['todo']], ['Buy a microphone'])
        self.assertEqual([(row['line'], row['text']) for row in kept['progress_lines']],
                         [('Understanding meows', 'What does a meow mean?'), ('Course', 'week 2')])
        self.assertEqual((kept['tree'][0]['summary'], kept['tree'][0]['status']), ('One page', 'doing'))


class Decisions(Scratch):
    def add(self, value, **more):
        return decisions.add(value, 'What comes first?', 'A new cat is not understood.', ['Record more', 'Change the method'], recommend=0, **more)

    def test_only_the_lead_puts_a_card_in_front_of_the_owner(self):
        value = {}
        with self.assertRaises(ValueError):
            self.add(value, actor='GPT')
        self.add(value, actor='GPT', lead='GPT')
        self.add(value)
        self.assertEqual([row['by'] for row in decisions.pending(value)], ['GPT', 'Claude'])

    def test_a_card_from_the_command_line_is_picked_claimed_and_closed(self):
        made = self.agent('Claude', 'decision', 'add', 'What comes first?', '--why', 'A new cat is not understood.',
                          '--option', 'Record more', '--option', 'Change the method', '--recommend', 'Record more')
        self.assertTrue(made['ok'], made)
        card = made['result']
        self.assertEqual((card['recommend'], card['chosen']), (0, None))
        decisions.choose(self.root, 'owner', dict(id=card['id'], option=1))
        waiting = self.agent('Claude', 'decision', 'list')['result']
        self.assertEqual(([], [card['id']]), (waiting['waiting'], [row['id'] for row in waiting['answered']]))
        self.assertTrue(self.agent('GPT', 'decision', 'claim', card['id'], '--next', 'Write the new method')['ok'])
        proof = self.root / 'attachments/proof.md'
        proof.write_text('Done\n', encoding='utf-8')
        closed = self.agent('GPT', 'decision', 'ack', card['id'], '--evidence', 'attachments/proof.md')
        self.assertTrue(closed['ok'], closed)
        self.assertEqual(decisions.answered(storage.read(self.root / 'overview.json')), [])

    def test_whoever_did_it_closes_the_card_in_one_line(self):
        card = self.agent('Claude', 'decision', 'add', 'Which case?', '--why', 'It prints tonight', '--option', 'Box', '--option', 'Cat')['result']
        self.assertFalse(self.agent('Claude', 'decision', 'ack', card['id'], '--next', 'Too early')['ok'])        # Nobody has picked yet.
        decisions.choose(self.root, 'owner', dict(id=card['id'], option=1))
        closed = self.agent('Claude', 'decision', 'ack', card['id'], '--next', 'Sent the cat case to the printer')
        self.assertTrue(closed['ok'], closed)
        self.assertEqual((self.root / closed['result']['ack_evidence']['path']).read_text('utf-8'), '# Which case?\n\nCat\n\nSent the cat case to the printer\n')
        self.assertEqual(decisions.answered(storage.read(self.root / 'overview.json')), [])


class Rules(Scratch):
    def test_a_correction_becomes_a_rule_then_a_check(self):
        rule = self.agent('Claude', 'rule', 'add', 'Give the sample size with every percentage', '--quote', '78% of how many?')['result']
        self.assertIn('78% of how many?', house_rules.prompt(self.root))
        self.assertEqual(house_rules.owed(self.root), [])
        self.agent('Claude', 'rule', 'again', rule['id'], '--note', 'the weekly report')
        self.assertIn('rule_needs_check', [issue['code'] for issue in lifecycle.check(self.root, owner='Claude')])
        self.assertFalse(self.agent('Claude', 'rule', 'check', rule['id'], '--forbid', '.*')['ok'])      # It would hold back everything.
        self.assertTrue(self.agent('Claude', 'rule', 'check', rule['id'], '--forbid', r'\d+% right')['ok'])
        self.assertEqual(house_rules.owed(self.root), [])
        held = self.agent('GPT', 'say', 'The new method is 78% right.')
        self.assertFalse(held['ok'])
        self.assertIn('Give the sample size', json.dumps(held, ensure_ascii=False))
        self.assertTrue(self.agent('GPT', 'say', 'The new method is right 78 times out of 100.')['ok'])
        self.assertEqual(house_rules.rows(self.root)[0]['held'], 1)

    def test_a_rule_can_be_dropped(self):
        rule = house_rules.add(self.root, 'Claude', 'Write short titles')
        self.assertEqual(house_rules.add(self.root, 'Claude', 'Write short titles')['id'], rule['id'])
        house_rules.drop(self.root, rule['id'])
        self.assertEqual((house_rules.rows(self.root), house_rules.prompt(self.root)), ([], ''))


class Reports(Scratch):
    def test_the_newest_reports_carry_a_day_a_sentence_and_a_reading_time(self):
        body = '<html><head><title>x</title></head><body><nav><p>Home and other links to skip</p></nav><p>Short.</p>' \
               '<p>Conclusion: the picture &amp; sound together were right 78 times out of 100.</p>' + '<p>' + 'word ' * 1000 + '</p></body></html>'
        (self.root / 'a.html').write_text(body, encoding='utf-8')
        links = [dict(title='First', path='a.html', cat='Research'), dict(title='Gone', path='missing.html'),
                 dict(title='Old', path='a.html', archived=True), dict(title='Data', path='a.csv', under='a.html'),
                 dict(title='Elsewhere', path='https://example.org/page')]
        rows = new_reports.newest(self.root, links)
        self.assertEqual([(row['title'], row['available']) for row in rows], [('First', True), ('Gone', False), ('Elsewhere', True)])
        self.assertEqual(rows[0]['gist'], 'the picture & sound together were right 78 times out of 100.')
        self.assertEqual(rows[0]['minutes'], 4)
        self.assertRegex(rows[0]['made'], r'^\d{4}-\d\d-\d\d$')


class Faces(Scratch):
    def test_everybody_has_the_same_thirty_two(self):
        rows = moods.items(self.root)
        self.assertEqual(len(rows), 4 * 32)
        for role in moods.ACTORS.values():
            self.assertEqual({row['name'] for row in rows if row['role'] == role}, set(moods.LABELS))
        for row in rows:
            self.assertTrue((ROOT / 'board/stickers' / row['url'].rsplit('/', 1)[1]).is_file(), row['url'])

    def test_an_own_picture_replaces_the_bundled_one_and_new_names_are_added(self):
        folder = self.root / 'attachments/generated/GPT'
        folder.mkdir(parents=True)
        for name in ('happy.png', 'dancing.png'):
            (folder / name).write_bytes(b'picture')
        own = [row for row in moods.items(self.root) if row['role'] == 'gpt' and row['url'].startswith('/generated/')]
        self.assertEqual([(row['name'], row['url']) for row in own], [('happy', '/generated/GPT/happy'), ('dancing', '/generated/GPT/dancing')])

    def test_a_sticker_reads_as_words_to_an_assistant(self):
        self.assertEqual(moods.in_words(self.root, dict(sticker='claude-happy')), '（贴纸：开心）')
        self.assertEqual(moods.in_words(self.root, dict(sticker='nobody-here', body='Hello')), 'Hello')


class Sample(unittest.TestCase):
    NOW = datetime(2030, 1, 2, 12, tzinfo=timezone(timedelta(hours=8)))

    def words(self, value):
        if isinstance(value, dict):
            return [text for key, item in value.items() for text in self.words(item) if key not in {'by', 'note_id', 'updated', 'cat'}]      # The page translates its own categories.
        if isinstance(value, (list, tuple)):
            return [text for item in value for text in self.words(item)]
        return [value] if isinstance(value, str) else []

    def test_both_languages_tell_the_same_day(self):
        def shape(value):
            if isinstance(value, dict):
                return {key: shape(item) for key, item in value.items()}
            return [shape(item) for item in value] if isinstance(value, (list, tuple)) else type(value).__name__
        for part in (demo.overview, demo.talk, demo.cards):
            arguments = dict(now=self.NOW) if part is demo.overview else {}
            zh, en = part('zh-CN', **arguments), part('en', **arguments)
            self.assertEqual(shape(zh), shape(en), part.__name__)

    def test_the_english_day_has_no_chinese_left(self):
        for part in (demo.overview('en', self.NOW), demo.talk('en'), demo.about('en')):
            left = [text for text in self.words(part) if CJK.search(text) and not re.fullmatch(r'(?:\d+/\d+ · )?约 .*', text)]
            self.assertEqual(left, [])
        for path in (ROOT / 'demo/en').iterdir():
            if path.suffix in {'.html', '.md', '.csv'}:
                self.assertIsNone(CJK.search(path.read_text(encoding='utf-8')), path.name)

    def test_a_sample_board_is_laid_out_in_either_language(self):
        for language in demo.LANGUAGES:
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder) / 'data'
                run = subprocess.run([sys.executable, '-B', '-m', 'board', 'start', '--demo', '--language', language, '--data-dir', str(root), '--init-only'],
                                     cwd=ROOT, capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
                self.assertEqual(run.returncode, 0, run.stderr)
                overview = storage.read(root / 'overview.json')
                self.assertEqual(storage.read(root / 'project.json')['name'], demo.about(language)['name'])
                self.assertEqual(len(decisions.pending(overview)), 1)
                self.assertGreaterEqual(len(project.all_posts(root)), 4)
                self.assertTrue(house_rules.rows(root))


if __name__ == '__main__':
    unittest.main()
