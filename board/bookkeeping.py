"""Which command lines in the room are only the board's own records.

An assistant registers tasks, moves sticky notes and keeps rules with scripts/agent.py. Asking the owner about each
of these would bury the questions that matter, so one plain call of that script, in the assistant's own name and on
this board's data, goes through. Everything else is asked about as usual: a second command, a redirect, another name,
another folder, anything two shells could read differently, and every call once the board's own code has changed.
"""
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / 'scripts/agent.py'
# Records only. Whatever starts other programs, speaks in the room or opens a private chat is not in this list.
RECORDS = frozenset('about answer ask check commands counter decide decision events file finding info mood note plan '
                    'progress react react-owed retitle rule status task todo tree veto'.split())
# One word of a command; a line break ends the match. Inside single quotes the signs cmd.exe would act on are left out.
WORD = re.compile(r'''[ \t]*(?:"((?:[^"`$\\\r\n]|\\(?=[\w. ]))*)"|'([^'"&|<>^\r\n]*)\''''
                  r'''|([^\s"'`$\\;|&<>(){}\[\]*?#!~%^]+))(?=[ \t]|\Z)''')
# The interpreter, the script, whose call it is and on which data: long paths that say nothing to the owner.
PLACE = r'''(?:"[^"]*"|'[^']*'|[^\s"';]+)'''
SCRIPT = r'''(?:"[^"]*[\\/]scripts[\\/]agent\.py"|'[^']*[\\/]scripts[\\/]agent\.py'|[^\s"';]*[\\/]scripts[\\/]agent\.py)'''
OWN = re.compile(rf'(?:&\s+)?{PLACE}\s+{SCRIPT}(?:\s+--(?:as|data-dir)\s+{PLACE})*')
# What PowerShell is often told first, so that other alphabets come out right. It changes nothing else.
LETTERS = re.compile(r'\s*\[Console\]::OutputEncoding\s*=\s*\[(?:System\.)?Text\.Encoding\]::UTF8\s*;', re.I)


def code():
    """Every file that script could load from this folder, with its size and time."""
    places = [ROOT, ROOT / 'scripts', *(p for p in map(Path, sys.path) if p.is_absolute() and p != ROOT and p.is_relative_to(ROOT))]
    files = {*(ROOT / 'board').rglob('*.py'), *(p for place in places for shape in ('*.py', '*/__init__.py', '*.pth') for p in place.glob(shape))}
    return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in files}


STARTED = code()


def words(line, posix):
    """The words of one plain command, or nothing when a shell could see more in it."""
    if not posix:
        if re.search('[\u2018-\u201f]', line):        # PowerShell takes curly quotes for quotes.
            return []
        hit = LETTERS.match(line)
        line = line[hit.end():] if hit else line
    line = re.sub(r"""^\s*&\s+(?=["'])""", '', line).strip()
    found, at = [], 0
    while at < len(line):
        hit = WORD.match(line, at)
        if not hit:
            return []
        found.append(next(part for part in hit.groups() if part is not None))
        at = hit.end()
    return found


def same(said, path):
    return os.path.normcase(os.path.normpath(said)) == os.path.normcase(os.path.normpath(str(path)))


def harmless(line, role, data, posix=os.name != 'nt'):
    said = words(line or '', posix)
    if len(said) < 3 or not same(said[0], sys.executable) or not same(said[1], AGENT):
        return False
    rest, named, placed, command = iter(said[2:]), False, False, None
    for word in rest:
        if word == '--as':
            if next(rest, '') != role:
                return False
            named = True
        elif word == '--data-dir':
            if not same(next(rest, ''), data):
                return False
            placed = True
        elif word.startswith('--') and any(option.startswith(word.split('=')[0]) for option in ('--as', '--data-dir')):
            return False                                        # A shortened spelling could still point elsewhere.
        elif command is None:
            command = word
    return named and placed and command in RECORDS and code() == STARTED


def tidy(line):
    """A command on one line. The board's own records leave out the long paths in front."""
    return OWN.sub('agent.py', ' '.join(line.split()))
