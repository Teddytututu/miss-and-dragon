"""Rolling atomic idle-GPU ring buffer feeding detect_idle_anomaly."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any, Dict, List, Mapping, Optional

try:
    from .idle_anomaly import detect_idle_anomaly
except ImportError:
    from idle_anomaly import detect_idle_anomaly  # type: ignore[no-redef]


def _ts_epoch(raw: str) -> float:
    dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def record_and_check_idle(
    history_path: str | os.PathLike[str],
    snapshot: Mapping[str, Any],
    approved_pending_count: int,
    max_entries: int = 20,
    min_idle_seconds: int = 300,
    max_gap_seconds: int = 180,
) -> Optional[str]:
    """Append a fresh non-stale GPU snapshot and return an anomaly banner when continuously idle."""
    if not isinstance(snapshot, Mapping) or bool(snapshot.get("stale")):
        return None
    obs = str(snapshot.get("observed_at") or "").strip()
    rows = snapshot.get("rows")
    if not obs or not isinstance(rows, list) or not rows:
        return None
    try:
        _ts_epoch(obs)
    except ValueError:
        return None

    path = Path(history_path)
    history: List[Dict[str, Any]] = []
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                history = [x for x in loaded if isinstance(x, dict) and x.get("ts")]
        except (OSError, ValueError):
            history = []

    free_ids = sorted({
        int(r["card"])
        for r in rows
        if isinstance(r, Mapping) and "card" in r and r.get("state") == "idle"
    })
    by_ts = {str(x["ts"]): x for x in history}
    by_ts[obs] = {"ts": obs, "free_gpu_ids": free_ids}
    entries = sorted(by_ts.values(), key=lambda x: _ts_epoch(str(x["ts"])))[-max(1, int(max_entries)):]

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(entries, fh, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)

    return detect_idle_anomaly(entries, approved_pending_count, min_idle_seconds, max_gap_seconds)
