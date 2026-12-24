"""Opening the board from a phone. Off until the owner turns it on, on the board's own computer.

The board itself keeps listening on 127.0.0.1 only. A tunnel the owner runs
(Tailscale or Cloudflare) brings a phone's request to that address, and this
module tells the two apart:

* ``computer``: the browser is on the same computer. The page works as before.
* ``phone``: the request came through the tunnel, for the one address written in
  the settings, and carries a cookie from a successful login.

Anything else is refused. A phone can read the board and leave messages. Making
an assistant act needs a second switch, and settings are changed on the computer.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import storage

FILE = 'attachments/remote.json'
COOKIE = '__Host-board'
KEEP_DAYS = 30
SHORTEST = 10                                    # Letters in a password that guards a computer.
COMPUTER = {'127.0.0.1', 'localhost', '::1'}
# Any of these means a proxy or a tunnel carried the request here.
CARRIED = ('forwarded', 'x-forwarded-', 'x-real-ip', 'cf-', 'cdn-loop', 'tailscale-', 'ngrok-')
FREE_TRIES, FIRST_WAIT, LONGEST_WAIT = 5, 30, 900

# What a phone may send. Everything that is not listed stays on the computer.
WRITES = {'/api/discussion', '/api/discussion/delete', '/api/reaction', '/api/bookmark', '/api/favorite',
          '/api/tree/read', '/api/plan/check', '/api/mood', '/api/private', '/api/cognition/ack-slot'}
# These make an assistant do something, so they need the second switch as well.
DRIVES = {'/api/live', '/api/decision', '/api/todo/action', '/api/todo/batch-decide', '/api/todo/tidy-archive',
          '/api/tree/approve', '/api/permission/decide'}
# The login page's own pictures: public artwork, nothing about this board.
OPEN = {'/favicon-32.png', '/apple-touch-icon.png', '/sticker/owner-wave.webp'}
# Reading these is for programs on the computer itself.
HIDDEN = ('/api/room/', '/api/agent/', '/api/permission/', '/api/live/stream', '/api/remote')

logger = logging.getLogger(__name__)


def carried(headers):
    return any(name.lower().startswith(CARRIED) for name in headers)


def scramble(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=2**26).hex()


def address(value):
    """The host name of the tunnel, however it was pasted."""
    text = str(value or '').strip().lower()
    host = urlsplit(text if '://' in text else 'https://' + text).hostname or ''
    if not re.fullmatch(r'(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]', host):
        raise ValueError('填隧道给你的网址，例如 https://my-pc.example.ts.net')
    return host


class Access:
    """Who is asking, and what they may do from there."""

    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.Lock()
        self.misses, self.until = 0, 0.0

    # ---- Settings -------------------------------------------------------------
    def settings(self):
        value = storage.read(storage.relative_file(self.root, FILE), {})
        return value if isinstance(value, dict) else {}

    @property
    def on(self):
        kept = self.settings()
        return kept.get('on') is True and all(kept.get(key) for key in ('host', 'salt', 'password', 'secret'))

    @property
    def drive(self):
        """Whether a phone may make assistants act on this computer."""
        return self.on and self.settings().get('drive') is True

    def view(self):
        """What the settings panel shows. The password and the signing secret never leave the file."""
        kept = self.settings()
        return dict(on=self.on, host=kept.get('host') or '', drive=self.drive, password=bool(kept.get('password')))

    def configure(self, payload):
        """Turn it on or off, or change the address, the password or the second switch. Computer only."""
        if not isinstance(payload, dict) or set(payload) - {'on', 'host', 'password', 'drive'}:
            raise ValueError('填网址、密码和开关')
        for name in ('on', 'drive'):
            if name in payload and type(payload[name]) is not bool:
                raise ValueError('开关只有开和关')
        fresh = {}
        if payload.get('host'):
            fresh['host'] = address(payload['host'])
        if payload.get('password'):
            password = payload['password']
            if not isinstance(password, str) or not SHORTEST <= len(password) <= 200:
                raise ValueError(f'密码至少 {SHORTEST} 位：进得来的人能看到整块看板')
            salt = secrets.token_hex(16)
            # A new secret logs every phone out, so a changed password takes effect everywhere at once.
            fresh.update(salt=salt, password=scramble(password, salt), secret=secrets.token_hex(32))

        with storage.locked(self.root):
            value = {**self.settings(), **fresh}
            if 'on' in payload:
                value['on'] = payload['on']
                if not payload['on']:
                    value.update(drive=False, secret=secrets.token_hex(32))
            if 'drive' in payload:
                value['drive'] = payload['drive']
            if value.get('on') and not all(value.get(key) for key in ('host', 'salt', 'password', 'secret')):
                raise ValueError('先填网址和密码，再打开')
            if value.get('drive') and not value.get('on'):
                raise ValueError('先打开手机入口')
            self._save(value)
        return self.view()

    def _save(self, value):
        """Written straight over the old file: replaced passwords leave no copy in the history folder."""
        path = storage.relative_file(self.root, FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = path.with_name(f'{path.name}.{secrets.token_hex(8)}.tmp')
        with os.fdopen(os.open(fresh, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=1)
        storage.replace_with_retry(fresh, path)

    # ---- Logging in -----------------------------------------------------------
    def sign(self, secret, until):
        return hmac.new(bytes.fromhex(secret), str(until).encode(), hashlib.sha256).hexdigest()

    def login(self, password):
        """The cookie to set, or None. Wrong guesses wait longer and longer; phones already in stay in."""
        with self.lock:
            wait = self.until - time.monotonic()
            if wait > 0:
                raise PermissionError(f'试错太多次，{round(wait) + 1} 秒后再试')
            kept = self.settings()
            right = isinstance(password, str) and len(password) <= 200 and hmac.compare_digest(
                scramble(password, kept['salt']), kept['password'])
            if not right:
                self.misses += 1
                if self.misses >= FREE_TRIES:
                    self.until = time.monotonic() + min(LONGEST_WAIT, FIRST_WAIT * 2 ** (self.misses - FREE_TRIES))
                logger.warning('Wrong password from a phone (%d in a row)', self.misses)
                return None
            self.misses, self.until = 0, 0.0
        until = int(time.time()) + KEEP_DAYS * 86400
        return self.cookie(f"{until}.{self.sign(kept['secret'], until)}", KEEP_DAYS * 86400)

    @staticmethod
    def cookie(value, seconds):
        return f'{COOKIE}={value}; Max-Age={seconds}; Path=/; Secure; HttpOnly; SameSite=Strict'

    def known(self, header):
        """Whether this request carries a cookie this board signed and that has not run out."""
        value = next((part.split('=', 1)[1] for part in (header or '').split(';')
                      if part.strip().startswith(COOKIE + '=')), '')
        until, _, signature = value.strip().partition('.')
        secret = self.settings().get('secret')
        return bool(secret and until.isascii() and until.isdigit() and len(until) < 13 and int(until) > time.time()
                    and hmac.compare_digest(signature.encode(), self.sign(secret, until).encode()))

    # ---- At the door ----------------------------------------------------------
    def admit(self, handler, route, login_page):
        """'computer' or 'phone', or None after this request has been answered here."""
        authority = handler.headers.get('Host', '')
        try:
            host = urlsplit('http://' + authority).hostname
        except ValueError:
            host = None
        through = carried(handler.headers)
        if not ipaddress.ip_address(handler.client_address[0]).is_loopback:
            handler.reject('Use the local board address')
            return None
        if host in COMPUTER and not through:
            if handler.command == 'POST' and handler.headers.get('Origin') != 'http://' + authority:
                handler.reject('Use the board page to send requests')
                return None
            return 'computer'
        if not self.on or host != self.settings()['host']:
            handler.reject('Use the direct board address')
            return None
        if handler.command == 'POST' and handler.headers.get('Origin') != 'https://' + authority:
            handler.reject('Use the board page to send requests')
            return None
        if route == '/api/login' and handler.command == 'POST':
            self._answer_login(handler)
            return None
        if route in OPEN and handler.command != 'POST':
            return 'phone'
        if not self.known(handler.headers.get('Cookie')):
            if handler.command == 'POST' or route.startswith('/api/'):
                handler.respond(401, dict(error='先登录'))
            elif route in {'/', '/index.html', '/login'}:
                handler.respond(200, login_page.read_text(encoding='utf-8'), 'text/html; charset=utf-8')
            else:
                handler.respond(404, dict(error='先登录'))
            return None
        if route == '/api/logout' and handler.command == 'POST':
            handler.body(100)
            handler.respond(200, dict(ok=True), headers=[('Set-Cookie', self.cookie('', 0))])
            return None
        if route.startswith(HIDDEN) and route != '/api/permission/decide':
            handler.reject('在看板所在的电脑上用')
            return None
        if handler.command == 'POST' and route not in WRITES:
            if route not in DRIVES:
                handler.reject('在看板所在的电脑上改')
                return None
            if not self.drive:
                handler.reject('手机上还没打开“也能让助手动手”，在电脑上的设置里打开')
                return None
        return 'phone'

    def _answer_login(self, handler):
        payload = handler.body(1000)
        try:
            cookie = self.login(payload.get('password'))
        except PermissionError as error:
            handler.respond(429, dict(error=str(error)))
            return
        if cookie is None:
            handler.respond(403, dict(error='密码不对'))
            return
        handler.respond(200, json.dumps(dict(ok=True)), headers=[('Set-Cookie', cookie)])
