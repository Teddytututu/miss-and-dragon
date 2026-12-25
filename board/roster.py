"""Which assistants are on a board, and which one leads.

Any one of the three is enough. The owner picks them in the settings (`assistants` in project.json); a board where
nobody picked has every assistant whose command line is installed, and all three when none is.

The lead answers messages addressed to nobody, registers tasks, reviews what comes back, puts decisions in front of
the owner and keeps the conclusions. It is the first of LEADS that is on the board and installed. The sample and a
scratch board count as a computer with none installed, so a test never depends on where it runs.
"""
from concurrent.futures import ThreadPoolExecutor
import functools
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

from . import storage

COMMANDS = dict(Claude='claude', GPT='codex', Gemini='agy')
LEADS = tuple(COMMANDS)
SIGN_IN = dict(Claude='claude auth login', GPT='codex login', Gemini='agy login')
SIGNED_IN = dict(Claude=['auth', 'status'], GPT=['login', 'status'], Gemini=['login', '--status'])
NOBODY = re.compile(rb'not (?:signed|logged) in|"loggedIn": *false', re.I)
USUAL = '~/.local/bin', '~/.gemini/bin', '~/AppData/Local/agy/bin', '/opt/homebrew/bin', '/usr/local/bin'    # where they install to
REAL = 'MISS_DRAGON_REAL_CLI'           # 0: never start a real assistant (the test suite). 1: even for a scratch board.


def scratch(*places):
    """True for a scratch board: its data or its working folder sits in the system's temporary folder or in work/."""
    bases = [Path(tempfile.gettempdir()).resolve(), Path(__file__).resolve().parents[1] / 'work']
    return any(Path(place).resolve().is_relative_to(base) for place in places for base in bases)


def look_only(root, *places):
    """True where no real assistant may start: the sample, whose project is made up, and a scratch board."""
    chosen = os.environ.get(REAL)
    sample = storage.read(Path(root) / 'project.json', {}).get('sample') is True
    return chosen == '0' or chosen != '1' and (sample or scratch(root, *places))


def path_now():
    """The PATH a new terminal would get. The board keeps the one from its own start, which misses later installs."""
    said = []
    if os.name == 'nt':
        import winreg
        for part, key in ((winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
                          (winreg.HKEY_CURRENT_USER, 'Environment')):
            try:
                with winreg.OpenKey(part, key) as opened:
                    said += os.path.expandvars(winreg.QueryValueEx(opened, 'Path')[0]).split(os.pathsep)
            except OSError:
                pass
    return said


def reach():
    """Everywhere a command line may be, as one PATH: this program's own first."""
    places = [*os.environ.get('PATH', '').split(os.pathsep), *path_now(), *map(os.path.expanduser, USUAL)]
    return os.pathsep.join(dict.fromkeys(place for place in places if place))


def where(command):
    """The program behind a command line, or None. Kept for ten seconds: often two of the three are absent."""
    return _where(command, os.environ.get('PATH'), shutil.which, int(time.monotonic() / 10))


@functools.lru_cache(maxsize=16)
def _where(command, path, look, moment):
    return look(command) or look(command, path=reach())


def installed(root, *places):
    """The assistants whose command line can be started for the board in this folder."""
    return [] if look_only(root, *places) else [role for role in LEADS if where(COMMANDS[role])]


def signed_out(roles):
    """Those of them whose command line says that nobody is signed in. What else it prints, perhaps an address, is thrown away."""
    def says_no(role):
        try:
            said = subprocess.run([where(COMMANDS[role]), *SIGNED_IN[role]], timeout=40, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        except (OSError, subprocess.SubprocessError):
            return False                    # No answer is no reason to send the owner to a sign-in page.
        return said.returncode != 0 and bool(NOBODY.search(said.stdout))
    with ThreadPoolExecutor(len(LEADS)) as pool:
        out = [role for role, no in zip(roles, pool.map(says_no, roles)) if no]
    return [role for role in out if says_no(role)]      # A busy moment can look like it, so a no is asked twice.


def fenced():
    """True when this program may not use the network, so no assistant started from here could either.

    That is how the sandbox of an assistant looks from inside. The address belongs to nobody (RFC 5737) and nothing is sent."""
    with socket.socket() as probe:
        probe.settimeout(.5)
        try:
            probe.connect(('192.0.2.1', 443))
        except PermissionError:
            return True
        except OSError:
            pass
    return False


def picked(root):
    """Who the owner wants on this board; empty when that was left to the board."""
    kept = storage.read(Path(root) / 'project.json', {}).get('assistants')
    return [role for role in LEADS if role in kept] if isinstance(kept, list) else []


def pick(root, roles, able):
    """Keep the owner's choice. Exactly those who are installed anyway is no choice: whoever is installed later joins."""
    roles = [role for role in LEADS if role in roles]
    if not roles:
        raise ValueError('至少留一位')

    def keep(project):
        project.pop('assistants', None)
        if roles != able:
            project['assistants'] = roles
    storage.update_json(root, 'project.json', keep)


def order(chosen, able):
    """Everybody on the board: the lead, then the others who can work, then those who are not installed yet."""
    here = chosen or able or LEADS
    return sorted(here, key=lambda role: (role not in able, LEADS.index(role)))


def present(root):
    return order(picked(root), installed(root))


def working(root):
    """Those on the board who can be started, or everybody on it when none can. The lead comes first."""
    able = installed(root)
    here = order(picked(root), able)
    return [role for role in here if role in able] or here


def lead(root):
    return working(root)[0]


def hand(root):
    """Who carries out what the lead registers: GPT when it is here and not the lead, else the last one here."""
    here = working(root)
    return 'GPT' if 'GPT' in here[1:] else here[-1]


def alone(root):
    """True when one assistant does everything here: nobody else can review its work."""
    return len(working(root)) == 1
