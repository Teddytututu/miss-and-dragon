"""Assistants that work from the room. No real command line runs here: a stand-in feeds in what each one prints.

The lines follow what the real programs print (claude 2.1, agy 1.6 over ACP, codex 0.157).
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from board import house_rules, live_agents, night_shift, private_notes, project, roster, storage, wake_store

ROOT = Path(__file__).resolve().parents[1]
(ROOT / 'work/tests').mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(ROOT / 'work/tests')


class Fake:
    """Remembers every line written to it; a test speaks for it through say()."""
    all = []

    def __init__(self, argv, cwd, on_row, on_exit):
        self.argv, self.cwd, self.say, self.quit, self.wrote, self.killed = argv, cwd, on_row, on_exit, [], False
        Fake.all.append(self)

    def write(self, rows):
        self.wrote += rows

    def kill(self):
        self.killed = True
        threading.Thread(target=self.quit, args=('',)).start()


def until(check, seconds=4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.01)
    raise AssertionError('It never happened')


def text(words, index=0):
    return dict(type='stream_event', event=dict(type='content_block_delta', index=index, delta=dict(type='text_delta', text=words)))


DONE = dict(type='result', subtype='success', result='')
LIMIT = dict(type='result', subtype='success', is_error=True, result="You've hit your limit")


class Room(unittest.TestCase):
    def setUp(self):
        Fake.all = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        project.initialize(self.root, 'Example room')
        real = patch.object(roster, 'scratch', return_value=False)      # As on somebody's computer: conversations are kept.
        real.start()
        self.addCleanup(real.stop)
        self.hub = live_agents.Hub(self.root, spawn=Fake)
        self.addCleanup(self.settle)
        self.count = 0

    def settle(self):
        self.hub.close()
        for thread in threading.enumerate():
            if thread.name.startswith('room-'):
                thread.join(5)

    def ask(self, body, **more):
        self.count += 1
        made = []
        project.post(self.root, 'owner', body, client_id=f'{self.count:032x}', route=self.hub.called, made=made, **more)
        self.hub.submit(made[0])
        return made[0]

    def turn(self, role, alone=False):
        return next(a for a in self.hub.snapshot()['agents'] if a['role'] == role and a['alone'] == alone)['turn']

    def posts(self, author):
        return [p for p in project.all_posts(self.root) if p['author'] == author and p.get('live')]

    def desktops(self, post):
        """Which desktop sessions one saved message wakes."""
        _, load = wake_store._default_oss_loaders(self.root)
        return next(e['targets'] for e in load() if e['source_key'] == 'msg:' + post['id'])

    def first(self, number=0):
        return until(lambda: len(Fake.all) > number and Fake.all[number].wrote and Fake.all[number])

    def named(self, command):
        return until(lambda: next((c for c in Fake.all if c.argv[0] == command and c.wrote), None))

    def only(self, *roles):
        """Pretend that exactly these assistants are installed."""
        found = patch.object(live_agents.Hub, 'able', [role for role in roster.LEADS if role in roles])
        found.start()
        self.addCleanup(found.stop)

    def claude(self, body='@Claude have a look'):
        self.ask(body)
        return self.named('claude')

    def codex(self, body='@GPT run it', thread='th'):
        self.ask(body)
        cli = self.named('codex')
        cli.say(dict(id='initialize#1', result={}))
        cli.say(dict(id='thread/start#2', result=dict(thread=dict(id=thread))))
        return cli

    def agy(self, body='@Gemini are you there', session='g-1'):
        self.ask(body)
        cli = self.named('agy')
        cli.say(dict(id='initialize#1', result={}))
        cli.say(dict(id='session/new#2', result=dict(
            sessionId=session, modes=dict(currentModeId='default'),
            models=dict(availableModels=[dict(modelId='gemini-4-carbon-high', name='Gemini Carbon (High)'),
                                         dict(modelId='gemini-4-carbon-low', name='Gemini Carbon (Low)')]))))
        return cli

    @staticmethod
    def update(session='g-1', **step):
        return dict(method='session/update', params=dict(sessionId=session, update=step))

    # ---- One turn, from the message to the answer ----
    def test_claude_streams_and_only_the_last_words_are_posted(self):
        post = self.ask('@Claude have a look')
        cli = self.first()
        said = cli.wrote[0]['message']['content']
        self.assertIn('have a look', said)
        self.assertIn('你在看板的讨论室里直接回复用户', said)
        cli.say(dict(type='system', subtype='init', session_id='s-1'))
        cli.say(text('Reading ')), cli.say(text('the file'))
        self.assertEqual(self.turn('Claude')['parts'][0]['text'], 'Reading the file')
        cli.say(dict(type='assistant', message=dict(content=[dict(type='tool_use', id='t1', name='Read', input=dict(file_path='a.py'))])))
        self.assertEqual(self.turn('Claude')['parts'][1]['state'], 'running')
        cli.say(dict(type='user', message=dict(content=[dict(type='tool_result', tool_use_id='t1')])))
        cli.say(dict(type='stream_event', event=dict(type='message_start', message=dict(id='m2'))))
        cli.say(text('All fine.')), cli.say(DONE)
        answer, = self.posts('Claude')
        self.assertEqual((answer['body'], answer['parent_id']), ('All fine.', post['id']))
        self.assertEqual(answer['live']['steps'], 1)
        self.assertEqual(self.hub.steps(answer['id']), [dict(name='Read', detail='a.py', ok=True, change='', output='')])
        self.assertEqual(self.hub.saved('Claude')['session'], 's-1')
        # The next message goes to the same process: no rules again, and its own words are not fed back.
        self.ask('@Claude once more')
        again = until(lambda: len(cli.wrote) > 1 and cli.wrote[1])['message']['content']
        self.assertEqual(len(Fake.all), 1)
        self.assertNotIn('你在看板的讨论室里直接回复用户', again)
        self.assertNotIn('All fine.', again)

    def step(self, cli, number):
        cli.say(dict(type='assistant', message=dict(content=[dict(type='tool_use', id=f't{number}', name='Bash', input=dict(command='ls'))])))
        cli.say(dict(type='user', message=dict(content=[dict(type='tool_result', tool_use_id=f't{number}')])))

    def test_an_answer_given_before_the_last_step_is_posted_too(self):
        for note, answer, closing in (
                ('I will read the notes first, then compare the two runs and tell you which one to trust. ' * 3, 'The second run is right. ' * 13, 'The card is closed.'),
                ('先看记录，再比两次结果。' * 7, '第二次是对的，第一次少读了一个文件。' * 6, '卡片也关好了。')):
            with self.subTest(closing=closing):
                before = len(self.posts('Claude'))
                self.ask('@Claude which run is right')
                cli = until(lambda: Fake.all and len(Fake.all[0].wrote) > before and Fake.all[0])
                for number, words in enumerate((note, answer)):
                    cli.say(text(words, number)), self.step(cli, number)
                cli.say(text(closing, 2)), cli.say(DONE)
                self.assertEqual(self.posts('Claude')[-1]['body'], answer.strip() + '\n\n' + closing)

    def test_a_draft_that_was_written_again_is_not_posted_twice(self):
        facts = ' '.join(f'Item {n} is checked, the number is {n * 37} and it matches the ledger.' for n in range(1, 9))
        extra = 'Two machines came free in the meantime, so the waiting work moved there and should be ready by nine tonight. ' * 3
        draft, again, closing = 'Not everything is checked yet. ' + facts, 'All of it is checked now. ' + facts + ' Nothing is left for you.', 'The card is closed.'
        cli = self.claude('how are things')
        for number, words in enumerate((extra, draft, again, closing)):
            cli.say(text(words, number))
            cli.say(dict(type='user', isSynthetic=True, message=dict(role='user', content='Stop hook feedback: finish it first')))
        cli.say(DONE)
        self.assertEqual([p['body'] for p in self.posts('Claude')], ['\n\n'.join((extra.strip(), again, closing))])

    def test_messages_sent_meanwhile_share_the_next_turn(self):
        cli = self.claude('@Claude one')
        self.ask('@Claude two'), self.ask('@Claude three')
        self.assertEqual(len(cli.wrote), 1)
        cli.say(text('ok')), cli.say(DONE)
        said = until(lambda: len(cli.wrote) > 1 and cli.wrote[1])['message']['content']
        self.assertTrue('two' in said and 'three' in said)

    def test_edits_and_output_stay_out_of_the_message(self):
        cli = self.claude('@Claude change it')
        cli.say(dict(type='assistant', message=dict(content=[dict(type='tool_use', id='t', name='Edit', input=dict(
            file_path='a.py', old_string='x = 1', new_string='x = 2'))])))
        cli.say(dict(type='user', message=dict(content=[dict(type='tool_result', tool_use_id='t', content=[dict(type='text', text='saved')])])))
        part = self.turn('Claude')['parts'][0]
        self.assertTrue(part['more'])
        self.assertNotIn('change', part)
        self.assertIn('-x = 1\n+x = 2', self.hub.step('Claude', 't')['change'])
        cli.say(text('Changed.')), cli.say(DONE)
        post, = self.posts('Claude')
        self.assertNotIn('x = 2', json.dumps(post))
        self.assertEqual(self.hub.steps(post['id'])[0]['output'], 'saved')
        self.assertEqual(self.hub.steps('../../project'), [])

    def test_a_change_is_read_from_every_program(self):
        for value in (dict(old_string='a', new_string='b'), dict(TargetContent='a', ReplacementContent='b'),
                      dict(Edits=[dict(Target='a', Replacement='b')])):
            self.assertEqual(live_agents.change(value).splitlines()[-2:], ['-a', '+b'])
        self.assertIn('+fresh', live_agents.change(dict(Content='fresh')))

    def test_a_line_nobody_understands_does_not_break_the_turn(self):
        cli = self.claude()
        with self.assertLogs('board.live_agents', 'ERROR'):
            cli.say(dict(type='stream_event'))
        cli.say(text('still here')), cli.say(DONE)
        self.assertEqual(self.posts('Claude')[0]['body'], 'still here')

    def test_a_turn_without_words_says_so(self):
        cli = self.claude()
        cli.say(DONE)
        self.assertEqual((self.turn('Claude')['state'], self.turn('Claude')['error']), ('failed', '它没留话就停了'))
        self.assertEqual(len(Fake.all), 1)      # Not a failure of the command line, so nobody else takes over.

    # ---- Asking first ----
    def test_a_step_waits_for_the_owner(self):
        cli = self.claude('@Claude write it')
        cli.say(dict(type='control_request', request_id='r1', request=dict(
            subtype='can_use_tool', tool_name='Write', input=dict(file_path='a.txt', content='new line'))))
        ask = self.turn('Claude')['ask']
        self.assertEqual((ask['name'], ask['detail']), ('Write', 'a.txt'))
        self.assertIn('+new line', ask['change'])      # What will be written is shown before the answer.
        self.assertFalse(self.hub.act('Claude', 'answer', id='another', allow=True))
        self.assertTrue(self.hub.act('Claude', 'answer', id=ask['id'], allow=False))
        self.assertEqual(cli.wrote[-1]['response']['response']['behavior'], 'deny')
        self.assertIsNone(self.turn('Claude')['ask'])
        cli.say(DONE)
        self.assertEqual(self.turn('Claude')['error'], '你没同意那一步，它停下了')

    def test_two_steps_at_once_are_asked_one_by_one(self):
        cli = self.claude('@Claude write two')
        for name in ('a', 'b'):
            cli.say(dict(type='control_request', request_id=name, request=dict(
                subtype='can_use_tool', tool_name='Write', input=dict(file_path=name))))
        first = self.turn('Claude')['ask']
        self.assertEqual(first['detail'], 'a')
        self.assertTrue(self.hub.act('Claude', 'answer', id=first['id'], allow=True))
        self.assertEqual(self.turn('Claude')['ask']['detail'], 'b')
        self.assertFalse(self.hub.act('Claude', 'answer', id=first['id'], allow=True))      # A double click never counts for b.
        self.assertEqual(cli.wrote[-1]['response']['request_id'], 'a')

    def test_an_ask_shows_everything_the_step_would_send(self):
        cli = self.claude('@Claude look it up')

        def asked(name, **given):
            cli.say(dict(type='control_request', request_id=name, request=dict(subtype='can_use_tool', tool_name=name, input=given)))
            ask = self.turn('Claude')['ask']
            self.hub.act('Claude', 'answer', id=ask['id'], allow=False)
            return ask['detail'], ask['change']
        self.assertEqual(asked('WebSearch', query='hungry cats'), ('hungry cats', ''))
        self.assertEqual(asked('mcp__library__get_papers', ids=[12, 30]), ('', 'ids: [12, 30]'))
        address = 'a' + '@' + 'example.com'
        self.assertEqual(asked('mcp__mail__send', to=address, path='', body='hi'), (address, f'to: {address}\nbody: hi'))
        cli = self.codex()
        cli.say(dict(id=8, method='item/permissions/requestApproval', params=dict(
            threadId='th', reason='needs the net', permissions=dict(network=dict(enabled=True)))))
        ask = self.turn('GPT')['ask']
        self.assertEqual((ask['detail'], ask['change']), ('needs the net', 'network: {"enabled": true}'))

    def test_the_boards_own_records_pass_without_a_question(self):
        own = lambda role: (f'"{Path(sys.executable).as_posix()}" "{(ROOT / "scripts/agent.py").as_posix()}" '
                            f'--as {role} --data-dir "{self.root.as_posix()}" task new T1 --title "Cut the meows"')
        cli = self.claude('@Claude register it')
        cli.say(dict(type='control_request', request_id='r1', request=dict(subtype='can_use_tool', tool_name='Bash', input=dict(command=own('Claude')))))
        self.assertIsNone(self.turn('Claude')['ask'])
        self.assertEqual(cli.wrote[-1]['response']['response']['behavior'], 'allow')
        cli.say(dict(type='control_request', request_id='r2', request=dict(
            subtype='can_use_tool', tool_name='Bash', input=dict(command=own('Claude') + ' && del notes.txt'))))
        self.assertTrue(self.turn('Claude')['ask'])
        cli = self.codex()
        ask = dict(threadId='th', command=f"powershell.exe -Command '& {own('GPT')}'", commandActions=[dict(type='unknown', command='& ' + own('GPT'))])
        cli.say(dict(id=7, method='item/commandExecution/requestApproval', params=ask))
        self.assertEqual(cli.wrote[-1], dict(jsonrpc='2.0', id=7, result=dict(decision='accept')))
        cli = self.agy()
        cli.say(dict(id=1, method='session/request_permission', params=dict(
            sessionId='g-1', toolCall=dict(toolCallId='c', name='run_command', rawInput=dict(CommandLine=own('Gemini'))),
            options=[dict(optionId='allow', kind='allow_once'), dict(optionId='deny', kind='reject_once')])))
        self.assertEqual(cli.wrote[-1]['result']['outcome'], dict(outcome='selected', optionId='allow'))
        self.assertIsNone(self.turn('Gemini')['ask'])

    def test_an_old_yes_never_reaches_a_later_turn(self):
        asked = dict(type='control_request', request_id='1', request=dict(subtype='can_use_tool', tool_name='Bash', input=dict(command='rm')))
        cli = self.claude('@Claude one')
        cli.say(asked)
        old = self.turn('Claude')['ask']['id']
        cli.quit('gone')
        self.ask('@Claude two')
        cli = until(lambda: next((c for c in Fake.all[1:] if c.argv[0] == 'claude' and c.wrote), None))
        cli.say(asked)      # A new process counts from 1 again.
        self.assertFalse(self.hub.act('Claude', 'answer', id=old, allow=True))
        self.assertEqual(len(cli.wrote), 1)

    def test_everybody_asks_first_until_the_owner_loosens_it(self):
        self.assertEqual(self.hub.permission, 'ask')
        argv = self.claude().argv
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'manual')
        gpt = self.codex()
        start = next(row for row in gpt.wrote if row['method'] == 'thread/start')['params']
        self.assertEqual((start['approvalPolicy'], start['approvalsReviewer'], start['sandbox']), ('untrusted', 'user', 'workspace-write'))
        gemini = self.agy()
        self.assertNotIn('session/set_mode', [row['method'] for row in gemini.wrote])      # It already asks by itself.
        for cli in Fake.all:
            self.assertFalse([word for word in cli.argv if 'dangerously' in word or 'bypass' in word or 'yolo' in word.lower()])
        self.hub.set_permission('edits')
        self.assertEqual(live_agents.Hub(self.root, spawn=Fake).permission, 'edits')
        with self.assertRaises(ValueError):
            self.hub.set_permission('bypassPermissions')

    def test_no_level_skips_permissions(self):
        self.assertEqual(sorted(live_agents.Claude.MODES.values()), ['acceptEdits', 'auto', 'manual'])
        self.assertEqual(sorted(live_agents.Gemini.MODES.values()), ['accept-edits', 'auto', 'default'])
        for mode in live_agents.GPT.MODES.values():
            self.assertNotEqual(mode['approvalPolicy'], 'never')
            self.assertEqual(mode['sandbox'], 'workspace-write')

    # ---- Stopping ----
    def test_stop_keeps_what_was_written_and_goes_on_with_the_rest(self):
        cli = self.claude('@Claude a long one')
        self.ask('@Claude and this')
        cli.say(text('half of it'))
        self.hub.act('Claude', 'stop')
        self.assertEqual(cli.wrote[-1]['request']['subtype'], 'interrupt')
        cli.say(dict(type='result', subtype='error_during_execution', is_error=True))
        self.assertEqual((self.posts('Claude')[0]['body'], self.posts('Claude')[0]['live']['state']), ('half of it', 'stopped'))
        self.assertIn('and this', until(lambda: len(cli.wrote) > 2 and cli.wrote[2])['message']['content'])

    def test_a_stop_that_is_ignored_ends_the_process(self):
        with patch.object(live_agents, 'STOP_SECONDS', .05):
            cli = self.claude()
            self.hub.act('Claude', 'stop')
            until(lambda: cli.killed and self.turn('Claude')['state'] == 'stopped')

    def test_a_second_stop_ends_it_at_once(self):
        cli = self.claude()
        self.hub.act('Claude', 'stop')
        self.assertFalse(cli.killed)
        self.hub.act('Claude', 'stop')
        self.assertTrue(cli.killed)
        self.assertEqual(self.turn('Claude')['state'], 'stopped')

    # ---- The other two protocols ----
    def test_gemini_streams_asks_and_stops_over_its_protocol(self):
        cli = self.agy()
        self.assertEqual(cli.argv[:2], ['agy', 'acp'])
        self.assertIn('are you there', cli.wrote[-1]['params']['prompt'][0]['text'])
        self.assertEqual(self.hub.models('Gemini'), [('', '默认'), ('gemini-4-carbon-high', 'Carbon')])
        cli.say(self.update(sessionUpdate='agent_message_chunk', content=dict(type='text', text='Yes, '), messageId='m1'))
        cli.say(self.update(sessionUpdate='agent_message_chunk', content=dict(type='text', text='here.'), messageId='m1'))
        cli.say(self.update('someone-else', sessionUpdate='agent_message_chunk', content=dict(type='text', text='noise')))
        call = dict(toolCallId='c1', name='write_file', kind='edit', rawInput=dict(Path='hello.txt', Content='hi'))
        cli.say(self.update(sessionUpdate='tool_call', status='in_progress', **call))
        cli.say(dict(id=1, method='session/request_permission', params=dict(
            sessionId='g-1', toolCall=dict(call, content=[dict(type='diff', path='hello.txt', newText='hi')]),
            options=[dict(optionId='allow', kind='allow_once'), dict(optionId='deny', kind='reject_once')])))
        ask = self.turn('Gemini')['ask']
        self.assertEqual((ask['name'], ask['detail']), ('write_file', 'hello.txt'))
        self.assertIn('+hi', ask['change'])
        self.hub.act('Gemini', 'answer', id=ask['id'], allow=True)
        self.assertEqual(cli.wrote[-1]['result'], dict(outcome=dict(outcome='selected', optionId='allow')))
        cli.say(self.update(sessionUpdate='tool_call_update', status='completed', **call))
        self.hub.act('Gemini', 'stop')
        self.assertEqual(cli.wrote[-1]['method'], 'session/cancel')
        cli.say(dict(id='session/prompt#3', result=dict(stopReason='cancelled')))
        self.assertEqual((self.posts('Gemini')[0]['body'], self.posts('Gemini')[0]['live']['state']), ('Yes, here.', 'stopped'))
        self.assertFalse(cli.killed)      # It stopped by itself and stays ready for the next message.

    def test_gemini_no_stays_no(self):
        cli = self.agy()
        options = [dict(optionId='allow', kind='allow_once'), dict(optionId='deny', kind='reject_once')]
        cli.say(dict(id=1, method='session/request_permission', params=dict(sessionId='g-1', toolCall=dict(toolCallId='c', name='run_command'), options=options)))
        self.hub.act('Gemini', 'answer', id=self.turn('Gemini')['ask']['id'], allow=False)
        self.assertEqual(cli.wrote[-1]['result']['outcome']['optionId'], 'deny')

    def test_gemini_never_starts_a_turn_when_asking_first_cannot_be_set(self):
        self.ask('@Gemini hello')
        cli = self.named('agy')
        cli.say(dict(id='initialize#1', result={}))
        cli.say(dict(id='session/new#2', result=dict(sessionId='g', modes=dict(currentModeId='auto'))))
        switch = next(row for row in cli.wrote if row['method'] == 'session/set_mode')
        self.assertEqual(switch['params']['modeId'], 'default')
        self.assertNotIn('session/prompt', [row['method'] for row in cli.wrote])      # It waits until it asks first.
        cli.say(dict(id=switch['id'], error=dict(message='no such mode')))
        self.assertEqual(self.turn('Gemini')['state'], 'failed')
        self.assertNotIn('session/prompt', [row['method'] for row in cli.wrote])

    def test_a_missing_sign_in_is_told_with_the_command_that_fixes_it(self):
        self.ask('hello')
        self.first().say(dict(type='result', subtype='success', is_error=True, result='Not logged in · Please run /login'))
        turn = self.turn('Claude')
        self.assertIn('claude auth login', turn['error'])
        self.assertNotIn('/login', turn['error'].replace('claude auth login', ''))
        self.assertIn('（已换 Gemini 接）', turn['error'])
        self.assertTrue(self.first().killed)      # The next message starts it again, signed in by then.

    def test_codex_asks_first_whether_anybody_is_signed_in(self):
        self.ask('@GPT hello')
        cli = self.named('codex')
        cli.say(dict(id='initialize#1', result={}))
        account = next(row for row in cli.wrote if row.get('method') == 'account/read')
        cli.say(dict(id=account['id'], result=dict(account=None, requiresOpenaiAuth=False)))       # Another provider: go on.
        self.assertEqual(self.turn('GPT')['state'], 'running')
        cli.say(dict(id=account['id'], result=dict(account=None, requiresOpenaiAuth=True)))
        self.assertIn('codex login', self.turn('GPT')['error'])

    def test_codex_names_the_file_it_changes(self):
        cli = self.codex()
        cli.say(dict(id=cli.wrote[-1]['id'], result=dict(turn=dict(id='tu'))))
        item = dict(type='fileChange', id='f', changes=[dict(path='D:/work/note.txt', kind=dict(type='add'), diff='good morning')])
        cli.say(dict(method='item/started', params=dict(threadId='th', item=item)))
        cli.say(dict(id=8, method='item/fileChange/requestApproval', params=dict(threadId='th', itemId='f')))
        self.assertEqual(self.turn('GPT')['ask']['detail'], 'D:/work/note.txt')
        self.assertIn('good morning', self.turn('GPT')['ask']['change'])
        item = dict(type='mcpToolCall', id='m', server='calendar', tool='list_events', arguments={}, status='inProgress')
        cli.say(dict(method='item/started', params=dict(threadId='th', item=item)))
        self.assertEqual(self.turn('GPT')['parts'][-1]['detail'], 'calendar · list_events')

    def test_codex_handshake_ask_and_interrupt(self):
        cli = self.codex()
        self.assertIn('run it', cli.wrote[-1]['params']['input'][0]['text'])
        cli.say(dict(id=cli.wrote[-1]['id'], result=dict(turn=dict(id='tu'))))
        cli.say(dict(method='item/started', params=dict(threadId='th', item=dict(type='commandExecution', id='c', command='echo hi'))))
        cli.say(dict(id=7, method='item/commandExecution/requestApproval', params=dict(threadId='th', command='echo hi')))
        self.hub.act('GPT', 'answer', id=self.turn('GPT')['ask']['id'], allow=True)
        self.assertEqual(cli.wrote[-1], dict(jsonrpc='2.0', id=7, result=dict(decision='accept')))
        self.hub.act('GPT', 'stop')
        self.assertEqual(cli.wrote[-1]['params'], dict(threadId='th', turnId='tu'))
        cli.say(dict(method='turn/completed', params=dict(threadId='th', turn=dict(id='tu', status='interrupted'))))
        self.assertEqual(self.turn('GPT')['state'], 'stopped')

    def test_of_codex_only_the_last_words_are_posted(self):
        def say(cli, uid, phase, words):
            cli.say(dict(method='item/started', params=dict(threadId='th', item=dict(type='agentMessage', id=uid, text='', phase=phase))))
            cli.say(dict(method='item/agentMessage/delta', params=dict(threadId='th', itemId=uid, delta=words)))
        over = dict(method='turn/completed', params=dict(threadId='th', turn=dict(status='completed')))
        note, answer = 'I am comparing the two runs line by line now. ' * 9, 'The second run is right. ' * 13
        cli = self.codex()
        say(cli, 'a', 'commentary', note), say(cli, 'b', 'final_answer', 'The second one.')
        self.assertEqual(self.turn('GPT')['parts'][0]['text'], note)      # The page still shows it while it works.
        cli.say(over)
        self.ask('@GPT and why'), until(lambda: self.turn('GPT')['state'] == 'running')
        say(cli, 'c', None, answer), say(cli, 'd', None, 'That is all.'), cli.say(over)
        self.ask('@GPT go on'), until(lambda: self.turn('GPT')['state'] == 'running')
        say(cli, 'e', 'commentary', note), cli.say(over)      # Nothing else was said.
        self.assertEqual([p['body'] for p in self.posts('GPT')], ['The second one.', 'That is all.', note.strip()])

    def test_the_board_command_runs_in_the_shell_each_assistant_types_into(self):
        rules = {role: self.hub.rules(role) for role in ('Claude', 'GPT', 'Gemini')}
        self.assertEqual({role: 'task new' in text for role, text in rules.items()}, dict(Claude=True, GPT=False, Gemini=False))   # The lead registers.
        said = {role: next(row for row in text.splitlines() if '--data-dir' in row) for role, text in rules.items()}
        for role, line in said.items():
            self.assertIn(f'agent.py" --as {role} --data-dir', line)
            # PowerShell only runs a quoted program after an ampersand; Bash would take it for something else.
            self.assertEqual('：& "' in line, os.name == 'nt' and role != 'Claude', line)

    def test_a_program_that_is_slow_to_start_holds_up_nobody(self):
        begun, go = threading.Event(), threading.Event()

        def slow(*given):
            begun.set()
            go.wait(5)
            return Fake(*given)
        self.hub.spawn = slow
        self.ask('hello')
        self.assertTrue(begun.wait(5))
        reached = threading.Event()
        threading.Thread(target=lambda: (self.hub.act('Claude', 'stop'), self.hub.snapshot(), reached.set()), daemon=True).start()
        self.assertTrue(reached.wait(2), 'the page waits for the program')
        self.assertEqual(self.turn('Claude')['state'], 'stopped')
        go.set()
        late = until(lambda: Fake.all and Fake.all[0].killed and Fake.all[0])
        self.assertEqual(late.wrote, [])

    # ---- Conversations ----
    def test_a_lost_conversation_starts_over_with_the_rules(self):
        for role, answer in (('GPT', 'thread/resume'), ('Gemini', 'session/resume'), ('Claude', '')):
            Fake.all = []
            self.hub.save(role + live_agents.ALONE, session='old')
            self.hub.submit_private(role, dict(id='p', author='owner', body='just between us', created_at='2026-01-01T07:00:00'))
            cli = self.first()
            if answer:
                cli.say(dict(id=cli.wrote[-1]['id'], result={}))
                resume = next(row for row in cli.wrote if row.get('method') == answer)
                cli.say(dict(id=resume['id'], error=dict(message='not found')))
            else:
                self.assertIn('--resume', cli.argv)
                cli.quit('No conversation found with session ID: old')
            cli = self.first(1)
            if answer:
                cli.say(dict(id=cli.wrote[-1]['id'], result={}))
                start = next(row for row in cli.wrote if row.get('method') in {'thread/start', 'session/new'})
                cli.say(dict(id=start['id'], result=dict(thread=dict(id='new'), sessionId='new', modes=dict(currentModeId='default'))))
            said = json.dumps(cli.wrote[-1], ensure_ascii=False)
            self.assertTrue('不要带到讨论室' in said and 'just between us' in said, role)

    def test_private_talk_is_a_conversation_of_its_own(self):
        private_notes.publish(self.root, 'owner', 'Claude', dict(body='a secret', client_id='s' * 32), made := [])
        self.hub.submit_private('Claude', made[0])
        cli = self.first()
        self.assertIn('a secret', cli.wrote[0]['message']['content'])
        cli.say(dict(type='system', subtype='init', session_id='secret'))
        cli.say(text('Understood.')), cli.say(DONE)
        rows = private_notes.history(self.root, 'owner', 'Claude')['items']
        self.assertEqual([r['body'] for r in rows], ['a secret', 'Understood.'])
        self.assertEqual(self.posts('Claude'), [])
        self.ask('@Claude a public question')
        public = self.first(1)
        self.assertNotIn('--resume', public.argv)
        self.assertNotIn('a secret', public.wrote[0]['message']['content'])

    def test_an_earlier_conversation_comes_back_and_the_model_changes(self):
        def talk(session, body):
            count = len(Fake.all)
            self.ask('@Claude ' + body)
            cli = self.first(count)
            cli.say(dict(type='system', subtype='init', session_id=session))
            cli.say(text('ok')), cli.say(DONE)
            return cli
        talk('s-1', 'the table')
        self.hub.act('Claude', 'fresh')
        talk('s-2', 'the caption')
        self.assertEqual([(p['session'], p['title']) for p in self.hub.saved('Claude')['past']], [('s-2', 'the caption'), ('s-1', 'the table')])
        self.hub.act('Claude', 'open', id='s-1')
        self.hub.act('Claude', 'model', id='opus')
        argv = talk('s-1', 'go on').argv
        self.assertEqual((argv[argv.index('--resume') + 1], argv[argv.index('--model') + 1]), ('s-1', 'opus'))
        for bad in (dict(action='open', id='unknown'), dict(action='model', id='--dangerously')):
            with self.assertRaises(ValueError):
                self.hub.act('Claude', **bad)

    def test_a_real_board_resumes_and_a_scratch_board_leaves_no_trace(self):
        kept, scratch = live_agents.Claude('old', 'x').args, live_agents.Claude('old', 'x', leave_no_trace=True).args
        self.assertEqual((kept[kept.index('--resume') + 1], '--no-session-persistence' in kept), ('old', False))
        self.assertTrue('--no-session-persistence' in scratch and '--resume' not in scratch)
        with patch.object(roster, 'scratch', return_value=True):
            self.assertIn('--no-session-persistence', self.hub.driver('Claude').args)

        def opening(**more):
            return [event[1] for event in live_agents.GPT('old', 'x', **more)._reply('initialize', {}, None) if event[0] == 'send'][1]
        self.assertEqual(opening()['method'], 'thread/resume')
        self.assertEqual((opening(leave_no_trace=True)['method'], opening(leave_no_trace=True)['params']['ephemeral']), ('thread/start', True))

    def test_a_model_change_waits_for_the_running_turn(self):
        cli = self.claude('@Claude one')
        self.hub.act('Claude', 'model', id='opus')
        self.assertFalse(cli.killed)
        cli.say(text('finished'))
        self.ask('@Claude two')
        cli.say(DONE)
        self.assertTrue(cli.killed)
        self.assertIn('opus', self.first(1).argv)

    def test_a_late_error_from_an_old_turn_leaves_the_new_one_alone(self):
        gate, prompt = threading.Event(), self.hub.prompt

        def slow(worker, posts):
            if 'one' in posts[0]['body']:
                gate.wait(3)
                raise RuntimeError('the old one broke')
            return prompt(worker, posts)
        self.hub.prompt = slow
        self.ask('@Claude one')
        self.hub.act('Claude', 'fresh')
        self.ask('@Claude two')
        cli = self.first()
        gate.set()
        time.sleep(.1)
        self.assertFalse(cli.killed)
        self.assertEqual(self.turn('Claude')['state'], 'running')

    # ---- Who answers ----
    def test_only_the_lead_answers_a_message_without_a_name(self):
        plain = self.ask('anybody there')
        self.assertEqual((plain['live_roles'], self.desktops(plain)), (['Claude'], []))
        self.assertEqual(self.ask('@大家 hello')['live_roles'], ['Claude', 'GPT', 'Gemini'])
        until(lambda: len(Fake.all) == 3)

    def test_switched_off_goes_back_to_the_desktop_window(self):
        self.hub.act('Claude', 'switch', on=False)
        named, plain = self.ask('@Claude hello'), self.ask('anybody there')
        self.assertEqual((named.get('live_roles'), self.desktops(named)), (None, ['Claude']))
        self.assertIsNone(plain.get('live_roles'))
        self.assertIn('Claude', self.desktops(plain))
        self.assertEqual(Fake.all, [])

    def test_a_missing_assistant_leaves_nobody_waiting(self):
        self.only('Claude', 'GPT')
        post = self.ask('@Gemini draw this')
        self.assertEqual((post['live_roles'], post['absent']), (['Claude'], ['Gemini']))
        said = self.first().wrote[0]['message']['content']
        self.assertIn('Gemini 不在这块看板上，由你接', said)
        self.assertNotIn('@Gemini 或', said.split('现在请回')[0])      # The lead is told whom it can really pass work to.
        self.only('GPT')
        self.assertEqual(self.ask('and now')['live_roles'], ['GPT'])
        self.assertEqual(self.hub.lead, 'GPT')

    def test_an_owner_who_writes_english_is_answered_in_english(self):
        claude = self.claude('find it for me')
        self.assertTrue(claude.wrote[0]['message']['content'].endswith(live_agents.TONGUE))
        self.finish(claude, '@GPT find it')
        gpt = self.named('codex')
        gpt.say(dict(id='initialize#1', result={})), gpt.say(dict(id='thread/start#2', result=dict(thread=dict(id='th'))))
        self.finish(gpt, '找到了，在第三页。')
        until(lambda: len(claude.wrote) == 2)
        self.assertTrue(claude.wrote[1]['message']['content'].endswith(live_agents.TONGUE))     # What another assistant writes does not count.
        self.finish(claude, 'Page three.')
        self.ask('@Claude 谢谢')
        until(lambda: len(claude.wrote) == 3)
        self.assertNotIn(live_agents.TONGUE, claude.wrote[2]['message']['content'])

    def test_a_message_from_a_phone_that_may_not_drive_wakes_nobody(self):
        made = []
        project.post(self.root, 'owner', '@Claude hello', client_id='h' * 32, route=lambda *_: dict(held=True), made=made)
        self.assertEqual(self.desktops(made[0]), [])
        self.assertNotIn('live_roles', made[0])

    def test_work_goes_out_and_comes_back_for_review(self):
        claude = self.claude('find it for me')
        claude.say(text('If you write @GPT it comes.\n@Gemini find the meeting notes')), claude.say(DONE)
        post = self.posts('Claude')[0]
        self.assertEqual(post['live_roles'], ['Gemini'])      # A name inside a sentence does not count.
        self.assertNotIn('Gemini', self.desktops(post))
        gemini = self.named('agy')
        gemini.say(dict(id='initialize#1', result={}))
        gemini.say(dict(id='session/new#2', result=dict(sessionId='g-1', modes=dict(currentModeId='default'))))
        self.assertIn('find the meeting notes', json.dumps(gemini.wrote, ensure_ascii=False))
        self.assertIn('它会来验收', json.dumps(gemini.wrote, ensure_ascii=False))
        self.finish(gemini, '@GPT your turn')
        until(lambda: len(claude.wrote) == 2)
        self.assertEqual(len(Fake.all), 2)      # Only the lead can start somebody.
        self.assertNotIn('live_roles', self.posts('Gemini')[0])
        said = claude.wrote[1]['message']['content']
        self.assertTrue('@GPT your turn' in said and live_agents.BACK in said)
        self.finish(claude, 'All there.')
        self.assertEqual(self.posts('Claude')[-1]['parent_id'], self.posts('Gemini')[0]['id'])
        time.sleep(.1)
        self.assertEqual((len(claude.wrote), len(gemini.wrote)), (2, 3))      # Accepted: nobody is asked again.

    def test_a_loop_of_two_ends_by_itself(self):
        claude, gpt = self.claude('make it perfect'), None
        for turn in range(live_agents.ROUNDS):
            self.finish(claude, '@GPT not yet, once more')
            if gpt is None:
                gpt = self.named('codex')
                gpt.say(dict(id='initialize#1', result={})), gpt.say(dict(id='thread/start#2', result=dict(thread=dict(id='th'))))
            until(lambda: sum(row.get('method') == 'turn/start' for row in gpt.wrote) == turn + 1)
            self.finish(gpt, f'version {turn}')
            until(lambda: len(claude.wrote) == turn + 2)
        self.assertIn(live_agents.LAST, claude.wrote[-1]['message']['content'])
        self.finish(claude, '@GPT and again')
        time.sleep(.1)
        self.assertEqual(sum(row.get('method') == 'turn/start' for row in gpt.wrote), live_agents.ROUNDS)

    def test_the_lead_hears_when_passed_on_work_failed_but_not_when_the_owner_refused(self):
        claude = self.claude('run it for me')
        self.finish(claude, '@GPT run it')
        gpt = self.named('codex')
        gpt.say(dict(id='initialize#1', result={})), gpt.say(dict(id='thread/start#2', result=dict(thread=dict(id='th'))))
        gpt.say(dict(method='turn/completed', params=dict(threadId='th', turn=dict(status='failed', error=dict(message='usage limit')))))
        said = until(lambda: len(claude.wrote) == 2 and claude.wrote[1])['message']['content']
        self.assertIn('没做成：usage limit', said)
        self.finish(claude, '@GPT try the short version')
        until(lambda: sum(row.get('method') == 'turn/start' for row in gpt.wrote) == 2)
        gpt.say(dict(id=7, method='item/commandExecution/requestApproval', params=dict(threadId='th', itemId='c', command='rm x')))
        self.hub.act('GPT', 'answer', id=self.turn('GPT')['ask']['id'], allow=False)
        self.finish(gpt, 'You said no, so I stopped.')
        time.sleep(.1)
        self.assertEqual(len(claude.wrote), 2)

    def test_a_program_left_running_keeps_its_process(self):
        waits = []
        with patch.object(live_agents.Worker, '_later', lambda worker, seconds, run: waits.append(seconds)):
            cli = self.claude('train it')
            self.finish(cli, 'Nothing is running.')
            self.ask('@Claude now train')
            until(lambda: len(cli.wrote) == 2)
            cli.say(dict(type='assistant', message=dict(content=[dict(type='tool_use', id='t', name='Bash', input=dict(command='python train.py', run_in_background=True))])))
            self.finish(cli, 'Training.')
        self.assertEqual(waits, [live_agents.IDLE_SECONDS, live_agents.LONG_SECONDS])

    # ---- While the owner is away ----
    def shift(self, *events, board=''):
        (self.root / 'board.md').write_text('| ID | Task | Status | Owner |\n| --- | --- | --- | --- |\n' + board, encoding='utf-8')
        storage.write(self.root / 'attachments/night-watch/events.json', dict(events=list(events)))
        shift = night_shift.NightShift(self.hub)
        shift.patrol = lambda: None
        return shift

    def test_nobody_is_woken_until_the_owner_allows_it(self):
        shift = self.shift(dict(id='e1', type='task_complete', task='T001', done=60, total=60))
        self.assertEqual((shift.look(), Fake.all), ('', []))
        self.hub.set_night(True)
        self.assertIn('T001 跑完了（60/60）', shift.look())
        said = self.first().wrote[0]['message']['content']
        self.assertTrue('[夜班 · ' in said and live_agents.SHIFT in said)
        self.assertEqual(shift.look(), '')      # Somebody is at work now.
        self.finish(self.first(), 'Next one started.')
        self.assertIsNone(self.posts('Claude')[0]['parent_id'])
        self.assertEqual(shift.look(), '')      # And the same thing is not told twice.

    def test_unfinished_tasks_are_told_when_nobody_is_on_them(self):
        shift = self.shift(board='| T001 | Cut the clips | 3/12 · 约 23:00 | GPT |\n| T002 | Ask the owner | queued: waiting for owner to choose | GPT |\n'
                                 '| T003 | Train | 5/60 · 约 03:00 | GPT |\n| T004 | Read | blocked: waiting for data | GPT |\n')
        storage.write(self.root / 'attachments/state.json', dict(tasks={}, runs=dict(train=dict(task_id='T003', active=True, done=5, total=60))))
        self.hub.set_night(True)
        told = shift.look()
        self.assertTrue('T001 3/12' in told and not any(name in told for name in ('T002', 'T003', 'T004')), told)

    def test_the_news_is_told_again_an_hour_after_everybody_failed(self):
        self.only('Claude')
        shift = self.shift(dict(id='e1', type='process_exit', task='T001', done=3, total=60))
        self.hub.set_night(True)
        shift.look()
        self.first().say(LIMIT)
        self.assertEqual(shift.look(), '')
        shift.told = {key: at - night_shift.AGAIN for key, at in shift.told.items()}
        self.assertIn('T001', shift.look())

    # ---- When the lead cannot answer ----
    def test_the_next_one_takes_over_when_the_quota_is_used_up(self):
        claude = self.claude('what does this figure say')
        claude.say(text(LIMIT['result']))      # The notice also arrives as ordinary words and must not be posted.
        claude.say(LIMIT), claude.say(LIMIT)
        self.assertEqual(self.turn('Claude')['state'], 'failed')
        self.assertIn('已换 Gemini 接', self.turn('Claude')['error'])
        gemini = self.named('agy')
        gemini.say(dict(id='initialize#1', result={}))
        gemini.say(dict(id='session/new#2', result=dict(sessionId='g-1', modes=dict(currentModeId='default'))))
        said = gemini.wrote[-1]['params']['prompt'][0]['text']
        self.assertTrue('what does this figure say' in said and '换你接' in said)
        gemini.say(self.update(sessionUpdate='agent_message_chunk', content=dict(type='text', text='Look at the left half.'), messageId='m'))
        gemini.say(dict(id='session/prompt#3', result=dict(stopReason='end_turn')))
        self.assertEqual([p['body'] for p in self.posts('Gemini')], ['Look at the left half.'])
        self.assertEqual(self.posts('Claude'), [])
        self.assertEqual((len(Fake.all), len(claude.wrote)), (2, 1))

    def test_nothing_changes_hands_twice_or_against_a_choice(self):
        self.ask('@大家 look')      # Gemini and GPT answer this one anyway.
        until(lambda: len(Fake.all) == 3 and all(c.wrote for c in Fake.all))
        claude = self.named('claude')
        claude.say(LIMIT)
        self.assertEqual([a['queued'] for a in self.hub.snapshot()['agents'] if not a['alone']], [0, 0, 0])
        self.ask('a stopped one is not passed on')
        until(lambda: len(claude.wrote) == 2)
        self.hub.act('Claude', 'stop')
        claude.quit('gone')
        self.assertEqual([a['queued'] for a in self.hub.snapshot()['agents'] if not a['alone']], [0, 0, 0])
        self.hub.submit_private('Claude', dict(id='p', author='owner', body='between us', created_at='2026-01-01T07:00:00'))
        alone = self.first(3)
        alone.say(LIMIT)      # A private message goes to nobody else.
        time.sleep(.1)
        self.assertEqual([a['queued'] for a in self.hub.snapshot()['agents'] if not a['alone']], [0, 0, 0])

    # ---- Brainstorming ----
    def finish(self, cli, words):
        if cli.argv[0] == 'agy':
            cli.say(self.update(sessionUpdate='agent_message_chunk', content=dict(type='text', text=words), messageId=f'm{len(cli.wrote)}'))
            cli.say(dict(id='session/prompt#9', result=dict(stopReason='end_turn')))
        elif cli.argv[0] == 'claude':
            cli.say(text(words)), cli.say(DONE)
        else:
            cli.say(dict(method='item/agentMessage/delta', params=dict(threadId='th', delta=words, itemId=f'i{len(cli.wrote)}')))
            cli.say(dict(method='turn/completed', params=dict(threadId='th', turn=dict(status='completed'))))

    def test_a_brainstorm_asks_all_three_and_they_see_the_last_round(self):
        said = lambda cli: json.dumps(cli.wrote[-1], ensure_ascii=False)
        self.hub.set_storm(True)
        first = self.ask('how do we draw the second object')
        self.assertEqual((first['storm'], first['live_roles']), (True, ['Claude', 'GPT', 'Gemini']))
        claude, gpt, gemini = self.named('claude'), self.named('codex'), self.named('agy')
        claude.say(dict(type='system', subtype='init', session_id='s-1'))
        gpt.say(dict(id='initialize#1', result={})), gpt.say(dict(id='thread/start#2', result=dict(thread=dict(id='th'))))
        gemini.say(dict(id='initialize#1', result={})), gemini.say(dict(id='session/new#2', result=dict(sessionId='g-1', modes=dict(currentModeId='default'))))
        for cli in (claude, gpt, gemini):
            self.assertIn('这是头脑风暴', said(cli))
        before = [len(c.wrote) for c in (claude, gpt, gemini)]
        # One answer each. A name in an answer wakes nobody, neither here nor on the desktop.
        self.finish(claude, 'Reserve a seat.\n@Gemini try it'), self.finish(gpt, 'Let the two touch. @Claude what do you think')
        self.finish(gemini, 'Split it left and right.')
        time.sleep(.1)
        self.assertEqual([[p['parent_id'] for p in self.posts(r)] for r in live_agents.ROLES], [[first['id']]] * 3)
        self.assertEqual([len(c.wrote) for c in (claude, gpt, gemini)], before)
        for post in [first, *(self.posts(r)[0] for r in live_agents.ROLES)]:
            self.assertEqual(self.desktops(post), [])
        # The next line: everybody sees what the other two said, and not their own words again.
        self.ask('one step further')
        until(lambda: all(len(c.wrote) > n for c, n in zip((claude, gpt, gemini), before)))
        words = {claude: 'Reserve a seat', gpt: 'Let the two touch', gemini: 'Split it left and right'}
        for cli in words:
            for other in words:
                self.assertEqual(words[other] in said(cli), other is not cli, said(cli))

    def test_a_brainstorm_leaves_named_and_answered_messages_alone(self):
        self.hub.set_storm(True)
        self.assertEqual(self.ask('@Gemini only you')['live_roles'], ['Gemini'])
        told = project.append_live(self.root, 'GPT', 'Finished drawing', None, 'main', dict(state='done', seconds=1, steps=0))
        replied = self.ask('how many', parent_id=told['id'])
        self.assertEqual((replied['live_roles'], replied.get('storm')), (['GPT'], None))
        self.hub.set_storm(False)
        plain = self.ask('just a line')
        self.assertEqual((plain['live_roles'], plain.get('storm')), (['Claude'], None))

    def test_a_brainstorm_takes_two(self):
        self.hub.set_storm(True)
        self.only('GPT', 'Gemini')
        self.assertEqual((said := self.ask('two of us'))['live_roles'], ['GPT', 'Gemini'])
        self.assertTrue(said['storm'])
        self.only('Gemini')
        alone = self.ask('only me')
        self.assertEqual((alone['live_roles'], alone.get('storm')), (['Gemini'], None))
        self.assertFalse(self.hub.snapshot()['storm'])

    # ---- What they know about the project ----
    def test_they_hear_what_the_project_is_after_and_how_to_call_the_owner(self):
        storage.update_json(self.root, 'project.json', lambda p: p.update(user_name='Captain', question='', deliverable=''))
        blank = self.hub.rules('Claude')
        self.assertIn('「Captain」', blank)
        self.assertIn('about --question', blank)
        self.assertNotIn('--name', blank)
        storage.update_json(self.root, 'project.json', lambda p: p.update(name=project.UNNAMED[1]))
        self.assertIn('--name', self.hub.rules('Claude'))
        self.assertNotIn('about --question', self.hub.rules('GPT'))      # Only the lead writes it down.
        project.configure(self.root, 'What does a meow mean?', 'One page')
        told = self.hub.rules('GPT')
        self.assertIn('What does a meow mean?', told)
        self.assertIn('One page', told)
        self.assertNotIn('about --question', self.hub.rules('Claude'))

    # ---- The owner's rules ----
    def test_an_answer_that_breaks_a_check_is_written_again(self):
        rule = house_rules.add(self.root, 'Claude', 'Give the sample size with every percentage')
        house_rules.guard(self.root, rule['id'], r'\d+% better')
        cli = self.claude('how did it go')
        self.assertIn('Give the sample size with every percentage', cli.wrote[0]['message']['content'])
        cli.say(text('It is 40% better.')), cli.say(DONE)
        self.assertEqual((self.turn('Claude')['state'], self.posts('Claude')), ('running', []))
        self.assertIn(rule['id'], cli.wrote[-1]['message']['content'])
        cli.say(text('17 of 20 are right, 12 before.')), cli.say(DONE)
        self.assertEqual([p['body'] for p in self.posts('Claude')], ['17 of 20 are right, 12 before.'])
        self.assertEqual(house_rules.rows(self.root)[0]['held'], 1)

    def test_the_whole_answer_is_checked_and_the_first_version_stays_out(self):
        rule = house_rules.add(self.root, 'Claude', 'No bare percentages')
        house_rules.guard(self.root, rule['id'], r'\d+% better')
        cli = self.claude('how did it go')
        cli.say(text('It is 40% better. ' * 20)), self.step(cli, 1), cli.say(text('The card is closed.', 1)), cli.say(DONE)
        self.assertEqual((self.turn('Claude')['state'], self.posts('Claude')), ('running', []))
        answer = '17 of 20 are right, 12 before. ' * 10
        cli.say(text(answer)), self.step(cli, 2), cli.say(text('The card is closed.', 1)), cli.say(DONE)
        self.assertEqual([p['body'] for p in self.posts('Claude')], [answer.strip() + '\n\nThe card is closed.'])

    def test_a_second_miss_is_not_posted(self):
        rule = house_rules.add(self.root, 'Claude', 'No bare percentages')
        house_rules.guard(self.root, rule['id'], r'\d+% better')
        cli = self.claude('how did it go')
        cli.say(text('40% better.')), cli.say(DONE)
        cli.say(text('Still 40% better.')), cli.say(DONE)
        self.assertEqual((self.turn('Claude')['state'], self.posts('Claude'), len(Fake.all)), ('failed', [], 1))
        self.assertIn('No bare percentages', self.turn('Claude')['error'])

    # ---- Starting programs ----
    def test_a_scratch_board_starts_no_real_assistant(self):
        def hub(allowed):
            with patch.dict(os.environ, MISS_DRAGON_REAL_CLI=allowed), patch('board.roster.shutil.which', return_value='found'):
                made = live_agents.Hub(self.root)
                self.addCleanup(made.close)
                return made.here(live_agents.ROLES), made.called('owner', '@Claude hello')
        with patch.object(roster, 'scratch', return_value=True):
            self.assertEqual(hub(''), ([], {}))
            self.assertEqual(hub('1')[0], ['Claude', 'GPT', 'Gemini'])

    def test_the_session_that_started_the_board_does_not_leak_in(self):
        kept = {'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_GIT_BASH_PATH', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'ANTHROPIC_BASE_URL'}
        gone = {'CLAUDECODE', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_PID', 'CODEX_THREAD_ID'}
        script = 'import json,os; print(json.dumps(dict(seen=sorted(os.environ))), flush=True)'
        rows, over = [], threading.Event()
        with patch.dict(os.environ, {name: 'x' for name in kept | gone}):
            cli = live_agents.Process([sys.executable, '-c', script], None, rows.append, lambda why: over.set())
        self.assertTrue(over.wait(10))
        cli.child.wait(5), cli.child.stdout.close(), cli.child.stderr.close(), cli.child.stdin.close()
        seen = set(rows[0]['seen'])
        self.assertEqual((kept - seen, gone & seen), (set(), set()))
        self.assertIn(live_agents.MANAGED, seen)

    def test_writing_to_a_stuck_program_returns_at_once(self):
        rows, gone = [], threading.Event()
        cli = live_agents.Process([sys.executable, '-c', 'import time; print("{}", flush=True); time.sleep(30)'], None,
                                  rows.append, lambda why: gone.set())
        begun = time.monotonic()
        cli.write([dict(text='x' * 5_000_000)])      # The other side reads nothing, so the pipe is full long before the end.
        self.assertLess(time.monotonic() - begun, .5)
        until(lambda: rows, 10)
        cli.kill()
        self.assertTrue(gone.wait(10))
        cli.child.wait(5), cli.child.stdout.close(), cli.child.stderr.close()

    def test_a_program_that_is_not_there_says_so(self):
        with self.assertRaisesRegex(FileNotFoundError, 'no-such-assistant'):
            live_agents.Process(['no-such-assistant'], None, None, None)

    def test_somebody_taken_off_the_board_puts_the_work_down(self):
        cli = self.claude()
        self.hub.set_team(['GPT', 'Gemini'])
        self.assertEqual(cli.wrote[-1]['request']['subtype'], 'interrupt')
        cli.say(dict(type='result', subtype='error_during_execution', is_error=True))
        self.assertEqual((self.turn('Claude')['state'], cli.killed), ('stopped', True))
        self.assertEqual((self.hub.lead, self.hub.team, self.hub.here(live_agents.ROLES)), ('GPT', ['GPT', 'Gemini'], ['GPT', 'Gemini']))
        self.assertEqual(self.hub.called('owner', 'hello'), dict(live_roles=['GPT']))
        self.assertEqual(self.hub.called('owner', '@Claude hello'), dict(live_roles=['GPT'], absent=['Claude']))
        with self.assertRaises(ValueError):
            self.hub.set_team([])
        self.hub.set_team(['Claude', 'GPT', 'Gemini'])
        self.assertEqual((self.hub.lead, storage.read(self.root / 'project.json').get('assistants')), ('Claude', None))

    def test_another_folder_starts_new_conversations(self):
        cli = self.claude()
        cli.say(dict(type='system', subtype='init', session_id='s-1')), cli.say(text('ok')), cli.say(DONE)
        with self.assertRaises(ValueError):
            self.hub.set_workspace('relative/path')
        self.hub.set_workspace(str(self.root))
        self.assertEqual((self.hub.cwd, self.hub.saved('Claude')['session']), (self.root.resolve(), None))
        self.ask('@Claude in the new folder')
        self.assertEqual(Path(self.first(1).cwd), self.root.resolve())


if __name__ == '__main__':
    unittest.main()
