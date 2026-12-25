"""Bounded immutable media bytes, invalidated by the actual file identity.

Only reusable GET assets use this cache. Board data, credentials and user
documents still follow their existing fresh-read and permission checks.
"""
from collections import OrderedDict
from pathlib import Path
import hashlib
import os
import re
import threading

LINK = re.compile(r'((?:src|href)="|url\()/((?:(?:sticker|room-art|margin-img)/)?[\w.-]+)(?=["\)])')


def signature(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns)


def _fd_signature(value):
    # On Windows, Path.stat().st_ctime_ns is creation time while os.fstat().st_ctime_ns
    # is metadata change time; match the four cross-API identity fields on open fds.
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)


class FileCache:
    def __init__(self, max_bytes=16 * 1024 * 1024, max_entries=128,
                 max_file_bytes=2 * 1024 * 1024):
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.max_file_bytes = max_file_bytes
        self._entries = OrderedDict()
        self._bytes = 0
        self._lock = threading.RLock()

    def _forget(self, key):
        old = self._entries.pop(key, None)
        if old is not None:
            self._bytes -= len(old[1])

    def read(self, path):
        path = Path(path)
        key = os.path.abspath(path)
        # A cache hit still checks existence and nanosecond metadata. In-place
        # same-size edits and atomic replacements must both invalidate it.
        stamp = signature(path.stat())
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None and cached[0] == stamp:
                self._entries.move_to_end(key)
                return cached[1:]
            self._forget(key)
        for _ in range(3):
            with path.open('rb') as stream:
                before = _fd_signature(os.fstat(stream.fileno()))
                raw = stream.read()
                after_fd = os.fstat(stream.fileno())
                after = _fd_signature(after_fd)
            path_after = path.stat()
            stamp = signature(path_after)
            # An open descriptor can outlive a rename. Never publish old bytes
            # under the replacement's new signature, or a torn in-place edit.
            if before == after == _fd_signature(path_after):
                break
        else:
            raise OSError('Asset is being updated; retry shortly')
        etag = '"' + hashlib.sha256(raw).hexdigest() + '"'
        if len(raw) <= min(self.max_file_bytes, self.max_bytes):
            with self._lock:
                self._forget(key)
                self._entries[key] = (stamp, raw, etag)
                self._bytes += len(raw)
                while self._bytes > self.max_bytes or len(self._entries) > self.max_entries:
                    self._forget(next(iter(self._entries)))
        return raw, etag


class Addresses:
    """Gives every script, style sheet, font and picture an address that changes with the file.

    /board.css?v=1f3c9a… can stay in a browser for a year: the page itself is always
    fetched fresh, and an edited file simply has another address. A style sheet is
    hashed after its own links are named, so a new picture renews its address too.
    """
    def __init__(self, cache, find):
        self.cache, self.find = cache, find      # find('/board.css') gives the file, or None when it is not ours
        self._named = {}

    def name(self, text, used=None):
        def one(link):
            path = self.find('/' + link[2])
            if path and path.suffix == '.html':
                return link[0]                   # Pages link to each other and are always asked for afresh.
            try:
                etag = self.read(path)[1] if path else None
            except OSError:
                etag = None                      # A missing file stays one broken link, never a broken page.
            if not etag:
                return link[0]
            if used is not None:
                used[path] = etag
            return f'{link[1]}/{link[2]}?v={etag[1:13]}'
        return LINK.sub(one, text)

    def _same(self, file, tag):
        try:
            return self.read(file)[1] == tag
        except OSError:
            return False

    def read(self, path):
        raw, etag = self.cache.read(path)
        if path.suffix not in {'.css', '.html'}:
            return raw, etag
        kept = self._named.get(path)
        if kept and kept[0] == etag and all(self._same(*row) for row in kept[1].items()):
            return kept[2]
        used = {}
        named = self.name(raw.decode('utf-8'), used).encode()
        result = named, '"' + hashlib.sha256(named).hexdigest() + '"'
        self._named[path] = etag, used, result
        return result
