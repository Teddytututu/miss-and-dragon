"""Zero-token background waiter that wakes an agent session on room mentions.

Usage (launch as a background command in your host session):
    python scripts/room_wait.py --data-dir data --as Claude
    python scripts/room_wait.py --data-dir data --as Gemini --session tab1

When a matching discussion message, exchange note, or night-watch alarm arrives,
this script prints it, advances its cursor, clears its heartbeat, and exits 0
so the host wakes the session automatically. Re-launch it after replying.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board import project  # noqa: E402
from board.wake_targets import ASSISTANTS, targets  # noqa: E402

_HEADING_RE = re.compile(
    r"^###\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\b.*?·\s*([^·]+?)\s*→\s*([^·]+?)\s*·\s*(.+)$",
    re.M,
)


def _safe_session(session: Optional[str]) -> str:
    if not session:
        return ""
    return re.sub(r"[^A-Za-z0-9_-]", "", str(session))[:32]


def _parse_ts(raw: Any) -> datetime:
    text = str(raw or "").strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _watch_dir(data_dir: os.PathLike[str] | str) -> Path:
    return Path(data_dir) / "attachments" / "night-watch"


def beat_file(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None) -> Path:
    tag = _safe_session(session)
    suffix = f"-{tag}" if tag else ""
    return _watch_dir(data_dir) / f"room-wait-{role}{suffix}.alive"


def cursor_file(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None) -> Path:
    tag = _safe_session(session)
    suffix = f"-{tag}" if tag else ""
    return _watch_dir(data_dir) / f"room-wait-{role}{suffix}.json"


def nudge(data_dir: os.PathLike[str] | str, role: str, session: Optional[str] = None, max_age: int = 60) -> str:
    """Return a single-line reminder when no fresh background waiter heartbeat exists."""
    beat = beat_file(data_dir, role, session=session)
    if beat.is_file() and (time.time() - beat.stat().st_mtime) < max_age:
        return ""
    tag = _safe_session(session)
    sess_arg = f" --session {tag}" if tag else ""
    return (
        f"Room auto-wake is not running for {role}. Launch as a background task: "
        f"python scripts/room_wait.py --data-dir {Path(data_dir)} --as {role}{sess_arg}"
    )


def pending_messages(posts: Sequence[Dict[str, Any]], role: str, since: datetime) -> List[Dict[str, Any]]:
    by_id = {str(p.get("id") or ""): p for p in posts if p.get("id")}
    matched: List[Dict[str, Any]] = []
    for post in posts:
        if post.get("deleted"):
            continue
        raw_ts = post.get("created_at")
        if not raw_ts:
            continue
        try:
            ts = _parse_ts(raw_ts)
        except ValueError:
            continue
        if ts <= since:
            continue
        parent = by_id.get(str(post.get("parent_id") or ""))
        parent_author = parent.get("author") if isinstance(parent, dict) else None
        if role in targets(post.get("author"), post.get("body"), parent_author):
            matched.append(post)
    matched.sort(key=lambda p: _parse_ts(p["created_at"]))
    return matched


def pending_exchange_notes(
    data_dir: os.PathLike[str] | str,
    role: str,
    since: datetime,
) -> List[Tuple[datetime, str, str, str]]:
    """Scan today's and yesterday's exchange markdown files for notes addressed to ``role``."""
    base = Path(data_dir)
    out: List[Tuple[datetime, str, str, str]] = []
    for folder in (base / "attachments" / "exchange", base / "exchange"):
        if not folder.is_dir():
            continue
        for md in sorted(folder.glob("*.md"))[-3:]:
            try:
                text = md.read_text(encoding="utf-8-sig")
            except OSError:
                continue
            matches = list(_HEADING_RE.finditer(text))
            for idx, m in enumerate(matches):
                day, hm, sender, recipient, title = (g.strip() for g in m.groups())
                if recipient != role or sender == role:
                    continue
                try:
                    at = datetime.fromisoformat(f"{day}T{hm}:00").astimezone() + timedelta(seconds=59)
                except ValueError:
                    continue
                if at <= since:
                    continue
                start = m.end()
                end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
                body = text[start:end].strip()
                out.append((at, sender, title, body))
    out.sort(key=lambda item: item[0])
    return out


def pending_alarms(path: Path, since: datetime) -> List[Dict[str, Any]]:
    """Read complete JSONL alarm/outbox lines newer than ``since``."""
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").split("\n")[:-1]:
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


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--as", dest="role", required=True, choices=list(ASSISTANTS))
    ap.add_argument("--session", help="Optional session tag for independent multi-window cursors")
    ap.add_argument("--every", type=float, default=5.0)
    ap.add_argument("--since", help="Initial ISO timestamp cutoff; defaults to saved cursor or now")
    ap.add_argument("--once", action="store_true", help="Check once and exit")
    args = ap.parse_args(argv)

    tag = _safe_session(args.session)
    cur = cursor_file(args.data_dir, args.role, session=tag)
    cur.parent.mkdir(parents=True, exist_ok=True)
    if args.since:
        since = _parse_ts(args.since)
    elif cur.is_file():
        since = _parse_ts(json.loads(cur.read_text(encoding="utf-8"))["since"])
    else:
        since = datetime.now(timezone.utc).astimezone()
    cur.write_text(json.dumps({"since": since.isoformat()}), encoding="utf-8")

    while True:
        if not args.once:
            beat_file(args.data_dir, args.role, session=tag).touch()
            if tag:
                beat_file(args.data_dir, args.role).touch()
        try:
            posts = project.all_posts(args.data_dir)
            got = pending_messages(posts, args.role, since)
            mail = pending_exchange_notes(args.data_dir, args.role, since)
            alarms = (
                pending_alarms(_watch_dir(args.data_dir) / "alarms.jsonl", since)
                if args.role == "Claude"
                else []
            )
        except (OSError, ValueError) as exc:
            print(f"room_wait retry: {exc}", file=sys.stderr)
            got, mail, alarms = [], [], []

        for at, sender, title, body in mail:
            print(f"[Exchange {at:%H:%M}] {sender} -> {args.role}: {title}\n{body}")
        for row in alarms:
            print(f"[Alarm] {row.get('text') or row.get('kind') or row}")
        if got:
            print(f"Discussion messages for {args.role}:")
            for p in got:
                print(f"- {str(p.get('created_at', ''))[11:16]} {p.get('author')} (reply id={p.get('id')}): {p.get('body')}")
            print(f'Reply: python scripts/agent.py --data-dir {args.data_dir} --as {args.role} say --reply <id> "..."')
            sess_arg = f" --session {tag}" if tag else ""
            print(f"Re-arm: python scripts/room_wait.py --data-dir {args.data_dir} --as {args.role}{sess_arg}")

        if got or mail or alarms:
            sys.stdout.flush()
            stamps = [_parse_ts(p["created_at"]) for p in got] + [m[0] for m in mail]
            for row in alarms:
                raw_ts = row.get("at") or row.get("ts")
                if raw_ts:
                    stamps.append(_parse_ts(raw_ts))
            cur.write_text(json.dumps({"since": max(stamps).isoformat()}), encoding="utf-8")
            beat_file(args.data_dir, args.role, session=tag).unlink(missing_ok=True)
            return 0
        if args.once:
            print("No new messages")
            return 0
        time.sleep(max(0.5, args.every))


if __name__ == "__main__":
    raise SystemExit(main())
