"""Monotonic SQLite-backed wake event journal with coalesced InvalidateSync and long-poll wakeup.

Pure Python 3.11+ stdlib. Bridges HTTP mutations, external CLI pokes, and raw disk writes
into one durable, idempotent event sequence without busy polling when idle.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.request
import uuid

VALID_ROLES = frozenset({"Claude", "Gemini", "GPT"})

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS wake_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wake_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    root_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    channel TEXT NOT NULL,
    author TEXT NOT NULL,
    targets_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    ingested_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS wake_cursors (
    consumer_key TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    session_tag TEXT NOT NULL,
    last_seq INTEGER NOT NULL,
    cutoff_ts TEXT,
    cutoff_high_seq INTEGER,
    updated_at REAL NOT NULL
);
"""

_VALID_SESSION_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_SAFE_CHAR_RE = re.compile(r"[^a-z0-9_-]+")
_HEADING_RE = re.compile(
    r"^###[ \t]+(\d{4}-\d{2}-\d{2})[ \t]+(\d{2}:\d{2})\b[^\n]*?·[ \t]*([^·\n]+?)[ \t]*→[ \t]*([^·\n]+?)[ \t]*·[ \t]*([^\n]+)$",
    re.M,
)
_DATED_MD_RE = re.compile(r"^20\d{2}-\d{2}-\d{2}\.md$")


