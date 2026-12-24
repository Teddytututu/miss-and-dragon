"""The page's side of the assistants in the room: what they are doing, the buttons, and phone access.

Three places can ask for something here, from trusted to careful:

* the board's own computer may do everything;
* a phone with the second switch on may send messages, stop, allow a step and pick a model;
* a phone without it only sees that the assistants are not available from there.

How often they ask, which folder they work in, whether they go on by themselves and the phone switches change on
the computer only.
"""
import json
import time

from . import live_agents

WAIT = 20                  # Longest a phone's request waits for news.
QUIET = 15                 # A sign of life for the page when nothing changes.
BETWEEN = .07              # Rest between two updates while an answer is being written.


def pack(value):
    return json.dumps(value, ensure_ascii=False).encode()


def state(hub, access):
    """What the assistants are doing, plus whether a phone may start them."""
    return hub.snapshot() | dict(remote=access.drive)


def allowed(handler, hub, access):
    return hub is not None and (handler.local or access.drive)


def stream(handler, hub, access):
    """One open response for the page on this computer: every change sends the whole state once."""
    handler.close_connection = True
    handler.send_response(200)
    for key, value in (('Content-Type', 'text/event-stream; charset=utf-8'), ('Cache-Control', 'no-store, private'),
                       ('X-Content-Type-Options', 'nosniff')):
        handler.send_header(key, value)
    handler.end_headers()
    news = hub.snapshot()
    revision = news['revision']
    try:
        while True:
            handler.wfile.write(b'data: ' + pack(news | dict(remote=access.drive)) + b'\n\n' if news else b':\n\n')
            handler.wfile.flush()
            time.sleep(BETWEEN)
            news = hub.wait(revision, QUIET)
            if news:
                revision = news['revision']
    except OSError:
        return             # The page was closed or put in the background.


def change(handler, hub, access, payload):
    """One button. Returns the answer for the page."""
    action = payload.get('action')
    if action in {'permission', 'workspace', 'night', 'team'}:
        if not handler.local:
            return 403, dict(error='这一项只能在看板所在的电脑上改')
        if action == 'permission':
            hub.set_permission(payload.get('level'))
        elif action == 'night':
            hub.set_night(payload.get('on') is True)
        elif action == 'team':
            hub.set_team(payload.get('roles'))
        else:
            hub.set_workspace(payload.get('folder'))
        return 200, dict(ok=True)
    if action == 'storm':
        hub.set_storm(payload.get('on') is True)
        return 200, dict(ok=True)
    if payload.get('role') not in live_agents.ROLES:
        raise ValueError('选一位助手')
    fields = {key: payload.get(key) for key in ('on', 'id', 'allow')}
    return 200, dict(ok=hub.act(payload['role'], action, alone=payload.get('alone') is True, **fields))


def dispatch(handler, hub, access, route, query):
    """Answers /api/live, /api/live/steps, /api/live/stream and /api/remote; False for any other address."""
    if route == '/api/remote':
        if not handler.local:                    # remote.py already refuses a phone here; this is the second lock.
            handler.reject('在看板所在的电脑上改')
        elif handler.command == 'POST':
            try:
                kept = access.configure(handler.body(2000))
            except ValueError as error:
                handler.respond(400, dict(error=str(error)))
                return True
            if hub is not None:
                hub.touch()
            handler.respond(200, kept)
        else:
            handler.respond(200, access.view())
        return True
    if route not in {'/api/live', '/api/live/steps', '/api/live/stream'}:
        return False
    if handler.command == 'POST':
        if route != '/api/live':
            handler.respond(405, dict(error='Use /api/live'))
        elif not allowed(handler, hub, access):
            handler.reject('在看板所在的电脑上用')
        else:
            payload = handler.body(5000)
            try:
                handler.respond(*change(handler, hub, access, payload))
            except ValueError as error:
                handler.respond(400, dict(error=str(error)))
        return True
    if route == '/api/live/steps':
        if hub is None:
            handler.respond(200, dict(steps=[]))
        elif 'uid' in query:
            handler.respond(200, hub.step((query.get('key') or [''])[0], query['uid'][0]))
        else:
            handler.respond(200, dict(steps=hub.steps((query.get('id') or [''])[0])))
        return True
    if not allowed(handler, hub, access):
        handler.respond(200, dict(allowed=False, local=handler.local))
        return True
    if route == '/api/live/stream':
        if handler.local:
            stream(handler, hub, access)
        else:
            handler.reject('在看板所在的电脑上用')
        return True
    since = (query.get('since') or [''])[0]
    news = hub.wait(int(since), WAIT) if since.isascii() and since.isdigit() and len(since) < 19 else hub.snapshot()
    if not allowed(handler, hub, access):        # The switch may have been turned off while this request waited.
        handler.respond(200, dict(allowed=False, local=handler.local))
        return True
    handler.respond(200, dict(allowed=True, local=handler.local, state=news and news | dict(remote=access.drive)))
    return True
