"""Who may make an assistant act: the board's own computer, and a phone only after two switches."""
import gzip
import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest

from board import decisions, live_agents, project, remote, roster, storage
from board.app import create_server

ROOT = Path(__file__).resolve().parents[1]
(ROOT / 'work/tests').mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(ROOT / 'work/tests')
HOST, PASSWORD = 'my-board.example.net', 'correct horse battery'


class Fake:
    all = []

    def __init__(self, argv, cwd, on_row, on_exit):
        self.argv, self.say, self.quit, self.wrote = argv, on_row, on_exit, []
        Fake.all.append(self)

    def write(self, rows):
        self.wrote += rows

    def kill(self):
        pass


def until(check, seconds=4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.01)
    raise AssertionError('It never happened')


def words(text):
    return dict(type='stream_event', event=dict(type='content_block_delta', index=0, delta=dict(type='text_delta', text=text)))


class Board(unittest.TestCase):
    def setUp(self):
        Fake.all = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        project.initialize(self.root, 'Example room')
        self.server = create_server(self.root, port=0, spawn=Fake)
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.close, thread)
        self.cookie = ''
        self.count = 0

    def close(self, thread):
        self.server.shutdown(), self.server.server_close(), thread.join()
        for worker in threading.enumerate():
            if worker.name.startswith('room-'):
                worker.join(5)

    def call(self, path, body=None, **headers):
        """A request from the board's own computer."""
        home = f'127.0.0.1:{self.port}'
        return self.send(path, body, {'Host': home, 'Origin': 'http://' + home} | headers)

    def phone(self, path, body=None, **headers):
        """The same request, the way a tunnel hands it over."""
        return self.send(path, body, {'Host': HOST, 'Origin': 'https://' + HOST, 'X-Forwarded-For': '203.0.113.9',
                                      'X-Forwarded-Proto': 'https'} | (dict(Cookie=self.cookie) if self.cookie else {}) | headers)

    def send(self, path, body, headers):
        link = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        data = None if body is None else json.dumps(body)
        link.request('GET' if body is None else 'POST', path, data, headers | ({'Content-Type': 'application/json'} if data else {}))
        answer = link.getresponse()
        if path == '/api/live/stream' and answer.status == 200:
            self.addCleanup(link.close), self.addCleanup(answer.close)
            return answer
        said = answer.read().decode('utf-8', 'replace')     # Pictures come this way too.
        link.close()
        answer.text, answer.json = lambda: said, lambda: json.loads(said)
        return answer

    def message(self, body):
        self.count += 1
        return dict(body=body, client_id=f'{self.count:032x}')

    def open_door(self, **more):
        self.assertEqual(self.call('/api/remote', dict(on=True, host='https://' + HOST + '/', password=PASSWORD, **more)).status, 200)

    def login(self):
        answer = self.phone('/api/login', dict(password=PASSWORD))
        self.assertEqual(answer.status, 200)
        header = answer.getheader('Set-Cookie')
        self.assertTrue(all(part in header for part in ('Secure', 'HttpOnly', 'SameSite=Strict', 'Path=/')), header)
        self.cookie = header.split(';')[0]


