"""HTTP handlers (pure dict transforms) for batch sticky-note sign-off and Dreaming archive."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .replenish_gate import apply_batch_decision


def _find_note_index(todos: List[Dict[str, Any]], note_id: str) -> int:
    if not note_id:
        return -1
    for i, note in enumerate(todos):
        if isinstance(note, dict) and note_id in {str(note.get("id") or ""), str(note.get("note_id") or "")}:
            return i
    return -1


def handle_todo_batch_decide(
    overview: Dict[str, Any],
    payload: Any,
    tickets: Optional[List[Dict[str, Any]]] = None,
    now: Optional[datetime] = None,
) -> Tuple[int, Dict[str, Any]]:
    """POST /api/todo/batch-decide: approve/reject replenish_batch items or acknowledge stop_loss."""
    if not isinstance(payload, Mapping):
        return 400, {"ok": False, "error": "invalid_payload"}
    ts = now or datetime.now(timezone.utc)
    note_id = str(payload.get("note_id") or "").strip()
    todos = overview.setdefault("todo", [])
    idx = _find_note_index(todos, note_id)
    if idx < 0:
        return 404, {"ok": False, "error": "note_not_found"}

    note = todos[idx]
    if note.get("note_kind") == "stop_loss":
        updated = {**note, "status": "done", "done": True, "decided_at": ts.isoformat()}
        todos.pop(idx)
        overview.setdefault("todo_done", []).append(updated)
        if updated.get("cooldown_until"):
            overview["replenish_cooldown_until"] = str(updated["cooldown_until"])
        return 200, {"ok": True, "note_id": note_id, "cooldown_until": updated.get("cooldown_until")}

    raw_approved = payload.get("approved_item_ids", [])
    raw_reasons = payload.get("reject_reasons", {})
    if not isinstance(raw_approved, list) or not isinstance(raw_reasons, dict):
        return 400, {"ok": False, "error": "invalid_payload"}

    try:
        res = apply_batch_decision(
            note=note,
            approved_item_ids={str(x) for x in raw_approved},
            reject_reasons={str(k): str(v) for k, v in raw_reasons.items()},
            decided_at=ts,
            default_reject_reason=str(payload.get("default_reject_reason") or ""),
        )
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}

    todos.pop(idx)
    overview.setdefault("todo_done", []).append(res.updated_note)
    ticket_list = tickets if tickets is not None else overview.setdefault("tickets", [])
    existing_tids = {str(t.get("id") or t.get("task") or "") for t in ticket_list}
    for ticket in res.enqueued_tickets:
        if ticket["id"] not in existing_tids:
            ticket_list.append({**ticket, "task": ticket["id"]})
            existing_tids.add(ticket["id"])
    overview.setdefault("tree_archive", []).extend(res.archived_rejections)
    return 200, {"ok": True, "enqueued": len(res.enqueued_tickets), "rejected": len(res.archived_rejections)}


def handle_todo_tidy_archive(
    overview: Dict[str, Any],
    payload: Any,
    now: Optional[datetime] = None,
) -> Tuple[int, Dict[str, Any]]:
    """POST /api/todo/tidy-archive: non-destructively mark selected stale links/tasks archived and log to tree_archive."""
    if not isinstance(payload, Mapping):
        return 400, {"ok": False, "error": "invalid_payload"}
    ts_iso = (now or datetime.now(timezone.utc)).isoformat()
    note_id = str(payload.get("note_id") or "").strip()
    raw_ids = payload.get("item_ids", [])
    if not isinstance(raw_ids, list):
        return 400, {"ok": False, "error": "invalid_item_ids"}

    todos = overview.setdefault("todo", [])
    idx = _find_note_index(todos, note_id)
    if idx < 0:
        return 404, {"ok": False, "error": "note_not_found"}
    if todos[idx].get("note_kind") != "dream_tidy":
        return 400, {"ok": False, "error": "unsupported_note_kind"}

    target_ids = {str(x).strip() for x in raw_ids if str(x).strip()}
    archive = overview.setdefault("tree_archive", [])
    arch_keys = {str(a.get("id") or a.get("path") or "") for a in archive}
    archived_ids: List[str] = []
    skipped_ids: List[str] = []

    def _task_active(task: Mapping[str, Any]) -> bool:
        st = str(task.get("status") or "").strip().lower()
        return st in {"running", "doing", "in_progress", "active"} or bool(
            isinstance(st, str) and "/" in st and st.split("/", 1)[0].strip().isdigit()
        )

    matched_links = set()
    updated_links = []
    for lnk in overview.get("links", []):
        lkey = str(lnk.get("id") or lnk.get("path") or "") if isinstance(lnk, dict) else ""
        if lkey and lkey in target_ids:
            matched_links.add(lkey)
            if lnk.get("approved") is True and not lnk.get("draft"):
                skipped_ids.append(lkey)
                updated_links.append(lnk)
                continue
            marked = {**lnk, "archived": True, "archived_at": ts_iso}
            updated_links.append(marked)
            archived_ids.append(lkey)
            if lkey not in arch_keys:
                archive.append({**marked, "id": lkey, "source": "dream_tidy"})
                arch_keys.add(lkey)
        else:
            updated_links.append(lnk)

    matched_tasks = set()
    updated_tasks = []
    for tsk in overview.get("tasks", []):
        tkey = str(tsk.get("id") or tsk.get("task") or "") if isinstance(tsk, dict) else ""
        if tkey and tkey in target_ids:
            matched_tasks.add(tkey)
            if _task_active(tsk):
                skipped_ids.append(tkey)
                updated_tasks.append(tsk)
                continue
            marked = {**tsk, "status": "archived", "archived": True, "archived_at": ts_iso}
            updated_tasks.append(marked)
            archived_ids.append(tkey)
            if tkey not in arch_keys:
                archive.append({**marked, "id": tkey, "source": "dream_tidy"})
                arch_keys.add(tkey)
        else:
            updated_tasks.append(tsk)

    for tid in target_ids:
        if tid not in matched_links and tid not in matched_tasks and tid not in skipped_ids:
            skipped_ids.append(tid)

    if target_ids and not archived_ids and skipped_ids:
        return 409, {
            "ok": False,
            "error": "All selected items were already approved, resumed, or moved.",
            "skipped_ids": list(dict.fromkeys(skipped_ids)),
        }

    if "links" in overview:
        overview["links"] = updated_links
    if "tasks" in overview:
        overview["tasks"] = updated_tasks

    note = todos.pop(idx)
    note_items = [
        {**it, "checked": str(it.get("item_id") or "") in archived_ids}
        for it in note.get("items", [])
    ]
    overview.setdefault("todo_done", []).append(
        {**note, "items": note_items, "status": "done", "done": True, "decided_at": ts_iso}
    )
    return 200, {"ok": True, "archived_ids": list(dict.fromkeys(archived_ids)), "skipped_ids": list(dict.fromkeys(skipped_ids))}
