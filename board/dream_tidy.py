"""Pure-function weekly Dreaming scanner for stale draft reports and idle tasks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .replenish_gate import parse_iso_utc


@dataclass(frozen=True)
class StaleItem:
    item_id: str
    target_kind: str  # "draft_link" | "stale_task"
    title: str
    age_days: float


def collect_stale_items(
    overview: Mapping[str, Any],
    now: datetime,
    draft_days: int = 7,
    task_days: int = 14,
    link_mtime: Optional[Callable[[str], Optional[datetime]]] = None,
) -> List[StaleItem]:
    """Find unapproved draft links older than draft_days and non-blocking tasks older than task_days."""
    now_utc = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    stale: List[StaleItem] = []

    for lnk in overview.get("links", []):
        if lnk.get("archived") is True:
            continue
        is_draft = lnk.get("draft") is True or lnk.get("approved") is not True
        key = lnk.get("id") or lnk.get("path")
        if not is_draft or not key:
            continue
        raw_ts = lnk.get("updated_at") or lnk.get("created_at") or lnk.get("date")
        item_dt: Optional[datetime] = parse_iso_utc(str(raw_ts)) if raw_ts else None
        if item_dt is None and link_mtime is not None and lnk.get("path"):
            fallback = link_mtime(str(lnk["path"]))
            if fallback is not None:
                item_dt = fallback if fallback.tzinfo is not None else fallback.replace(tzinfo=timezone.utc)
        if item_dt is None:
            continue
        age = (now_utc - item_dt).total_seconds() / 86400.0
        if age > float(draft_days):
            stale.append(StaleItem(str(key), "draft_link", str(lnk.get("title") or key), round(age, 1)))

    inactive_statuses = {"done", "archived", "cancelled", "running"}
    for task in overview.get("tasks", []):
        if task.get("status") in inactive_statuses:
            continue
        if task.get("blocking") is True or bool(task.get("blocks")):
            continue
        raw_ts = task.get("updated_at") or task.get("created_at")
        if not raw_ts or "id" not in task:
            continue
        age = (now_utc - parse_iso_utc(str(raw_ts))).total_seconds() / 86400.0
        if age > float(task_days):
            stale.append(StaleItem(str(task["id"]), "stale_task", str(task.get("title", task["id"])), round(age, 1)))

    return sorted(stale, key=lambda x: (-x.age_days, x.item_id))


def build_tidy_note(
    stale_items: Sequence[StaleItem],
    now: datetime,
    note_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return a checklist dream_tidy sticky note, or None when nothing is stale."""
    if not stale_items:
        return None
    now_utc = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    nid = note_id or f"todo-{now_utc.strftime('%Y%m%d')}-dt01"
    draft_cnt = sum(1 for x in stale_items if x.target_kind == "draft_link")
    task_cnt = sum(1 for x in stale_items if x.target_kind == "stale_task")

    return {
        "id": nid,
        "note_kind": "dream_tidy",
        "status": "pending_review",
        "generated_at": now_utc.isoformat(),
        "project": "看板维护",
        "short_title": f"周日看板瘦身：清理 {len(stale_items)} 项陈旧草稿与搁置任务",
        "what": "勾选确认需移入归档区的过期草稿与长期未更新任务",
        "brief": f"检出未验收陈旧草稿 {draft_cnt} 份、长期无更新非阻塞任务 {task_cnt} 项。",
        "detail": "确认归档后统一迁入 tree_archive，后续自动补票将跳过已归档路线。",
        "why": "维持结果树与任务清单高信噪比，避免过期信息干扰检索。",
        "how": "默认全选陈旧项；仍需保留的条目取消勾选后确认。",
        "when": "每周日定期巡检生成",
        "decision": ["归档所选条目至 tree_archive", "全部保留"],
        "copy_ref": f"[#{nid} | dream_tidy | 周日看板瘦身]",
        "items": [
            {
                "item_id": x.item_id,
                "target_kind": x.target_kind,
                "label": f"{x.title}（已滞留 {x.age_days} 天）",
                "age_days": x.age_days,
                "checked": True,
                "archive_target": "tree_archive",
            }
            for x in stale_items
        ],
    }
