"""The newest reports for the top of the board: title, day, first sentence and a guess at the reading time."""
from functools import lru_cache
from html import unescape
from pathlib import Path
import re
import time

SHOWN = 6           # Rows sent to the page; the first three carry a sentence.
ASIDE = re.compile(r'<(script|style|svg|head|header|nav)\b.*?</\1\s*>', re.S | re.I)
PARAGRAPH = re.compile(r'<p(?:\s[^>]*)?>(.*?)</p>', re.S | re.I)
LABEL = re.compile(r'^(?:结论|一句话|摘要|Conclusion|Summary)\s*[:：]\s*', re.I)
CJK = re.compile(r'[\u3400-\u9fff]')


def plain(markup):
    return ' '.join(unescape(re.sub(r'<[^>]+>', '', markup)).split())


@lru_cache(maxsize=64)
def _read(path, modified, size):
    text = ASIDE.sub('', Path(path).read_text(encoding='utf-8', errors='replace'))
    first = next((p for p in map(plain, PARAGRAPH.findall(text)) if len(p) >= 20), '')
    words = plain(text)
    characters = len(CJK.findall(words))
    minutes = max(1, round(characters / 500 + (len(words) - characters) / 1200))
    return dict(gist=LABEL.sub('', first)[:160], minutes=minutes)


def digest(path):
    """The first real sentence of a page and how long it takes to read. Other formats give nothing."""
    if path is None or path.suffix.lower() not in {'.html', '.htm'}:
        return {}
    try:
        kept = path.stat()
        return dict(_read(str(path), kept.st_mtime_ns, kept.st_size))
    except OSError:
        return {}


def newest(root, links):
    """Give every listed file the day it was saved and return the first few reports, in the project's own order."""
    out = []
    for place, link in enumerate(links):
        value = link.get('path')
        if link.get('archived') or not isinstance(value, str) or not value or value == '/help':
            continue
        outside, path = bool(re.match(r'https?://', value, re.I)), None
        if not outside:
            try:
                path = (Path(root) / value).resolve()
                link['made'] = time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))
            except (OSError, ValueError):
                path = None
        if link.get('under') or len(out) >= SHOWN:
            continue
        row = dict(title=link.get('title') or Path(value).name, path=value, cat=link.get('cat'), i=place, available=outside or path is not None)
        for name in ('made', 'reader_url'):
            if link.get(name):
                row[name] = link[name]
        if len(out) < 3:
            row.update(digest(path))
        out.append(row)
    return out