class Computer(Board):
    def test_a_message_starts_work_and_the_page_sees_it_grow(self):
        self.assertEqual(self.call('/api/discussion', self.message('@Claude hello')).status, 201)
        cli = until(lambda: Fake.all and Fake.all[0].wrote and Fake.all[0])
        stream = self.call('/api/live/stream')
        self.assertEqual(json.loads(stream.readline()[5:])['agents'][0]['turn']['state'], 'running')
        stream.readline()
        cli.say(words('Hi'))
        self.assertEqual(json.loads(stream.readline()[5:])['agents'][0]['turn']['parts'][0]['text'], 'Hi')

    def test_sending_the_same_message_again_starts_nothing_twice(self):
        body = self.message('@Claude run it once')
        for _ in range(2):      # The connection dropped and the page sent it again.
            self.assertEqual(self.call('/api/discussion', body).status, 201)
        cli = until(lambda: Fake.all and Fake.all[0].wrote and Fake.all[0])
        self.assertEqual(self.call('/api/live').json()['state']['agents'][0]['queued'], 0)
        cli.say(words('Done.')), cli.say(dict(type='result', subtype='success', result=''))
        time.sleep(.1)
        self.assertEqual(len(cli.wrote), 1)
        answer = self.call('/api/discussion').json()['items'][-1]
        self.assertEqual((answer['author'], answer['body'], answer['live']['state']), ('Claude', 'Done.', 'done'))

    def test_a_private_message_is_answered_privately(self):
        for _ in range(2):
            self.assertEqual(self.call('/api/private?peer=Gemini', dict(body='between us', client_id='c' * 32)).status, 201)
        until(lambda: Fake.all and Fake.all[0].wrote)
        self.assertEqual((len(Fake.all), Fake.all[0].argv[0]), (1, 'agy'))
        self.assertNotIn('between us', self.call('/api/discussion').text())

    def test_buttons_and_settings(self):
        self.assertEqual(self.call('/api/live').json()['state']['permission'], 'ask')
        self.assertEqual(self.call('/api/live', dict(action='permission', level='edits')).status, 200)
        self.assertEqual(self.call('/api/live', dict(action='permission', level='everything')).status, 400)
        self.assertEqual(self.call('/api/live', dict(action='workspace', folder='not/absolute')).status, 400)
        self.assertEqual(self.call('/api/live', dict(action='storm', on=True)).status, 200)
        self.assertEqual(self.call('/api/live', dict(role='GPT', action='switch', on=False)).status, 200)
        self.assertEqual(self.call('/api/live', dict(role='Somebody', action='stop')).status, 400)
        state = self.call('/api/live').json()['state']
        self.assertEqual((state['permission'], state['storm'], state['remote']), ('edits', True, False))
        self.assertEqual([a['on'] for a in state['agents'] if a['role'] == 'GPT'], [False, False])

    def test_the_page_is_made_for_whoever_is_on_the_board(self):
        self.assertIn('window.BoardTeam=["Claude", "GPT", "Gemini"]', self.call('/').text())
        self.assertEqual(self.call('/api/live', dict(action='team', roles=['Gemini'])).status, 200)
        self.assertIn('window.BoardTeam=["Gemini"]', self.call('/').text())
        state = self.call('/api/live').json()['state']
        self.assertEqual((state['team'], state['lead']), (['Gemini'], 'Gemini'))
        self.assertEqual([row['id'] for row in self.call('/api/accounts').json()['accounts'] if row['here']], ['owner', 'Gemini'])
        self.assertEqual(self.call('/api/discussion', self.message('hello')).status, 201)
        until(lambda: Fake.all and Fake.all[0].wrote)
        self.assertEqual([cli.argv[0] for cli in Fake.all], ['agy'])
        for nobody in ([], ['Somebody'], 'Claude', None):
            self.assertEqual(self.call('/api/live', dict(action='team', roles=nobody)).status, 400, nobody)

    def test_a_picked_answer_is_said_once_and_wakes_whoever_asked(self):
        value = storage.read(self.root / 'overview.json')
        card = decisions.add(value, 'What comes first?', 'A new cat is not understood.', ['Record more', 'Change the method'], actor='Claude')
        storage.write(self.root / 'overview.json', value)
        for _ in range(2):
            self.assertEqual(self.call('/api/decision', dict(id=card['id'], option=1)).status, 200)
        cli = until(lambda: Fake.all and Fake.all[0].wrote and Fake.all[0])
        said = [row['body'] for row in self.call('/api/discussion').json()['items']]
        self.assertEqual((len(said), cli.argv[0]), (1, 'claude'))
        self.assertIn('Change the method', said[0])

    def test_another_site_cannot_press_a_button(self):
        for origin in ('https://evil.example', 'null', ''):
            self.assertEqual(self.call('/api/live', dict(action='permission', level='auto'), Origin=origin).status, 403)
            self.assertEqual(self.call('/api/discussion', self.message('@Claude delete it'), Origin=origin).status, 403)
        self.assertEqual(self.call('/api/live', **{'Host': 'evil.example'}).status, 403)
        self.assertEqual(Fake.all, [])


