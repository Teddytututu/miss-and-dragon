"""The board's own records pass without a question; everything that could be more than that is still asked about."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from board import bookkeeping
from board.live_agents import GPT, Claude, Gemini, describe, whole

PYTHON, AGENT, DATA = Path(sys.executable).as_posix(), bookkeeping.AGENT.as_posix(), Path(tempfile.gettempdir(), 'my board').as_posix()
OWN = f'"{PYTHON}" "{AGENT}" --as GPT --data-dir "{DATA}" '


class Records(unittest.TestCase):
    def passes(self, line, role='GPT', posix=False):
        return bookkeeping.harmless(line, role, Path(DATA), posix)

    def test_one_plain_record_passes(self):
        for tail in ('task new T1 --title "Cut 1,200 meows (batch 9)" --owner GPT', 'commands', "todo add --what 'Look at the drawing' --when tonight",
                     'counter cut 860 1200', 'decision add "先补录音，还是先改方法？" --option 先补录音 --option 先改方法 --why "换一只猫只剩 51%"',
                     'rule add "Say the sample size; always"', 'about --question "What does a meow mean?" --deliverable "One page"'):
            self.assertTrue(self.passes(OWN + tail), tail)
            self.assertTrue(self.passes('& ' + OWN + tail), 'PowerShell needs the leading sign')
            self.assertTrue(self.passes(OWN + tail, posix=True), tail)
            single = '& ' + OWN.replace('"', "'") + tail.replace('"', "'")
            if tail.count("'") == 0:
                self.assertTrue(self.passes(single), 'Codex quotes everything with single marks')
            self.assertTrue(self.passes('[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; & ' + OWN + tail), 'as Antigravity writes it')

    def test_anything_more_is_asked_about(self):
        for line in ('', None, 'del notes.txt', OWN + 'commands; del notes.txt', OWN + 'commands && del notes.txt', OWN + 'commands | more',
                     OWN + 'commands > out.txt', OWN + 'commands\ndel notes.txt', OWN + 'task new T1 --title "$(del notes.txt)"',
                     OWN + 'task new T1 --title "`whoami`"', OWN + 'task new T1 --title $HOME', OWN + 'task new T1 --title "open',
                     OWN + "task new T1 --title 'a & del notes.txt'", OWN + 'task new T1 --title "a\\"; del notes.txt; echo \\""',
                     OWN + 'say hello', OWN + 'dm --reply hello', OWN + 'integrate run', OWN + 'packet x', OWN + 'checks run', OWN + '--help', OWN,
                     f'"{PYTHON}" -c "import os"', f'"{PYTHON}" "{AGENT}"', OWN.replace('agent.py', 'other.py') + 'commands',
                     OWN.replace(PYTHON, 'python') + 'commands', '[Console]::Title = [System.Text.Encoding]::UTF8; & ' + OWN + 'commands',
                     '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; del notes.txt; & ' + OWN + 'commands',
                     '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; & ' + OWN + 'commands; del notes.txt'):
            self.assertFalse(self.passes(line), line)
            self.assertFalse(self.passes(line, posix=True), line)

    def test_only_the_own_name_and_this_board(self):
        self.assertFalse(self.passes(OWN + 'commands', role='Claude'))
        self.assertFalse(self.passes(OWN.replace('my board', 'another board') + 'commands'))
        self.assertFalse(self.passes(f'"{PYTHON}" "{AGENT}" --as GPT commands'), 'without a folder it would write somewhere else')
        self.assertFalse(self.passes(f'"{PYTHON}" "{AGENT}" --data-dir "{DATA}" commands'))
        for tail in ('commands --as Claude', 'commands --as=Claude', 'commands --a Claude', 'commands --data D:/other', 'commands --data-dir D:/other'):
            self.assertFalse(self.passes(OWN + tail), tail)
        self.assertTrue(self.passes(f'"{PYTHON}" "{AGENT}" commands --as GPT --data-dir "{DATA}"'))

    def test_curly_quotes_end_a_string_in_powershell(self):
        line = OWN + 'task new T1 --title "He said “; del notes.txt; ”"'
        self.assertFalse(self.passes(line))
        self.assertTrue(self.passes(line, posix=True))

    def test_nothing_passes_once_the_code_has_changed(self):
        with patch.object(bookkeeping, 'STARTED', {**bookkeeping.STARTED, 'scripts/json.py': (1, 1)}):
            self.assertFalse(self.passes(OWN + 'commands'))

    def test_a_step_shows_the_record_and_not_the_two_paths(self):
        self.assertEqual(describe(dict(command=OWN + 'task new T1 --title "A cat"')), 'agent.py task new T1 --title "A cat"')
        self.assertEqual(describe(dict(CommandLine='& ' + OWN + 'commands')), 'agent.py commands')
        self.assertEqual(describe(dict(command='python scripts/train.py --as big')), 'python scripts/train.py --as big')
        single = "& " + OWN.replace('"', "'")
        self.assertEqual(describe(dict(command=f"Get-Date; {single}plan 2026-01-05 --what 'Record the cat'; Get-Location")),
                         "Get-Date; agent.py plan 2026-01-05 --what 'Record the cat'; Get-Location")
        long = OWN + 'commands; del notes.txt'
        self.assertEqual(whole(dict(command=long)), long, 'the owner reads the full command before saying yes')


class Requests(unittest.TestCase):
    """Where each command line keeps the exact command it wants to run."""

    def test_claude(self):
        ask = dict(request=dict(tool_name='Bash', input=dict(command='ls')))
        self.assertEqual(Claude.line(ask), ('ls', True))
        self.assertEqual(Claude.line(dict(request=dict(tool_name='PowerShell', input=dict(command='ls')))), ('ls', False))
        self.assertFalse(Claude.line(dict(request=dict(tool_name='Write', input=dict(command='ls'))))[0])

    def test_gemini(self):
        self.assertEqual(Gemini.line(dict(params=dict(toolCall=dict(rawInput=dict(CommandLine='echo hi')))))[0], 'echo hi')
        self.assertIsNone(Gemini.line(dict(params={}))[0])

    def test_gpt_needs_one_command_that_is_the_whole_script(self):
        def said(command, *parts, method='item/commandExecution/requestApproval'):
            return GPT.line(dict(method=method, params=dict(command=command, commandActions=[dict(type='unknown', command=p) for p in parts])))[0]
        shell = '"C:\\Windows\\powershell.exe" -Command '
        self.assertEqual(said(shell + "'echo hi'", 'echo hi'), 'echo hi')
        self.assertEqual(said("/bin/bash -lc 'echo hi'", 'echo hi'), 'echo hi')
        self.assertFalse(said(shell + "'echo hi; del x'", 'echo hi'))
        self.assertFalse(said(shell + "'echo hi'", 'echo hi', 'del x'))
        self.assertFalse(said(shell + "'echo hi'"))
        self.assertFalse(said(shell + "'echo hi'", 'echo hi', method='item/fileChange/requestApproval'))
        inner = "& 'C:/py/python.exe' 'x.py' --as GPT"                          # With single marks inside, the whole is in double ones.
        self.assertEqual(said(shell + f'"{inner}"', inner), inner)
        self.assertEqual(said(shell + r'''"type 'C:\\a' \"b\""''', r'''type 'C:\a' "b"'''), r'''type 'C:\a' "b"''')
        self.assertFalse(said(shell + f'"{inner}; del x"', inner))
        self.assertFalse(said('"C:\\Windows\\powershell.exe" -File other.ps1 -Command "a"', 'a'))
        self.assertEqual(GPT(None, '.').plain(shell + f'"{inner}"'), inner)
        self.assertEqual(GPT(None, '.').plain("/bin/bash -lc 'echo hi'"), 'echo hi')


if __name__ == '__main__':
    unittest.main()
