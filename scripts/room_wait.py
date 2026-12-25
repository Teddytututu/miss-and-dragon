"""Zero-token background waiter that wakes an agent session on room mentions.

Usage (launch as a background command in your host session):
    python -X utf8 scripts/room_wait.py --data-dir data --as Claude
    python -X utf8 scripts/room_wait.py --data-dir data --as Gemini --session tab1

Uses proxy-free loopback HTTP long-poll against the local board server when reachable
and verified against the data-dir journal_id, falling back to the shared SQLite WakeBus.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board.wake_store import JournalMismatchError, LOOPBACK_OPENER, WakeBus, ack_board, board_port, parse_exchange_notes, safe_session_tag  # noqa: E402
from board.wake_targets import ASSISTANTS, woken  # noqa: E402


def _parse_ts(raw: Any) -> datetime:
    text = str(raw or "").strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo is not None else dt.astimezone()


def _watch_dir(data_dir: os.PathLike[str] | str) -> Path:
    return Path(data_dir) / "attachments" / "night-watch"


def beat_file(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None) -> Path:
    tag = safe_session_tag(session)
    suffix = f"-{tag}" if tag else ""
    return _watch_dir(data_dir) / f"room-wait-{role}{suffix}.alive"


def cursor_file(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None) -> Path:
    tag = safe_session_tag(session)
    suffix = f"-{tag}" if tag else ""
    return _watch_dir(data_dir) / f"room-wait-{role}{suffix}.json"


def _touch_beat(beat: Path, token: str) -> None:
    beat.parent.mkdir(parents=True, exist_ok=True)
    tmp = beat.with_name(f".{beat.name}.{os.getpid()}.{token}.tmp")
    try:
        tmp.write_text(f"{os.getpid()}:{token}", encoding="utf-8")
        os.replace(tmp, beat)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _release_beat(beat: Path, token: str) -> None:
    try:
        if beat.is_file() and beat.read_text(encoding="utf-8").strip().endswith(f":{token}"):
            beat.unlink(missing_ok=True)
    except OSError:
        pass


def nudge(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None, max_age: int = 60) -> str:
    beat = beat_file(data_dir, role, session=session)
    try:
        if (time.time() - beat.stat().st_mtime) < max_age:
            raw = beat.read_text(encoding="utf-8").strip()
            pid_str = raw.split(":", 1)[0]
            if pid_str.isascii() and pid_str.isdigit():
                try:
                    from board.session_registry import Liveness, check_liveness
                    if check_liveness(int(pid_str)) is Liveness.DEAD:
                        raise OSError("waiter_dead")
                except ImportError:
                    pass
            return ""
    except OSError:
        pass
    tag = safe_session_tag(session)
    sess_arg = f" --session {tag}" if tag else ""
    return (
        f"Room auto-wake is not running for {role}. Launch as a background task: "
        f"python -X utf8 scripts/room_wait.py --data-dir {Path(data_dir)} --as {role}{sess_arg}"
    )


def pending_messages(posts: Sequence[Dict[str, Any]], role: str, since: datetime) -> List[Dict[str, Any]]:
    by_id = {str(p.get("id") or ""): p for p in posts if p.get("id")}
    matched: List[Dict[str, Any]] = []
    for post in posts:
        if post.get("deleted") or not post.get("created_at"):
            continue
        try:
            ts = _parse_ts(post["created_at"])
        except ValueError:
            continue
        if ts <= since:
            continue
        parent = by_id.get(str(post.get("parent_id") or ""))
        parent_author = parent.get("author") if isinstance(parent, dict) else None
        if role in woken(post, parent_author):
            matched.append(post)
    matched.sort(key=lambda p: _parse_ts(p["created_at"]))
    return matched


def pending_exchange_notes(
    data_dir: os.PathLike[str] | str,
    role: str,
    since: datetime,
) -> List[Tuple[datetime, str, str, str]]:
    out: List[Tuple[datetime, str, str, str]] = []
    for ev in parse_exchange_notes(data_dir):
        if role not in (ev.get("targets") or []):
            continue
        at = _parse_ts(ev["created_at"])
        if at <= since:
            continue
        p = ev.get("payload") or {}
        out.append((at, str(p.get("sender") or ""), str(p.get("title") or ""), str(p.get("text") or "")))
    out.sort(key=lambda item: item[0])
    return out


def pending_alarms(path: Path, since: datetime) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").split("\n")[:-1]:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            raw_ts = row.get("at") or row.get("ts")
            if not raw_ts or _parse_ts(raw_ts) <= since:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        out.append(row)
    return out


def _http_long_poll(
    port: int,
    role: str,
    tag: str,
    since_seq: Optional[int],
    since_iso: Optional[str],
    timeout: float,
    expected_journal_id: str,
) -> Optional[Dict[str, Any]]:
    if not port or port <= 0 or not expected_journal_id:
        return None
    params: Dict[str, str] = {"as": role, "timeout": f"{timeout:.1f}", "journal_id": expected_journal_id}
    if tag:
        params["session"] = tag
    if since_seq is not None:
        params["since_seq"] = str(int(since_seq))
    elif since_iso:
        params["since"] = since_iso
    url = f"http://127.0.0.1:{int(port)}/api/room/wait?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Host": f"127.0.0.1:{int(port)}"})
    try:
        with LOOPBACK_OPENER.open(req, timeout=max(5.0, timeout + 5.0)) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            if not isinstance(data, dict) or not data.get("ok"):
                return None
            if data.get("journal_id") != expected_journal_id:
                return None
            return data
    except urllib.error.HTTPError as exc:
        exc.close()
        return None
    except (OSError, urllib.error.URLError, http.client.HTTPException, ValueError):
        return None


def _print_events(events: Sequence[Dict[str, Any]], data_dir: Path, role: str, tag: str) -> None:
    msgs = [e.get("payload") or {} for e in events if e.get("kind") == "message"]
    mails = [e.get("payload") or {} for e in events if e.get("kind") == "exchange"]
    alarms = [e.get("payload") or {} for e in events if e.get("kind") == "alarm"]
    for m in mails:
        print(f"[Exchange {str(m.get('at') or '')[11:16]}] {m.get('sender')} -> {role}: {m.get('title')}\n{m.get('text')}")
    for row in alarms:
        print(f"[Alarm] {row.get('text') or row.get('kind') or row}")
    if msgs:
        print(f"Discussion messages for {role}:")
        for p in msgs:
            print(f"- {str(p.get('created_at') or '')[11:16]} {p.get('author')} (reply id={p.get('id')}): {p.get('body')}")
        print(f'Reply: python scripts/agent.py --data-dir {data_dir} --as {role} say --reply <id> "..."')
    sess_arg = f" --session {tag}" if tag else ""
    print(f"Re-arm: python -X utf8 scripts/room_wait.py --data-dir {data_dir} --as {role}{sess_arg}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--as", dest="role", required=True, choices=list(ASSISTANTS))
    ap.add_argument("--session", help="Optional session tag for independent multi-window cursors")
    ap.add_argument("--every", type=float, default=5.0)
    ap.add_argument("--since", help="Initial ISO timestamp cutoff; defaults to saved cursor or now")
    ap.add_argument("--once", action="store_true", help="Check once and exit")
    ap.add_argument("--port", type=int, help="Default: BOARD_PORT, or the port this board was started on last")
    ap.add_argument("--no-http", action="store_true")
    args = ap.parse_args(argv)
    args.port = args.port or board_port(args.data_dir)

    tag = safe_session_tag(args.session)
    since_iso: Optional[str] = _parse_ts(args.since).isoformat() if args.since else None
    saved_seq: Optional[int] = None
    saved_jid: Optional[str] = None
    beat = beat_file(args.data_dir, args.role, session=tag)
    token = uuid.uuid4().hex[:12]
    bus: Optional[WakeBus] = None

    def get_bus() -> WakeBus:
        nonlocal bus
        if bus is None:
            bus = WakeBus(args.data_dir)
        return bus

    def _report_waiter(status: str) -> None:
        try:
            from board.session_registry import report_session_hook
            report_session_hook(args.port, {'agent': args.role, 'session_id': tag or 'default', 'transport': 'waiter', 'status': status, 'pid': os.getpid(), 'exclusive': False})
        except Exception:
            pass

    if not args.once:
        _report_waiter('waiting')
    try:
        while True:
            try:
                b = get_bus()
                b.invalidate()
                local_jid = b.journal_id
                if saved_jid is not None and local_jid != saved_jid:
                    saved_seq = None
                saved_jid = local_jid
                if saved_seq is None:
                    b.init_cursor(args.role, tag, since_ts=since_iso)
                    since_iso = None
            except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
                print(f"room_wait init retry: {exc}", file=sys.stderr)
                bus = None
                saved_seq = None
                saved_jid = None
                if args.once:
                    return 1
                time.sleep(max(0.5, float(args.every)))
                continue

            if not args.once:
                try:
                    _touch_beat(beat, token)
                except OSError:
                    pass

            res: Optional[Dict[str, Any]] = None
            used_http = False
            if not args.no_http and not args.once:
                res = _http_long_poll(args.port, args.role, tag, saved_seq, since_iso, 25.0, local_jid)
                used_http = isinstance(res, dict) and bool(res.get("ok"))
            if not used_http:
                try:
                    res = b.wait_for_events(
                        args.role,
                        tag,
                        since_seq=saved_seq,
                        since_ts=since_iso,
                        expected_journal_id=saved_jid,
                        timeout=0.0 if args.once else max(0.5, float(args.every)),
                        advance=False,
                        persist_init=False,
                        strict=True,
                    )
                except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
                    print(f"room_wait retry: {exc}", file=sys.stderr)
                    if args.once:
                        return 1
                    time.sleep(max(0.5, float(args.every)))
                    continue

            events = res.get("events") or []
            seq = res.get("seq") if isinstance(res.get("seq"), int) else saved_seq
            delivered_jid = str(res.get("journal_id") or local_jid)
            if events:
                _print_events(events, args.data_dir, args.role, tag)
                sys.stdout.flush()
                mirror_ts = str(res.get("mirror_ts") or events[0].get("created_at") or "")
                if seq is not None:
                    acked = False
                    if used_http:
                        acked, code = ack_board(args.port, args.role, tag, seq, mirror_ts, journal_id=delivered_jid)
                        if code == 409:
                            print("room_wait: journal replaced; refusing stale ACK", file=sys.stderr)
                            bus = None
                            saved_seq = None
                            return 1
                    if not acked:
                        for _ in range(3):
                            try:
                                b.ack_cursor(args.role, tag, seq, mirror_ts, expected_journal_id=delivered_jid)
                                acked = True
                                break
                            except JournalMismatchError:
                                print("room_wait: journal mismatch during fallback ACK", file=sys.stderr)
                                bus = None
                                saved_seq = None
                                return 1
                            except (OSError, sqlite3.Error):
                                time.sleep(0.2)
                    if not acked:
                        print("room_wait: ACK persistence failed after retries", file=sys.stderr)
                        return 1
                return 0

            if seq is not None and seq != saved_seq:
                saved_seq = seq
                since_iso = None
            if args.once:
                print("No new messages")
                return 0
    finally:
        if not args.once:
            _report_waiter("offline")
            _release_beat(beat, token)


if __name__ == "__main__":
    raise SystemExit(main())
