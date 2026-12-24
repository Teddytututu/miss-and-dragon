"""What the owner corrected once, kept as a rule; a mistake that comes back becomes a check.

A rule is one sentence that every assistant reads when it starts. When the same
mistake happens again the lead turns the rule into a check: a pattern that the
program tests against whatever an assistant is about to post. A post that hits
one is held back, so the mistake stops at the door from then on.
"""
from datetime import datetime
import re

from . import storage

FILE = 'attachments/house-rules.json'
SHOWN = 40          # Rules read out to an assistant; the newest matter most.
LONGEST = 300


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def rows(root):
    return storage.read(storage.relative_file(root, FILE), {}).get('rules', [])


def _change(root, transform):
    """Every write goes through one locked read, change and save."""
    result = {}

    def apply(value):
        result['row'] = transform(value.setdefault('rules', []))
    storage.update_json(root, FILE, apply)
    return result['row']


def _find(rules, identifier):
    row = next((r for r in rules if r['id'] == identifier), None)
    if row is None:
        raise ValueError('没有这条规矩')
    return row


def add(root, who, text, quote=''):
    """Keep one correction. quote is the owner's own wording, so a later reader can check the meaning."""
    text, quote = ' '.join(str(text or '').split()), ' '.join(str(quote or '').split())
    if not 2 <= len(text) <= LONGEST or len(quote) > LONGEST:
        raise ValueError('一条规矩写 2 到 300 个字')

    def transform(rules):
        same = next((r for r in rules if r['text'] == text), None)
        if same:
            return same
        number = max((int(r['id'][1:]) for r in rules), default=0) + 1
        row = dict(id=f'R{number:02d}', text=text, quote=quote, by=who, created_at=stamp(), again=[], check=None, held=0)
        rules.append(row)
        return row
    return _change(root, transform)


def again(root, identifier, note=''):
    """The same mistake came back."""
    def transform(rules):
        row = _find(rules, identifier)
        row['again'] = [*row.get('again', []), dict(at=stamp(), note=' '.join(str(note or '').split())[:LONGEST])]
        return row
    return _change(root, transform)


def guard(root, identifier, pattern):
    """Turn a rule into a check: a post containing this pattern is held back."""
    pattern = str(pattern or '').strip()
    if not pattern or len(pattern) > LONGEST:
        raise ValueError('写一个要拦下来的词或正则')
    try:
        compiled = re.compile(pattern, re.I)
    except re.error as error:
        raise ValueError(f'这个正则读不懂：{error}') from None
    if compiled.search(''):
        raise ValueError('这个正则什么都会拦，收窄一点')

    def transform(rules):
        row = _find(rules, identifier)
        row['check'] = pattern
        return row
    return _change(root, transform)


def drop(root, identifier):
    def transform(rules):
        row = _find(rules, identifier)
        rules.remove(row)
        return row
    return _change(root, transform)


def broken(root, text, count=False):
    """Rules this text would break. count notes that a post was held back because of them."""
    hits = [r for r in rows(root) if r.get('check') and re.search(r['check'], text or '', re.I)]
    if hits and count:
        names = {r['id'] for r in hits}
        _change(root, lambda rules: [r.update(held=r.get('held', 0) + 1) for r in rules if r['id'] in names])
    return hits


def explain(hits):
    return '；'.join(f"{r['id']}：{r['text']}" for r in hits)


def owed(root):
    """Rules whose mistake came back and that still have no check: the lead's next job."""
    return [r for r in rows(root) if r.get('again') and not r.get('check')]


def prompt(root):
    kept = rows(root)[-SHOWN:]
    if not kept:
        return ''
    return '用户定过的规矩，每条都要守：\n' + '\n'.join(
        f"- {r['id']} {r['text']}" + (f"（用户原话：{r['quote']}）" if r.get('quote') else '') for r in kept)