class Phone(Board):
    def test_the_door_is_shut_until_the_owner_opens_it(self):
        self.assertEqual(self.phone('/').status, 403)
        self.assertEqual(self.phone('/api/login', dict(password='x')).status, 403)
        self.assertEqual(self.call('/api/remote').json(), dict(on=False, host='', drive=False, password=False))
        # A tunnel that pretends to be the computer still carries its own mark.
        self.assertEqual(self.call('/api/live', dict(action='storm', on=True), **{'CF-Connecting-IP': '203.0.113.9'}).status, 403)
        self.assertEqual(self.call('/api/board', **{'Tailscale-User-Login': 'x'}).status, 403)

    def test_settings_ask_for_an_address_and_a_real_password(self):
        for bad in (dict(on=True), dict(on=True, host=HOST), dict(on=True, host=HOST, password='short'), dict(on=True, host='localhost', password=PASSWORD),
                    dict(on=True, host='evil/../', password=PASSWORD), dict(drive=True), dict(on='yes'), dict(colour='red')):
            self.assertEqual(self.call('/api/remote', bad).status, 400, bad)
        self.open_door()
        kept = (self.root / remote.FILE).read_text()
        self.assertNotIn(PASSWORD, kept)
        self.assertEqual(self.call('/api/remote').json(), dict(on=True, host=HOST, drive=False, password=True))
        self.assertFalse(list((self.root / 'attachments').rglob('remote.json.*')))      # No copy of an old password stays behind.

    def test_a_stranger_sees_only_the_login_page(self):
        self.open_door()
        page = self.phone('/')
        self.assertEqual(page.status, 200)
        self.assertNotIn('Example room', text := page.text())
        self.assertIn('password', text)
        for shown in re.findall(r'(?:src|href)="(/[^"]+)"', text):
            self.assertEqual(self.phone(shown).status, 200, shown)
        for name in roster.LEADS:                       # Nothing on the page tells who works here.
            self.assertNotIn(name.lower(), text.lower())
        for path in ('/api/board', '/api/discussion', '/api/live', '/api/private?peer=Claude', '/api/remote', '/api/expressions'):
            self.assertEqual(self.phone(path).status, 401, path)
        self.assertEqual(self.phone('/files/attachments/remote.json').status, 404)
        self.assertEqual(self.phone('/api/discussion', self.message('@Claude hello')).status, 401)
        self.assertEqual(self.phone('/', Host='other.example.net').status, 403)
        self.assertEqual(Fake.all, [])

    def test_a_phone_reads_and_leaves_messages_but_starts_nobody(self):
        self.open_door()
        self.login()
        self.assertEqual((self.phone('/').status, self.phone('/api/board').status), (200, 200))
        self.assertFalse(self.phone('/api/me').json()['local'])
        self.assertEqual(self.phone('/api/discussion', self.message('@Claude hello from the train')).status, 201)
        self.assertEqual(self.phone('/api/private?peer=Claude', dict(body='hello', client_id='c' * 32)).status, 201)
        self.assertTrue(self.phone('/api/discussion').json()['items'][-1]['held'])
        self.assertEqual(self.phone('/api/live').json(), dict(allowed=False, local=False))
        for path, body in (('/api/live', dict(role='Claude', action='stop')), ('/api/live', dict(action='permission', level='auto')),
                           ('/api/decision', dict(id='D1', option=0)), ('/api/tree/approve', dict(path='x', approved=True)),
                           ('/api/remote', dict(drive=True)), ('/api/open', dict(i=0)), ('/api/project', dict(user_name='x')),
                           ('/api/room/poke', dict(x=1)), ('/api/agent/session-hook', dict(x=1)), ('/api/anything-new', dict(x=1))):
            self.assertEqual(self.phone(path, body).status, 403, path)
        for path in ('/api/live/stream', '/api/agent/sessions', '/api/room/wait?as=Claude', '/api/remote', '/api/permission/wait?id=x'):
            self.assertEqual(self.phone(path).status, 403, path)
        time.sleep(.1)
        self.assertEqual(Fake.all, [])

    def test_only_what_travels_to_a_phone_is_packed(self):
        self.open_door()
        self.login()
        there = {'Host': HOST, 'X-Forwarded-For': '203.0.113.9', 'X-Forwarded-Proto': 'https', 'Cookie': self.cookie}
        for headers, packed in ((there, True), ({'Host': f'127.0.0.1:{self.port}'}, False)):
            link = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            link.request('GET', '/board.css', None, headers | {'Accept-Encoding': 'gzip'})
            answer = link.getresponse()
            body = answer.read()
            link.close()
            self.assertEqual((answer.status, answer.getheader('Content-Encoding') == 'gzip'), (200, packed))
            self.assertIn(b'--paper', gzip.decompress(body) if packed else body)

    def test_the_second_switch_lets_it_work_from_outside(self):
        self.open_door(drive=True)
        self.login()
        self.assertEqual(self.phone('/api/discussion', self.message('@Claude go on')).status, 201)
        cli = until(lambda: Fake.all and Fake.all[0].wrote and Fake.all[0])
        first = self.phone('/api/live').json()
        self.assertTrue(first['allowed'] and not first['local'] and first['state']['remote'])
        cli.say(dict(type='control_request', request_id='r', request=dict(subtype='can_use_tool', tool_name='Write', input=dict(file_path='a'))))
        news = self.phone(f"/api/live?since={first['state']['revision']}").json()['state']
        ask = news['agents'][0]['turn']['ask']
        self.assertEqual(self.phone('/api/live', dict(role='Claude', action='answer', id=ask['id'], allow=True)).json(), dict(ok=True))
        self.assertEqual(cli.wrote[-1]['response']['response']['behavior'], 'allow')
        # How often they ask, the folder and the switches themselves stay on the computer.
        for body in (dict(action='permission', level='auto'), dict(action='workspace', folder=str(self.root)),
                     dict(action='night', on=True), dict(action='team', roles=['GPT'])):
            self.assertEqual(self.phone('/api/live', body).status, 403)
        self.assertEqual(self.phone('/api/remote', dict(drive=True)).status, 403)
        # Turning it off on the computer counts at once.
        self.assertEqual(self.call('/api/remote', dict(drive=False)).status, 200)
        self.assertEqual(self.phone('/api/live', dict(role='Claude', action='stop')).status, 403)

    def test_a_cookie_ends_with_the_password_and_with_the_door(self):
        self.open_door()
        self.login()
        for wrong in ('__Host-board=', '__Host-board=1.x', '__Host-board=99999999999.' + 'a' * 64, self.cookie[:-1] + ('0' if self.cookie[-1] != '0' else '1')):
            self.assertEqual(self.phone('/api/board', Cookie=wrong).status, 401, wrong)
        self.assertEqual(self.phone('/api/board').status, 200)
        self.assertEqual(self.phone('/api/board', None, Origin='https://evil.example').status, 200)      # Reading is guarded by the browser itself.
        self.assertEqual(self.phone('/api/discussion', self.message('x'), Origin='https://evil.example').status, 403)
        self.call('/api/remote', dict(password='another long password'))
        self.assertEqual(self.phone('/api/board').status, 401)
        self.call('/api/remote', dict(on=False))
        self.assertEqual(self.phone('/').status, 403)

    def test_logging_out_forgets_the_phone(self):
        self.open_door()
        self.login()
        self.assertIn('Max-Age=0', self.phone('/api/logout', dict(x=1)).getheader('Set-Cookie'))

    def test_guessing_gets_slower(self):
        self.open_door()
        answers = [self.phone('/api/login', dict(password=f'guess number {n}')).status for n in range(remote.FREE_TRIES)]
        self.assertEqual(answers, [403] * remote.FREE_TRIES)
        self.assertEqual(self.phone('/api/login', dict(password=PASSWORD)).status, 429)      # Even the right one waits.


if __name__ == '__main__':
    unittest.main()