class JournalMismatchError(ValueError):
    """Raised when an operation targets a replaced or different journal instance."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect blocked", headers, fp)


LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def validate_role(role: str) -> str:
    if role not in VALID_ROLES:
        raise ValueError(f"invalid agent role: {role!r}")
    return role


def safe_session_tag(session: Optional[str]) -> str:
    raw = str(session or "").strip()
    if not raw:
        return ""
    lowered = raw.lower()
    if _VALID_SESSION_RE.fullmatch(lowered) and lowered == raw:
        return lowered
    stem = _SAFE_CHAR_RE.sub("-", lowered).strip("-_")[:18] or "s"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]
    return f"{stem}-{digest}"


def _parse_ts(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.astimezone()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _clean_text(value: Any) -> str:
    return str(value or "").encode("utf-8", "replace").decode("utf-8")


def _clean_obj(value: Any) -> Any:
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, list):
        return [_clean_obj(x) for x in value]
    if isinstance(value, dict):
        return {_clean_text(k): _clean_obj(v) for k, v in value.items()}
    return value


def _stat_sig(paths: Iterable[Path]) -> str:
    rows: List[List[Any]] = []
    for p in sorted({Path(x) for x in paths}, key=lambda x: str(x)):
        try:
            st = p.stat()
            rows.append([str(p), st.st_mtime_ns, st.st_size])
        except OSError:
            rows.append([str(p), -1, -1])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


@contextmanager
def open_db(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
    finally:
        conn.close()


@contextmanager
def write_tx(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _loopback_post(port: int, path: str, payload: Mapping[str, Any], timeout: float = 0.08) -> Tuple[bool, int]:
    if not port or port <= 0 or port > 65535:
        return False, 0
    origin = f"http://127.0.0.1:{int(port)}"
    body = json.dumps(dict(payload), ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        origin + path,
        data=body,
        method="POST",
        headers={
            "Host": f"127.0.0.1:{int(port)}",
            "Origin": origin,
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        },
    )
    try:
        with LOOPBACK_OPENER.open(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300, resp.status
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        return False, code
    except (OSError, urllib.error.URLError, http.client.HTTPException, ValueError):
        return False, 0


def board_port(data_dir) -> int:
    """Where this project's board listens: BOARD_PORT, or the port it was started on last."""
    try:
        return int(os.environ.get("BOARD_PORT") or json.loads((Path(data_dir) / "service.json").read_text(encoding="utf-8"))["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return 8780


def poke_board(port: int, timeout: float = 0.08) -> bool:
    ok, _ = _loopback_post(port, "/api/room/poke", {}, timeout=timeout)
    return ok


def ack_board(
    port: int,
    role: str,
    session: str,
    seq: int,
    last_ts: Optional[str] = None,
    *,
    journal_id: str,
    timeout: float = 1.0,
) -> Tuple[bool, int]:
    if not journal_id:
        return False, 400
    payload: Dict[str, Any] = {
        "as": role,
        "session": session,
        "seq": int(seq),
        "journal_id": str(journal_id),
        "last_ts": last_ts or "",
    }
    return _loopback_post(port, "/api/room/ack", payload, timeout=timeout)


def _default_oss_paths(root: Path) -> Tuple[Path, Path]:
    watch_dir = Path(root) / "attachments" / "night-watch"
    return watch_dir / "native_wake.sqlite3", watch_dir


def _exchange_files(root: os.PathLike[str] | str) -> List[Path]:
    base = Path(root)
    files: List[Path] = []
    for folder in (base / "attachments" / "exchange", base / "exchange"):
        if folder.is_dir():
            dated = sorted(p for p in folder.glob("*.md") if _DATED_MD_RE.fullmatch(p.name))
            files.extend(dated[-3:])
    return files


def parse_exchange_notes(root: os.PathLike[str] | str) -> List[Dict[str, Any]]:
    from .wake_targets import ASSISTANTS

    events: List[Dict[str, Any]] = []
    seen_note: Dict[str, int] = {}
    for md in _exchange_files(root):
        text = md.read_text(encoding="utf-8-sig", errors="replace")
        matches = list(_HEADING_RE.finditer(text))
        for idx, m in enumerate(matches):
            day, hm, sender, recipient, title = (g.strip() for g in m.groups())
            if recipient not in ASSISTANTS or sender == recipient:
                continue
            try:
                at = datetime.fromisoformat(f"{day}T{hm}:00").astimezone() + timedelta(seconds=59)
            except ValueError:
                continue
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            base_id = hashlib.sha256(f"{day} {hm}|{sender}->{recipient}|{title}".encode("utf-8")).hexdigest()[:16]
            ord_idx = seen_note.get(base_id, 0)
            seen_note[base_id] = ord_idx + 1
            events.append({
                "source_key": f"note:{base_id}:{ord_idx}",
                "kind": "exchange",
                "channel": "exchange",
                "author": sender,
                "targets": [recipient],
                "created_at": at.isoformat(),
                "payload": {
                    "sender": sender,
                    "to": recipient,
                    "title": title,
                    "text": body,
                    "at": at.isoformat(),
                },
            })
    return events


def _default_oss_loaders(root: Path) -> Tuple[Callable[[], List[Path]], Callable[[], List[Dict[str, Any]]]]:
    from . import project
    from .message_controls import marker_path
    from .wake_targets import woken

    base = Path(root)
    alarm_path = base / "attachments" / "night-watch" / "alarms.jsonl"

    def watch_paths() -> List[Path]:
        ledgers = [project.ledger(base, c) for c in project.CHANNELS]
        return [*ledgers, marker_path(base), *_exchange_files(base), alarm_path]

    def load_events() -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        posts = list(project.all_posts(base))
        by_id = {str(p.get("id") or ""): p for p in posts if p.get("id")}
        for post in sorted(posts, key=lambda p: str(p.get("created_at") or "")):
            pid = str(post.get("id") or "")
            if not pid:
                continue
            author = str(post.get("author") or "")
            body = str(post.get("body") or "")
            if post.get("deleted"):
                events.append({
                    "source_key": f"msg:{pid}",
                    "kind": "message",
                    "channel": str(post.get("channel") or "main"),
                    "author": author,
                    "targets": [],
                    "created_at": str(post.get("created_at") or ""),
                    "payload": {"id": pid, "deleted": True},
                })
                continue
            parent = by_id.get(str(post.get("parent_id") or ""))
            parent_author = str(parent.get("author") or "") if isinstance(parent, dict) else None
            to_roles = sorted(woken(post, parent_author))
            events.append({
                "source_key": f"msg:{pid}",
                "kind": "message",
                "channel": str(post.get("channel") or "main"),
                "author": author,
                "targets": to_roles,
                "created_at": str(post.get("created_at") or datetime.now().astimezone().isoformat()),
                "payload": {
                    "id": pid,
                    "author": author,
                    "body": body,
                    "channel": str(post.get("channel") or "main"),
                    "parent_id": post.get("parent_id"),
                    "created_at": str(post.get("created_at") or ""),
                },
            })

        events.extend(parse_exchange_notes(base))

        if alarm_path.is_file():
            raw = alarm_path.read_text(encoding="utf-8-sig", errors="replace")
            seen_alarm: Dict[str, int] = {}
            for line in raw.split("\n")[:-1]:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                line_hash = hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]
                occ = seen_alarm.get(line_hash, 0)
                seen_alarm[line_hash] = occ + 1
                created = str(row.get("at") or row.get("ts") or datetime.now().astimezone().isoformat())
                events.append({
                    "source_key": f"alarm:{line_hash}:{occ}",
                    "kind": "alarm",
                    "channel": "alarm",
                    "author": "night-watch",
                    "targets": ["Claude"],
                    "created_at": created,
                    "payload": row,
                })
        return events

    return watch_paths, load_events


class WakeBus:
    """Coalesced InvalidateSync + durable SQLite journal + in-process long-poll broker."""

    def __init__(
        self,
        root: os.PathLike[str] | str,
        *,
        db_path: Optional[Path] = None,
        cursor_dir: Optional[Path] = None,
        watch_paths: Optional[Callable[[], Sequence[Path]]] = None,
        load_events: Optional[Callable[[], Sequence[Mapping[str, Any]]]] = None,
        poll_slice: float = 0.5,
    ) -> None:
        self.root = Path(root)
        def_db, def_cdir = _default_oss_paths(self.root)
        self.db_path = Path(db_path) if db_path is not None else def_db
        self.cursor_dir = Path(cursor_dir) if cursor_dir is not None else def_cdir
        if watch_paths is None or load_events is None:
            def_watch, def_load = _default_oss_loaders(self.root)
            self._watch_paths = watch_paths or def_watch
            self._load_events = load_events or def_load
        else:
            self._watch_paths = watch_paths
            self._load_events = load_events
        self.poll_slice = max(0.05, float(poll_slice))

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._mirror_lock = threading.Lock()
        self._running = False
        self._dirty = False
        self._force_pending = False
        self._last_sig: Optional[str] = None
        self._cached_max_seq = 0
        self._gen = 0
        self.journal_id = self._ensure_schema()

    def _ensure_schema(self) -> str:
        with open_db(self.db_path) as conn:
            conn.executescript(_SCHEMA_SQL)
            with write_tx(conn):
                ev_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(wake_events)").fetchall()}
                if "root_key" not in ev_cols:
                    conn.execute("ALTER TABLE wake_events ADD COLUMN root_key TEXT NOT NULL DEFAULT ''")
                    conn.execute("UPDATE wake_events SET root_key = source_key WHERE root_key = ''")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_wake_events_root ON wake_events(root_key)")
                cur_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(wake_cursors)").fetchall()}
                if "cutoff_ts" not in cur_cols:
                    conn.execute("ALTER TABLE wake_cursors ADD COLUMN cutoff_ts TEXT")
                if "cutoff_high_seq" not in cur_cols:
                    conn.execute("ALTER TABLE wake_cursors ADD COLUMN cutoff_high_seq INTEGER")
                jid_row = conn.execute("SELECT value FROM wake_meta WHERE key = 'journal_id'").fetchone()
                if jid_row:
                    jid = str(jid_row["value"])
                else:
                    jid = uuid.uuid4().hex[:16]
                    conn.execute("INSERT INTO wake_meta(key, value) VALUES ('journal_id', ?)", (jid,))
                row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
                sig_row = conn.execute("SELECT value FROM wake_meta WHERE key = 'source_sig'").fetchone()
                with self._lock:
                    self._cached_max_seq = int(row["m"]) if row else 0
                    self._last_sig = str(sig_row["value"]) if sig_row else None
            return jid

    def _apply_snapshot_events(self, conn: sqlite3.Connection, loaded: Sequence[Mapping[str, Any]], now: float) -> None:
        deduped: Dict[str, Mapping[str, Any]] = {}
        for ev in loaded:
            try:
                rk = _clean_text(ev["source_key"])
            except (KeyError, TypeError, ValueError):
                continue
            deduped[rk] = ev

        existing_by_root: Dict[str, List[sqlite3.Row]] = {}
        for row in conn.execute("SELECT root_key, source_key, targets_json, payload_json FROM wake_events ORDER BY seq ASC").fetchall():
            existing_by_root.setdefault(str(row["root_key"]), []).append(row)

        for ev in deduped.values():
            try:
                root_key = _clean_text(ev["source_key"])
                new_targets = {_clean_text(t) for t in (ev.get("targets") or [])}
                p_json = json.dumps(_clean_obj(dict(ev.get("payload") or {})), ensure_ascii=False)
                created_at = _clean_text(ev.get("created_at") or datetime.now().astimezone().isoformat())
                kind = _clean_text(ev.get("kind") or "message")
                channel = _clean_text(ev.get("channel") or "main")
                author = _clean_text(ev.get("author") or "")
            except (KeyError, TypeError, ValueError):
                continue
            family = existing_by_root.get(root_key, [])
            if not family:
                if not new_targets:
                    continue
                conn.execute(
                    """
                    INSERT INTO wake_events
                        (source_key, root_key, kind, channel, author, targets_json, created_at, payload_json, ingested_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (root_key, root_key, kind, channel, author, json.dumps(sorted(new_targets), ensure_ascii=False), created_at, p_json, now),
                )
                continue

            active_union: set[str] = set()
            for row in family:
                try:
                    row_targets = set(json.loads(row["targets_json"]))
                except ValueError:
                    row_targets = set()
                kept = sorted(row_targets & new_targets)
                kept_json = json.dumps(kept, ensure_ascii=False)
                active_union.update(kept)
                if kept_json != str(row["targets_json"]) or p_json != str(row["payload_json"]):
                    conn.execute(
                        "UPDATE wake_events SET targets_json = ?, payload_json = ? WHERE source_key = ?",
                        (kept_json, p_json, str(row["source_key"])),
                    )
            added = sorted(new_targets - active_union)
            if added:
                rev_key = f"{root_key}:r{len(family)}"
                conn.execute(
                    """
                    INSERT INTO wake_events
                        (source_key, root_key, kind, channel, author, targets_json, created_at, payload_json, ingested_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (rev_key, root_key, kind, channel, author, json.dumps(added, ensure_ascii=False), created_at, p_json, now),
                )

    def _check_or_reload_journal_id(self, conn: sqlite3.Connection, expected: Optional[str] = None) -> str:
        jid_row = conn.execute("SELECT value FROM wake_meta WHERE key = 'journal_id'").fetchone()
        active_jid = str(jid_row["value"]) if jid_row else ""
        if expected is not None and active_jid != expected:
            raise JournalMismatchError(f"journal mismatch: expected {expected!r}, active {active_jid!r}")
        if active_jid and active_jid != self.journal_id:
            self.journal_id = active_jid
            with self._lock:
                self._cached_max_seq = 0
                self._last_sig = None
        return active_jid

    def _reconcile_once(self, *, force: bool = False) -> int:
        for _ in range(3):
            sig_before = _stat_sig(self._watch_paths())
            if not force:
                try:
                    with open_db(self.db_path) as conn:
                        self._check_or_reload_journal_id(conn)
                        meta_sig = conn.execute("SELECT value FROM wake_meta WHERE key = 'source_sig'").fetchone()
                        booted = conn.execute("SELECT value FROM wake_meta WHERE key = 'bootstrapped'").fetchone()
                        if booted and meta_sig and str(meta_sig["value"]) == sig_before:
                            row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
                            with self._lock:
                                self._last_sig = sig_before
                            return int(row["m"]) if row else 0
                except sqlite3.OperationalError:
                    self._ensure_schema()

            loaded = list(self._load_events())
            now = time.time()
            try:
                with open_db(self.db_path) as conn:
                    with write_tx(conn):
                        self._check_or_reload_journal_id(conn)
                        sig_now = _stat_sig(self._watch_paths())
                        if sig_now != sig_before:
                            continue
                        self._apply_snapshot_events(conn, loaded, now)
                        max_row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
                        max_seq = int(max_row["m"]) if max_row else 0
                        conn.execute("INSERT OR REPLACE INTO wake_meta(key, value) VALUES ('source_sig', ?)", (sig_now,))
                        if not conn.execute("SELECT 1 FROM wake_meta WHERE key = 'bootstrapped'").fetchone():
                            conn.execute("INSERT INTO wake_meta(key, value) VALUES ('bootstrapped', '1')")
            except sqlite3.OperationalError as exc:
                if "no such table" in str(exc).lower():
                    self.journal_id = self._ensure_schema()
                    continue
                raise
            with self._lock:
                self._last_sig = sig_now
            return max_seq
        raise OSError("source files kept changing during reconciliation")

    def invalidate(self, *, force: bool = False) -> int:
        with self._lock:
            self._dirty = True
            if force:
                self._force_pending = True
            target_gen = self._gen + (2 if self._running else 1)
            while self._running and self._gen < target_gen:
                self._cond.wait(timeout=1.0)
            if not self._dirty or self._gen >= target_gen:
                return self._cached_max_seq
            self._running = True

        finished = False
        run_force = False
        try:
            with self._lock:
                self._dirty = False
                run_force = self._force_pending
                self._force_pending = False
            max_seq = self._reconcile_once(force=run_force)
            with self._lock:
                self._cached_max_seq = max_seq
                self._gen += 1
                self._running = False
                finished = True
                self._cond.notify_all()
                return self._cached_max_seq
        finally:
            if not finished:
                with self._lock:
                    self._dirty = True
                    if run_force:
                        self._force_pending = True
                    self._running = False
                    self._cond.notify_all()

    def has_disk_changed(self) -> bool:
        sig = _stat_sig(self._watch_paths())
        with self._lock:
            return sig != self._last_sig

    def _legacy_cursor_path(self, role: str, session_tag: str) -> Path:
        suffix = f"-{session_tag}" if session_tag else ""
        return self.cursor_dir / f"room-wait-{role}{suffix}.json"

    def _publish_mirror_post_commit(self, role: str, session_tag: str) -> None:
        with self._mirror_lock:
            try:
                with open_db(self.db_path) as conn:
                    with write_tx(conn):
                        row = conn.execute(
                            "SELECT last_seq, cutoff_ts, cutoff_high_seq FROM wake_cursors WHERE consumer_key = ?",
                            (f"{role}:{session_tag}",),
                        ).fetchone()
                        if row is None:
                            return
                        committed = int(row["last_seq"])
                        active_cutoff = _parse_ts(row["cutoff_ts"]) if row["cutoff_ts"] else None
                        candidates: List[datetime] = [datetime.now().astimezone() - timedelta(seconds=60)]
                        if active_cutoff is not None:
                            candidates.append(active_cutoff)
                        pending_rows = conn.execute(
                            "SELECT targets_json, created_at FROM wake_events WHERE seq > ? ORDER BY seq ASC",
                            (committed,),
                        ).fetchall()
                        for pr in pending_rows:
                            try:
                                if role not in json.loads(pr["targets_json"]):
                                    continue
                            except ValueError:
                                continue
                            dt = _parse_ts(pr["created_at"])
                            if dt is not None:
                                candidates.append(dt - timedelta(microseconds=1))
                        ev_row = conn.execute("SELECT created_at FROM wake_events WHERE seq = ?", (committed,)).fetchone()
                        ev_dt = _parse_ts(ev_row["created_at"]) if (ev_row and ev_row["created_at"]) else None
                        if ev_dt is not None:
                            candidates.append(ev_dt)
                        mirror_ts = min(candidates).isoformat()
                        path = self._legacy_cursor_path(role, session_tag)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                        try:
                            tmp.write_text(json.dumps({"since": mirror_ts, "seq": committed}, ensure_ascii=False), encoding="utf-8")
                            os.replace(tmp, path)
                        finally:
                            if tmp.exists():
                                tmp.unlink(missing_ok=True)
            except (OSError, sqlite3.Error):
                pass

    @staticmethod
    def _decode_cursor_row(cur: sqlite3.Row) -> Tuple[int, Optional[datetime], Optional[int]]:
        last_seq = int(cur["last_seq"])
        c_dt = _parse_ts(cur["cutoff_ts"]) if cur["cutoff_ts"] else None
        c_hi = int(cur["cutoff_high_seq"]) if cur["cutoff_high_seq"] is not None else None
        if c_hi is not None and last_seq >= c_hi:
            c_dt, c_hi = None, None
        return last_seq, c_dt, c_hi

    def _resolve_baseline(
        self,
        conn: sqlite3.Connection,
        role: str,
        session_tag: str,
        *,
        since_seq: Optional[int],
        since_ts: Optional[str],
    ) -> Tuple[int, Optional[datetime], Optional[int], bool]:
        if since_seq is not None:
            return max(0, int(since_seq)), None, None, False
        explicit_dt = _parse_ts(since_ts)
        max_row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
        head_seq = int(max_row["m"]) if max_row else 0
        if explicit_dt is not None:
            return 0, explicit_dt, head_seq, True
        cur = conn.execute(
            "SELECT last_seq, cutoff_ts, cutoff_high_seq FROM wake_cursors WHERE consumer_key = ?",
            (f"{role}:{session_tag}",),
        ).fetchone()
        if cur is not None:
            seq, c_dt, c_hi = self._decode_cursor_row(cur)
            return seq, c_dt, c_hi, False
        legacy = self._legacy_cursor_path(role, session_tag)
        if legacy.is_file():
            try:
                data = json.loads(legacy.read_text(encoding="utf-8"))
                cutoff_dt = _parse_ts(data.get("since")) if isinstance(data, dict) else None
                if cutoff_dt is not None:
                    return 0, cutoff_dt, head_seq, False
            except (OSError, ValueError):
                pass
        return head_seq, None, None, False

    def init_cursor(self, role: str, session: str = "", *, since_ts: Optional[str] = None) -> Tuple[int, Optional[datetime], Optional[int]]:
        validate_role(role)
        tag = safe_session_tag(session)
        consumer_key = f"{role}:{tag}"
        with open_db(self.db_path) as conn:
            with write_tx(conn):
                if not conn.execute("SELECT 1 FROM wake_meta WHERE key = 'bootstrapped'").fetchone():
                    raise RuntimeError("cannot initialize cursor before initial journal reconciliation")
                seq, c_dt, c_hi, is_explicit = self._resolve_baseline(conn, role, tag, since_seq=None, since_ts=since_ts)
                if is_explicit and c_dt is not None:
                    conn.execute(
                        """
                        INSERT INTO wake_cursors
                            (consumer_key, role, session_tag, last_seq, cutoff_ts, cutoff_high_seq, updated_at)
                        VALUES (?, ?, ?, 0, ?, ?, ?)
                        ON CONFLICT(consumer_key) DO UPDATE SET
                            last_seq = 0,
                            cutoff_ts = excluded.cutoff_ts,
                            cutoff_high_seq = excluded.cutoff_high_seq,
                            updated_at = excluded.updated_at
                        """,
                        (consumer_key, role, tag, c_dt.isoformat(), c_hi, time.time()),
                    )
                else:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO wake_cursors
                            (consumer_key, role, session_tag, last_seq, cutoff_ts, cutoff_high_seq, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (consumer_key, role, tag, seq, c_dt.isoformat() if c_dt else None, c_hi, time.time()),
                    )
                winning = conn.execute(
                    "SELECT last_seq, cutoff_ts, cutoff_high_seq FROM wake_cursors WHERE consumer_key = ?",
                    (consumer_key,),
                ).fetchone()
                out = self._decode_cursor_row(winning)
        self._publish_mirror_post_commit(role, tag)
        return out

    def _query_since(
        self,
        role: str,
        base_seq: int,
        *,
        cutoff_dt: Optional[datetime] = None,
        cutoff_high_seq: Optional[int] = None,
        expected_journal_id: Optional[str] = None,
        limit: int = 100,
        page_size: int = 200,
    ) -> Tuple[str, int, int, List[Dict[str, Any]]]:
        matched: List[Dict[str, Any]] = []
        scan_seq = int(base_seq)
        with open_db(self.db_path) as conn:
            conn.execute("BEGIN")
            try:
                active_jid = self._check_or_reload_journal_id(conn, expected=expected_journal_id)
                max_row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
                head_seq = int(max_row["m"]) if max_row else scan_seq
                while len(matched) < limit and scan_seq < head_seq:
                    rows = conn.execute(
                        """
                        SELECT seq, source_key, kind, channel, author, targets_json, created_at, payload_json
                        FROM wake_events
                        WHERE seq > ? AND seq <= ?
                        ORDER BY seq ASC
                        LIMIT ?
                        """,
                        (scan_seq, head_seq, page_size),
                    ).fetchall()
                    if not rows:
                        break
                    for r in rows:
                        seq = int(r["seq"])
                        scan_seq = seq
                        if cutoff_dt is not None and (cutoff_high_seq is None or seq <= cutoff_high_seq):
                            ev_dt = _parse_ts(r["created_at"])
                            if ev_dt is None or ev_dt <= cutoff_dt:
                                continue
                        try:
                            to_roles = json.loads(r["targets_json"])
                        except ValueError:
                            continue
                        if role not in to_roles:
                            continue
                        try:
                            payload = json.loads(r["payload_json"])
                        except ValueError:
                            payload = {}
                        matched.append({
                            "seq": seq,
                            "source_key": str(r["source_key"]),
                            "kind": str(r["kind"]),
                            "channel": str(r["channel"]),
                            "author": str(r["author"]),
                            "targets": list(to_roles),
                            "created_at": str(r["created_at"]),
                            "payload": payload if isinstance(payload, dict) else {},
                        })
                        if len(matched) >= limit:
                            break
                    if len(rows) < page_size:
                        break
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return active_jid, scan_seq, head_seq, matched

    def ack_cursor(
        self,
        role: str,
        session: str,
        seq: int,
        last_ts: Optional[str] = None,
        *,
        expected_journal_id: Optional[str] = None,
    ) -> int:
        validate_role(role)
        tag = safe_session_tag(session)
        consumer_key = f"{role}:{tag}"
        with open_db(self.db_path) as conn:
            with write_tx(conn):
                self._check_or_reload_journal_id(conn, expected=expected_journal_id)
                max_row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM wake_events").fetchone()
                head_seq = int(max_row["m"]) if max_row else 0
                clamped = max(0, min(int(seq), head_seq))
                conn.execute(
                    """
                    INSERT INTO wake_cursors(consumer_key, role, session_tag, last_seq, cutoff_ts, cutoff_high_seq, updated_at)
                    VALUES (?, ?, ?, ?, NULL, NULL, ?)
                    ON CONFLICT(consumer_key) DO UPDATE SET
                        last_seq = MAX(wake_cursors.last_seq, excluded.last_seq),
                        cutoff_ts = CASE
                            WHEN wake_cursors.cutoff_high_seq IS NOT NULL
                                 AND MAX(wake_cursors.last_seq, excluded.last_seq) >= wake_cursors.cutoff_high_seq
                            THEN NULL
                            ELSE wake_cursors.cutoff_ts
                        END,
                        cutoff_high_seq = CASE
                            WHEN wake_cursors.cutoff_high_seq IS NOT NULL
                                 AND MAX(wake_cursors.last_seq, excluded.last_seq) >= wake_cursors.cutoff_high_seq
                            THEN NULL
                            ELSE wake_cursors.cutoff_high_seq
                        END,
                        updated_at = excluded.updated_at
                    """,
                    (consumer_key, role, tag, clamped, time.time()),
                )
                row = conn.execute(
                    "SELECT last_seq FROM wake_cursors WHERE consumer_key = ?",
                    (consumer_key,),
                ).fetchone()
                committed = int(row["last_seq"]) if row else clamped
        self._publish_mirror_post_commit(role, tag)
        return committed

    def wait_for_events(
        self,
        role: str,
        session: str = "",
        *,
        since_seq: Optional[int] = None,
        since_ts: Optional[str] = None,
        expected_journal_id: Optional[str] = None,
        timeout: float = 25.0,
        advance: bool = False,
        persist_init: bool = False,
        strict: bool = False,
        limit: int = 100,
    ) -> Dict[str, Any]:
        validate_role(role)
        tag = safe_session_tag(session)
        timeout = max(0.0, min(float(timeout), 30.0))
        try:
            self.invalidate()
        except (OSError, sqlite3.Error, ValueError, UnicodeError):
            if strict:
                raise

        if (advance or persist_init) and since_seq is None:
            if expected_journal_id:
                with open_db(self.db_path) as conn:
                    active = self._check_or_reload_journal_id(conn)
                    if active != expected_journal_id:
                        if strict:
                            raise JournalMismatchError(f"journal mismatch: expected {expected_journal_id!r}, active {active!r}")
                        since_seq = None
            base_seq, cutoff_dt, cutoff_hi = self.init_cursor(role, tag, since_ts=since_ts)
            expected_jid = self.journal_id
        else:
            with open_db(self.db_path) as conn:
                conn.execute("BEGIN")
                try:
                    active = self._check_or_reload_journal_id(conn)
                    if expected_journal_id and active != expected_journal_id:
                        if strict:
                            raise JournalMismatchError(f"journal mismatch: expected {expected_journal_id!r}, active {active!r}")
                        since_seq = None
                    expected_jid = active
                    base_seq, cutoff_dt, cutoff_hi, _ = self._resolve_baseline(
                        conn, role, tag, since_seq=since_seq, since_ts=since_ts
                    )
                finally:
                    conn.execute("COMMIT")

        deadline = time.monotonic() + timeout
        last_checked_gen = -1
        last_poll_at = 0.0
        while True:
            with self._lock:
                seen_gen = self._gen
            now_mono = time.monotonic()
            if seen_gen != last_checked_gen or (now_mono - last_poll_at) >= 1.0:
                last_poll_at = now_mono
                try:
                    active_jid, scan_seq, head_seq, events = self._query_since(
                        role, base_seq, cutoff_dt=cutoff_dt, cutoff_high_seq=cutoff_hi,
                        expected_journal_id=expected_jid, limit=limit,
                    )
                except JournalMismatchError:
                    if strict:
                        raise
                    with open_db(self.db_path) as conn:
                        expected_jid = self._check_or_reload_journal_id(conn)
                        base_seq, cutoff_dt, cutoff_hi, _ = self._resolve_baseline(
                            conn, role, tag, since_seq=None, since_ts=since_ts
                        )
                    last_checked_gen = -1
                    continue
                last_checked_gen = seen_gen
                if events:
                    new_seq = int(events[-1]["seq"])
                    if advance:
                        self.ack_cursor(role, tag, new_seq, expected_journal_id=active_jid)
                    return {
                        "ok": True,
                        "journal_id": active_jid,
                        "role": role,
                        "session": tag,
                        "seq": new_seq,
                        "head_seq": head_seq,
                        "events": events,
                    }
                if scan_seq > base_seq:
                    if advance:
                        self.ack_cursor(role, tag, scan_seq, expected_journal_id=active_jid)
                    base_seq = scan_seq
                    if cutoff_hi is not None and base_seq >= cutoff_hi:
                        cutoff_dt, cutoff_hi = None, None
            else:
                active_jid = self.journal_id
                head_seq = self.current_seq()

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {
                    "ok": True,
                    "journal_id": active_jid,
                    "role": role,
                    "session": tag,
                    "seq": base_seq,
                    "head_seq": head_seq,
                    "events": [],
                }
            with self._lock:
                if self._gen == seen_gen:
                    self._cond.wait(timeout=min(self.poll_slice, remaining))
                woke_by_gen = self._gen != seen_gen
            if not woke_by_gen and self.has_disk_changed():
                try:
                    self.invalidate()
                except (OSError, sqlite3.Error, ValueError, UnicodeError):
                    if strict:
                        raise

    def current_seq(self) -> int:
        with self._lock:
            return self._cached_max_seq
