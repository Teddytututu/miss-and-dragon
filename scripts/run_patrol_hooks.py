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
from typing import Any, Dict, List, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from board.inbox_cursor import claim_owner_replies, classify_reply
    from board.replenish_gate import should_trigger
except ImportError:
    web_dir = ROOT / "网页"
    if web_dir.exists() and str(web_dir) not in sys.path:
        sys.path.insert(0, str(web_dir))
    from inbox_cursor import claim_owner_replies, classify_reply  # type: ignore[no-redef]
    from replenish_gate import should_trigger  # type: ignore[no-redef]


def _iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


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


def _normalize_msg(msg: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(msg)
    if "author" not in out and out.get("who"):
        out["author"] = out["who"]
    if "text" not in out and "content" not in out and out.get("body") is not None:
        out["text"] = out["body"]
    if "parent_ref" not in out and out.get("parent_id"):
        out["parent_ref"] = out["parent_id"]
    if str(out.get("author") or "").strip().lower() == "guest" and "is_owner" not in out:
        out["is_owner"] = False
    return out


def _load_messages(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [_normalize_msg(m) for m in parsed if isinstance(m, dict)]
        if isinstance(parsed, dict):
            rows = parsed.get("messages")
            if isinstance(rows, list):
                return [_normalize_msg(m) for m in rows if isinstance(m, dict)]
            return [_normalize_msg(parsed)]
    except ValueError:
        pass
    out = []
    for line in raw.splitlines():
        if line.strip():
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(_normalize_msg(item))
    return out


def _split_cmd(cmd: str) -> List[str]:
    parts = shlex.split(cmd, posix=(os.name != "nt"))
    if os.name == "nt":
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    return parts


def run_patrol_once(
    overview_path: Path,
    cursor_path: Path,
    outbox_path: Path,
    messages_path: Optional[Path] = None,
    threshold_hours: float = 24.0,
    max_pending: int = 4,
    on_trigger_cmd: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Claim new owner replies, evaluate approved GPU runway, and append deduplicated wake events."""
    now_utc = (now if now.tzinfo else now.replace(tzinfo=timezone.utc)) if now else datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    overview = json.loads(Path(overview_path).read_text(encoding="utf-8"))
    cursor: Dict[str, Any] = json.loads(Path(cursor_path).read_text(encoding="utf-8")) if Path(cursor_path).is_file() else {}
    route_a, route_b = 0, 0
    new_events: List[Dict[str, Any]] = []

    if messages_path is not None and Path(messages_path).is_file():
        st = Path(messages_path).stat()
        if st.st_mtime != cursor.get("last_mtime") or st.st_size != cursor.get("last_size"):
            saved = False

            all_msgs = _load_messages(Path(messages_path))
            prev_count = cursor.get("last_line_count")
            has_seq_any = any(isinstance(m.get("seq"), int) and not isinstance(m.get("seq"), bool) for m in all_msgs[-5:])
            slice_msgs = all_msgs[prev_count:] if (not has_seq_any and isinstance(prev_count, int) and 0 <= prev_count <= len(all_msgs)) else all_msgs

            def _persist(next_cur: Dict[str, Any]) -> None:
                nonlocal saved
                next_cur["last_mtime"], next_cur["last_size"], next_cur["last_line_count"] = st.st_mtime, st.st_size, len(all_msgs)
                _atomic_write_json(Path(cursor_path), next_cur)
                saved = True

            claimed, cursor = claim_owner_replies(slice_msgs, cursor, persist_cursor=_persist)
            if not saved:
                cursor["last_mtime"], cursor["last_size"], cursor["last_line_count"] = st.st_mtime, st.st_size, len(all_msgs)
                _atomic_write_json(Path(cursor_path), cursor)

            all_notes = [n for n in (*overview.get("todo", []), *overview.get("todo_done", [])) if isinstance(n, Mapping)]
            auto_projs = [p for p in overview.get("progress_lines", []) if isinstance(p, Mapping) and p.get("auto_gpu") is True]
            for msg in claimed:
                text = str(msg.get("text") or msg.get("content") or "").strip()
                pref = str(msg.get("parent_ref") or msg.get("reply_to") or msg.get("note_id") or "")
                pkind = msg.get("parent_note_kind") or next(
                    (n.get("note_kind") for n in all_notes if (nid := str(n.get("id") or n.get("note_id") or "")) and (nid == pref or nid in pref)),
                    None,
                )
                if classify_reply(text, pkind, auto_projs) == "route_a_experiment":
                    route_a += 1
                    new_events.append({
                        "kind": "owner_experiment_reply",
                        "ts": now_iso,
                        "digest": str(msg.get("digest") or ""),
                        "text": text,
                        "parent_ref": pref,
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

    verdict = should_trigger(tickets, overview.get("todo", []), now_utc, threshold_hours, max_pending, overview.get("replenish_cooldown_until"))
    reason = verdict.reason
    if verdict.trigger:
        sig = f"{round(float(verdict.approved_pending_hours), 4)}:{int(verdict.pending_review_notes)}"
        prev = cursor.get("last_low_runway") if isinstance(cursor.get("last_low_runway"), Mapping) else {}
        dedup = prev.get("sig") == sig and bool(prev.get("ts")) and 0.0 <= (now_utc - _iso_utc(str(prev["ts"]))).total_seconds() < 1800.0
        if dedup:
            reason = "low_runway_deduped"
        else:
            new_events.append({
                "kind": "low_runway_replenish",
                "ts": now_iso,
                "approved_pending_hours": verdict.approved_pending_hours,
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

    receipt: Dict[str, Any] = {"route_a_count": route_a, "route_b_count": route_b, "trigger_reason": reason, "emitted": len(new_events)}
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
    ap.add_argument("--messages", type=Path, default=None)
    ap.add_argument("--cursor", type=Path, required=True)
    ap.add_argument("--outbox", type=Path, required=True)
    ap.add_argument("--threshold-hours", type=float, default=24.0)
    ap.add_argument("--max-pending", type=int, default=4)
    ap.add_argument("--on-trigger-cmd", type=str, default=None)
    args = ap.parse_args(argv)
    res = run_patrol_once(args.overview, args.cursor, args.outbox, args.messages, args.threshold_hours, args.max_pending, args.on_trigger_cmd)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
