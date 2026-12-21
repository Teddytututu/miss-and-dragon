"""Read-only interactive system topology view and local disk probe.

No import-time config reads, listener, subprocess, SSH, or writes.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any, Dict, Optional

CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)
FALLBACK_HTML = (
    b"<!doctype html><html lang='en'><meta charset='utf-8'>"
    b"<title>System Topology</title><main id='topology-app'></main></html>"
)

_KEY_FILES = (
    "overview.json",
    "board.md",
    "attachments/state.json",
    "attachments/discussion/main.jsonl",
    "attachments/resource-plan.json",
    "attachments/gpu_idle_ring.json",
    "attachments/human_cognition.json",
    "collab-providers.json",
)


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _file_stat(root: Path, rel: str, now_ts: float) -> Dict[str, Any]:
    path = root / rel
    try:
        st = path.stat()
    except OSError:
        return {"exists": False, "bytes": 0, "mtime_iso": None, "age_seconds": None}
    mtime_iso = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
    return {
        "exists": path.is_file(),
        "bytes": int(st.st_size),
        "mtime_iso": mtime_iso,
        "age_seconds": max(0, int(round(now_ts - st.st_mtime))),
    }


def _count_items(value: Any) -> int:
    if isinstance(value, (list, dict)):
        return len(value)
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def live_snapshot(root: os.PathLike[str] | str) -> Dict[str, Any]:
    """Pure local read-only snapshot for the interactive topology inspector."""
    base = Path(root)
    now_ts = time.time()
    now_iso = datetime.fromtimestamp(now_ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")

    files = {rel: _file_stat(base, rel, now_ts) for rel in _KEY_FILES}
    ov = _read_json(base / "overview.json") or {}
    projects = [p for p in (ov.get("progress_lines") or []) if isinstance(p, dict)]
    links = [l for l in (ov.get("links") or []) if isinstance(l, dict) and not l.get("archived")]
    tickets = [t for t in (ov.get("tickets") or []) if isinstance(t, dict)]

    overview_counts = {
        "todo": len(ov.get("todo") or []),
        "todo_done": len(ov.get("todo_done") or []),
        "projects_total": len(projects),
        "projects_auto_gpu": sum(1 for p in projects if p.get("auto_gpu") is True),
        "links_approved": sum(1 for l in links if l.get("approved") is True and not l.get("draft")),
        "links_draft": sum(1 for l in links if not (l.get("approved") is True and not l.get("draft"))),
        "tree_archive": len(ov.get("tree_archive") or []),
        "tickets_pending": sum(1 for t in tickets if t.get("approved") is True and t.get("status") == "pending"),
    }

    rp = _read_json(base / "attachments/resource-plan.json") or {}
    jobs = rp.get("jobs") if isinstance(rp.get("jobs"), list) else []
    q_running = sum(1 for j in jobs if isinstance(j, dict) and j.get("state") == "running")
    q_pending = sum(1 for j in jobs if isinstance(j, dict) and j.get("state") in {"queued", "pending"})
    q_hours = 0.0
    for t in tickets:
        if t.get("approved") is True and t.get("status") == "pending":
            try:
                q_hours += max(0.0, float(t.get("gpu_hours") or 0.0))
            except (TypeError, ValueError):
                pass
    queue_summary = {
        "plan_jobs": len(jobs),
        "running": q_running,
        "pending": q_pending,
        "registered_tickets": sum(1 for t in tickets if t.get("approved") is True and t.get("status") in {"pending", "submitted"}),
        "approved_pending_hours": round(q_hours, 2),
        "tasks_tracked": _count_items((_read_json(base / "attachments/state.json") or {}).get("tasks")),
    }

    cog_path = base / "attachments/human_cognition.json"
    if not cog_path.is_file() and (base / "human_cognition.json").is_file():
        cog_path = base / "human_cognition.json"
    cog_raw = _read_json(cog_path) or {}
    cognition_summary = {
        "exists": cog_path.is_file(),
        "anchors": len(cog_raw.get("anchors") or {}) if isinstance(cog_raw.get("anchors"), dict) else 0,
        "rejected_rules": len(cog_raw.get("rejected_rules") or []) if isinstance(cog_raw.get("rejected_rules"), list) else 0,
        "unsynced_deltas": len(cog_raw.get("unsynced_deltas") or []) if isinstance(cog_raw.get("unsynced_deltas"), list) else 0,
        "scheduled_slots": len(cog_raw.get("scheduled_slots") or []) if isinstance(cog_raw.get("scheduled_slots"), list) else 0,
    }

    cfg_raw = _read_json(base / "collab-providers.json") or {}
    orchestrator = {
        "enabled": cfg_raw.get("enabled") is True,
        "max_daily_runs": cfg_raw.get("max_daily_runs"),
    }

    return {
        "generated_at": now_iso,
        "files": files,
        "overview_counts": overview_counts,
        "queue_summary": queue_summary,
        "cognition_summary": cognition_summary,
        "orchestrator": orchestrator,
    }


def _read_page(assets: Path) -> bytes:
    page = assets / "topology.html"
    try:
        if page.is_file():
            return page.read_bytes()
    except OSError:
        pass
    return FALLBACK_HTML


def dispatch(handler: Any, root: os.PathLike[str] | str, assets: os.PathLike[str] | str, route: str) -> bool:
    if route != "/topology" and not route.startswith("/topology/"):
        return False
    if handler.command not in {"GET", "HEAD"}:
        handler.respond(405, {"error": "Topology view is read-only"})
        return True
    if route == "/topology":
        handler.send_response(303)
        handler.send_header("Location", "/topology/")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    if route == "/topology/api/live":
        handler.respond(200, live_snapshot(root))
        return True
    if route == "/topology/":
        handler.respond(
            200,
            _read_page(Path(assets)),
            "text/html; charset=utf-8",
            headers=[("Content-Security-Policy", CSP)],
        )
        return True
    handler.respond(404, {"error": "Select a valid topology endpoint"})
    return True
