"""Weekly Dreaming runner: append one idempotent dream_tidy sticky note when stale items exist."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Dict, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from board.dream_tidy import build_tidy_note, collect_stale_items
    from board.storage import locked as _storage_locked
except ImportError:
    web_dir = ROOT / "网页"
    if web_dir.exists() and str(web_dir) not in sys.path:
        sys.path.insert(0, str(web_dir))
    from dream_tidy import build_tidy_note, collect_stale_items  # type: ignore[no-redef]
    _storage_locked = None


def safe_link_mtime(files_root: Optional[Path], target: Any) -> Optional[datetime]:
    """Return UTC mtime for a relative file strictly inside files_root, else None."""
    if files_root is None:
        return None
    raw = target.get("path") or target.get("id") if isinstance(target, Mapping) else target
    if not isinstance(raw, (str, os.PathLike)):
        return None
    clean = str(raw).split("#", 1)[0].split("?", 1)[0].strip().replace("\\", "/")
    if not clean or "\x00" in clean or "://" in clean or clean.startswith("/") or (len(clean) >= 2 and clean[1] == ":"):
        return None
    try:
        root = Path(files_root).resolve()
        cand = (root / clean).resolve()
        if cand == root or not cand.is_relative_to(root) or not cand.is_file():
            return None
        return datetime.fromtimestamp(cand.stat().st_mtime, tz=timezone.utc)
    except OSError:
        return None


def _update_overview(ov_path: Path, mutator) -> Dict[str, Any]:
    try:
        from board_storage import update_json as _local_update_json
    except ImportError:
        _local_update_json = None

    if _local_update_json is not None and _storage_locked is None:
        box: Dict[str, Any] = {}

        def _wrapped(ov: Dict[str, Any]) -> None:
            box["res"] = mutator(ov, allow_write=True)

        _local_update_json(ov_path, _wrapped)
        return box["res"]

    ctx = _storage_locked(ov_path.parent) if _storage_locked is not None else nullcontext()
    with ctx:
        overview = json.loads(ov_path.read_text(encoding="utf-8"))
        res = mutator(overview, allow_write=True)
        if res.get("action") == "created":
            tmp = ov_path.with_name(f".{ov_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(overview, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
                os.replace(tmp, ov_path)
            finally:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
        return res


def run_dream_tidy(
    overview_path: Path,
    files_root: Optional[Path] = None,
    draft_days: int = 7,
    task_days: int = 14,
    dry_run: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Scan overview for stale draft links and idle tasks and append a dream_tidy note once."""
    now_utc = (now if now.tzinfo else now.replace(tzinfo=timezone.utc)) if now else datetime.now(timezone.utc)
    ov_path = Path(overview_path)
    base_dir = Path(files_root) if files_root is not None else ov_path.resolve().parent

    def _mutate(overview: Dict[str, Any], allow_write: bool) -> Dict[str, Any]:
        todos = overview.setdefault("todo", [])
        for note in todos:
            if (
                isinstance(note, Mapping)
                and note.get("note_kind") == "dream_tidy"
                and not note.get("done", False)
                and note.get("status") not in {"done", "archived", "rejected"}
            ):
                return {"action": "skipped_existing", "stale_count": 0, "note_id": note.get("id")}
        stale = collect_stale_items(
            overview,
            now_utc,
            draft_days=draft_days,
            task_days=task_days,
            link_mtime=lambda x: safe_link_mtime(base_dir, x),
        )
        note = build_tidy_note(stale, now_utc)
        if note is None:
            return {"action": "noop", "stale_count": 0, "note_id": None}
        if allow_write and not dry_run:
            todos.append(note)
            return {"action": "created", "stale_count": len(stale), "note_id": note.get("id")}
        return {"action": "dry_run", "stale_count": len(stale), "note_id": note.get("id")}

    if dry_run:
        return _mutate(json.loads(ov_path.read_text(encoding="utf-8")), allow_write=False)
    return _update_overview(ov_path, _mutate)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--overview", type=Path, required=True)
    ap.add_argument("--files-root", type=Path, default=None)
    ap.add_argument("--draft-days", type=int, default=7)
    ap.add_argument("--task-days", type=int, default=14)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    print(json.dumps(run_dream_tidy(args.overview, args.files_root, args.draft_days, args.task_days, args.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
