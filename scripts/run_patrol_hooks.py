"""Periodic patrol hook polling owner discussion replies and approved GPU queue runway."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from board.inbox_cursor import (
        claim_owner_replies,
        classify_reply,
        extract_message_text,
        extract_parent_ref,
        resolve_parent_note_kind,
    )
    from board.replenish_gate import parse_iso_utc, should_trigger
except ImportError:
    web_dir = ROOT / "网页"
    if web_dir.exists() and str(web_dir) not in sys.path:
        sys.path.insert(0, str(web_dir))
    from inbox_cursor import (  # type: ignore[no-redef]
        claim_owner_replies,
        classify_reply,
        extract_message_text,
        extract_parent_ref,
        resolve_parent_note_kind,
    )
    from replenish_gate import parse_iso_utc, should_trigger  # type: ignore[no-redef]


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _load_messages(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [dict(m) for m in parsed if isinstance(m, dict)]
        if isinstance(parsed, dict):
            rows = parsed.get("messages")
            if isinstance(rows, list):
                return [dict(m) for m in rows if isinstance(m, dict)]
            return [dict(parsed)]
    except ValueError:
        pass
    out: List[Dict[str, Any]] = []
    for line in raw.splitlines():
        if line.strip():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                out.append(item)
    return out


def _load_merged_messages(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    if len(paths) == 1:
        return _load_messages(paths[0])
    merged: List[Dict[str, Any]] = []
    seen_ids = set()
    for path in paths:
        for msg in _load_messages(path):
            mid = str(msg.get("id") or "").strip()
            if mid:
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
            merged.append(msg)
    merged.sort(key=lambda m: (str(m.get("created_at") or m.get("at") or ""), int(m.get("seq") or 0) if isinstance(m.get("seq"), int) else 0))
    return merged


def read_queue_extra_hours(queue_path: Optional[Path], now_utc: datetime, max_age_seconds: int = 1200) -> float:
    """Read fresh remaining GPU card hours from a queue-estimate snapshot, returning 0.0 when absent or stale."""
    if queue_path is None or not Path(queue_path).is_file():
        return 0.0
    try:
        data = json.loads(Path(queue_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0
    if not isinstance(data, Mapping) or data.get("error") or data.get("queue_support_error"):
        return 0.0
    raw_ts = data.get("observed_at") or data.get("at") or data.get("generated_at")
    if not raw_ts:
        return 0.0
    try:
        age = (now_utc - parse_iso_utc(str(raw_ts))).total_seconds()
    except ValueError:
        return 0.0
    if age < -300.0 or age > float(max_age_seconds):
        return 0.0
    tasks = data.get("tasks")
    entries = tasks.values() if isinstance(tasks, Mapping) else (tasks if isinstance(tasks, list) else ())
    return sum(max(0.0, float(t.get("card_hours_left") or 0.0)) for t in entries if isinstance(t, Mapping))


def _split_cmd(cmd: str) -> List[str]:
    parts = shlex.split(cmd, posix=(os.name != "nt"))
    if os.name == "nt":
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    return parts


def run_patrol_once(
    overview_path: Path,
    cursor_path: Path,
    outbox_path: Path,
    messages_path: Optional[Union[Path, Sequence[Path]]] = None,
    threshold_hours: float = 24.0,
    max_pending: int = 4,
    on_trigger_cmd: Optional[str] = None,
    now: Optional[datetime] = None,
    queue_estimate_path: Optional[Path] = None,
    bootstrap: bool = False,
) -> Dict[str, Any]:
    """Claim new owner replies, evaluate approved GPU runway, and append deduplicated wake events."""
    now_utc = (now if now.tzinfo else now.replace(tzinfo=timezone.utc)) if now else datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    overview = json.loads(Path(overview_path).read_text(encoding="utf-8"))
    cursor: Dict[str, Any] = json.loads(Path(cursor_path).read_text(encoding="utf-8")) if Path(cursor_path).is_file() else {}
    route_a, route_b = 0, 0
    new_events: List[Dict[str, Any]] = []

    if messages_path is None:
        msg_paths: List[Path] = []
    elif isinstance(messages_path, (str, os.PathLike)):
        msg_paths = [Path(messages_path)]
    else:
        msg_paths = [Path(p) for p in messages_path]
    live_paths = [p for p in msg_paths if p.is_file()]

    if live_paths:
        stamp = "|".join(f"{p.name}:{p.stat().st_mtime}:{p.stat().st_size}" for p in live_paths)
        single = live_paths[0].stat() if len(live_paths) == 1 else None
        unchanged = (
            stamp == cursor.get("files_stamp")
            and (single is None or (single.st_mtime == cursor.get("last_mtime") and single.st_size == cursor.get("last_size")))
        )
        if not unchanged:
            all_msgs = _load_merged_messages(live_paths)
            prev_count = cursor.get("last_line_count")
            has_seq_any = any(isinstance(m.get("seq"), int) and not isinstance(m.get("seq"), bool) for m in all_msgs[-5:])
            use_slice = (not bootstrap or cursor.get("initialized") is True) and not has_seq_any and isinstance(prev_count, int) and 0 <= prev_count <= len(all_msgs)
            slice_msgs = all_msgs[prev_count:] if use_slice else all_msgs
            saved = False

            def _stamp_cursor(target: Dict[str, Any]) -> None:
                target["files_stamp"] = stamp
                target["last_line_count"] = len(all_msgs)
                if single is not None:
                    target["last_mtime"], target["last_size"] = single.st_mtime, single.st_size

            def _persist(next_cur: Dict[str, Any]) -> None:
                nonlocal saved
                _stamp_cursor(next_cur)
                _atomic_write_json(Path(cursor_path), next_cur)
                saved = True

            claimed, cursor = claim_owner_replies(
                slice_msgs,
                cursor,
                persist_cursor=_persist,
                bootstrap_if_uninitialized=bootstrap,
            )
            if not saved:
                _stamp_cursor(cursor)
                _atomic_write_json(Path(cursor_path), cursor)

            all_notes = [n for n in (*overview.get("todo", []), *overview.get("todo_done", [])) if isinstance(n, Mapping)]
            auto_projs = [p for p in overview.get("progress_lines", []) if isinstance(p, Mapping) and p.get("auto_gpu") is True]
            for msg in claimed:
                text = str(msg.get("reply_text") or extract_message_text(msg)[0]).strip()
                pref = str(msg.get("parent_ref") or extract_parent_ref(msg))
                pkind = resolve_parent_note_kind(msg, all_notes)
                if classify_reply(text, pkind, auto_projs) == "route_a_experiment":
                    route_a += 1
                    new_events.append({
                        "kind": "owner_experiment_reply",
                        "ts": now_iso,
                        "digest": str(msg.get("digest") or ""),
                        "text": text,
                        "parent_ref": pref,
                        "note_title": msg.get("note_title"),
                    })
                else:
                    route_b += 1

    tickets, seen_ids = [], set()
    for src in (overview.get("tickets") or [], overview.get("tasks") or []):
        for ticket in (src if isinstance(src, list) else []):
            if isinstance(ticket, Mapping) and not ((tid := str(ticket.get("id") or ticket.get("task") or "")) and tid in seen_ids):
                if tid:
                    seen_ids.add(tid)
                tickets.append(ticket)

    extra_hours = read_queue_extra_hours(queue_estimate_path, now_utc)
    verdict = should_trigger(
        tickets,
        overview.get("todo", []),
        now_utc,
        threshold_hours,
        max_pending,
        overview.get("replenish_cooldown_until"),
        extra_approved_hours=extra_hours,
    )
    reason = verdict.reason
    if verdict.trigger:
        sig = f"{round(float(verdict.approved_pending_hours), 2)}:{int(verdict.pending_review_notes)}"
        prev = cursor.get("last_low_runway") if isinstance(cursor.get("last_low_runway"), Mapping) else {}
        dedup = prev.get("sig") == sig and bool(prev.get("ts")) and 0.0 <= (now_utc - parse_iso_utc(str(prev["ts"]))).total_seconds() < 1800.0
        if dedup:
            reason = "low_runway_deduped"
        else:
            new_events.append({
                "kind": "low_runway_replenish",
                "ts": now_iso,
                "approved_pending_hours": round(verdict.approved_pending_hours, 2),
                "pending_review_notes": verdict.pending_review_notes,
            })
            cursor["last_low_runway"] = {"sig": sig, "ts": now_iso}
            _atomic_write_json(Path(cursor_path), cursor)
    elif "last_low_runway" in cursor:
        cursor.pop("last_low_runway", None)
        _atomic_write_json(Path(cursor_path), cursor)

    if new_events:
        Path(outbox_path).parent.mkdir(parents=True, exist_ok=True)
        with open(outbox_path, "a", encoding="utf-8", newline="\n") as fh:
            for ev in new_events:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")

    receipt: Dict[str, Any] = {
        "route_a_count": route_a,
        "route_b_count": route_b,
        "approved_hours": round(verdict.approved_pending_hours, 2),
        "trigger_reason": reason,
        "emitted": len(new_events),
    }
    if new_events and on_trigger_cmd and on_trigger_cmd.strip():
        try:
            proc = subprocess.run(_split_cmd(on_trigger_cmd.strip()), shell=False, timeout=30, check=False, capture_output=True)
            receipt["callback_rc"] = proc.returncode
        except (subprocess.TimeoutExpired, OSError):
            receipt["callback_rc"] = -1
    return receipt


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--overview", type=Path, required=True)
    ap.add_argument("--messages", type=Path, action="append", default=[])
    ap.add_argument("--cursor", type=Path, required=True)
    ap.add_argument("--outbox", type=Path, required=True)
    ap.add_argument("--queue-estimate", type=Path, default=None)
    ap.add_argument("--threshold-hours", type=float, default=24.0)
    ap.add_argument("--max-pending", type=int, default=4)
    ap.add_argument("--bootstrap", action="store_true")
    ap.add_argument("--on-trigger-cmd", type=str, default=None)
    args = ap.parse_args(argv)
    res = run_patrol_once(
        args.overview,
        args.cursor,
        args.outbox,
        args.messages or None,
        args.threshold_hours,
        args.max_pending,
        args.on_trigger_cmd,
        queue_estimate_path=args.queue_estimate,
        bootstrap=args.bootstrap,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
