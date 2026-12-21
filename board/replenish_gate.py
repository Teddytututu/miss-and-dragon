"""Pure-function trigger gate, candidate validation, and batch decision accounting."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
import re
from typing import AbstractSet, Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple


def saved_runway_threshold(overview: Mapping[str, Any]) -> int:
    """Use the owner's persisted valid integer, or the established 24-hour default."""
    settings = overview.get("settings")
    hours = settings.get("gpuRunwayAlertHours") if isinstance(settings, Mapping) else None
    return hours if type(hours) is int and 1 <= hours <= 336 else 24


def parse_iso_utc(raw: str) -> datetime:
    """Parse an ISO-8601 timestamp or bare date into a timezone-aware UTC datetime."""
    text = raw.strip().replace("Z", "+00:00")
    if "T" not in text and " " not in text:
        text = f"{text}T00:00:00+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _norm_dt(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _keyword_in_corpus(keyword: str, corpus: str) -> bool:
    """Use word-boundary matching for ASCII tokens to avoid substring false positives."""
    if re.fullmatch(r"[a-z0-9_.-]+", keyword):
        return re.search(rf"(?<![a-z0-9_]){re.escape(keyword)}(?![a-z0-9_])", corpus) is not None
    return keyword in corpus


def flatten_tree_archive(tree_archive: Sequence[Mapping[str, Any]]) -> Tuple[Set[str], Set[str]]:
    """Recursively flatten archived tree nodes into (archived_ids, archived_keywords)."""
    archived_ids: Set[str] = set()
    archived_kws: Set[str] = set()

    def _walk(nodes: Sequence[Any]) -> None:
        for node in nodes or ():
            if not isinstance(node, Mapping):
                continue
            for key in ("id", "path", "page"):
                val = node.get(key)
                if val and str(val).strip():
                    archived_ids.add(str(val).strip())
            for list_key in ("tasks", "reports"):
                for item in node.get(list_key) or ():
                    if isinstance(item, Mapping):
                        val = item.get("id") or item.get("path")
                    else:
                        val = item
                    if val and str(val).strip():
                        archived_ids.add(str(val).strip())
            for kw in (*(node.get("keywords") or ()), node.get("route_key", "")):
                cleaned = str(kw or "").strip().lower()
                if len(cleaned) >= 2:
                    archived_kws.add(cleaned)
            children = node.get("children")
            if isinstance(children, list):
                _walk(children)

    _walk(tree_archive)
    return archived_ids, archived_kws


@dataclass(frozen=True)
class TriggerVerdict:
    trigger: bool
    reason: str
    approved_pending_hours: float
    pending_review_notes: int


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    target_status: str  # "pending_review" | "staged" | "rejected"
    errors: Tuple[str, ...]


@dataclass(frozen=True)
class BatchDecisionResult:
    updated_note: Dict[str, Any]
    enqueued_tickets: List[Dict[str, Any]]
    archived_rejections: List[Dict[str, Any]]


def finite_nonnegative_hours(value: Any) -> float:
    """Accept historical numeric strings without treating invalid data as capacity."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0.0
    try:
        hours = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return hours if math.isfinite(hours) and hours >= 0 else 0.0


def should_trigger(
    tickets: Sequence[Mapping[str, Any]],
    todo_notes: Sequence[Mapping[str, Any]],
    now: datetime,
    threshold_hours: float = 24.0,
    max_pending_notes: int = 4,
    cooldown_until: Optional[str] = None,
    extra_approved_hours: float = 0.0,
) -> TriggerVerdict:
    """Dual-counter + stop-loss cooldown trigger (counts approved pending GPU hours only)."""
    now_utc = _norm_dt(now)
    ticket_hours = sum(
        finite_nonnegative_hours(t.get("gpu_hours", 0.0))
        for t in tickets
        if isinstance(t, Mapping) and t.get("approved") is True
        and t.get("status") == "pending"
    )
    # Finite individual values can still overflow when summed. Unknown total
    # capacity must never suppress the low-runway signal indefinitely.
    approved_hours = finite_nonnegative_hours(ticket_hours + finite_nonnegative_hours(extra_approved_hours))
    review_notes = sum(
        1
        for n in todo_notes
        if n.get("note_kind") in {"replenish_batch", "stop_loss"}
        and not n.get("done", False)
        and n.get("status", "pending_review") not in {"done", "archived", "rejected"}
    )
    if review_notes >= max_pending_notes:
        return TriggerVerdict(False, "wip_cap_reached", approved_hours, review_notes)

    cooldown_candidates: List[str] = [cooldown_until] if cooldown_until else []
    for n in todo_notes:
        if n.get("note_kind") == "stop_loss" and n.get("cooldown_until"):
            cooldown_candidates.append(str(n["cooldown_until"]))
    for raw_cd in cooldown_candidates:
        if parse_iso_utc(raw_cd) > now_utc:
            return TriggerVerdict(False, "stop_loss_cooldown", approved_hours, review_notes)

    if approved_hours >= threshold_hours:
        return TriggerVerdict(False, "sufficient_runway", approved_hours, review_notes)
    return TriggerVerdict(True, "low_runway", approved_hours, review_notes)


def _unfinished_ancestor_hops(
    parent_id: str, tickets_by_id: Mapping[str, Mapping[str, Any]]
) -> int:
    """Count unfinished ancestor hops (status != 'done') while guarding against cycles."""
    hops = 0
    cursor: Optional[str] = parent_id
    visited = set()
    while cursor and cursor not in visited:
        visited.add(cursor)
        node = tickets_by_id.get(cursor)
        if not node or node.get("status") == "done":
            break
        hops += 1
        if node.get("status") in {"staged", "pending_review"} or not node.get("approved", True):
            hops = max(hops, 2)
        cursor = node.get("parent_ticket_id")
    return hops


def validate_candidate(
    candidate: Mapping[str, Any],
    progress_lines: Sequence[Mapping[str, Any]],
    links: Sequence[Mapping[str, Any]],
    tree_archive: Sequence[Mapping[str, Any]],
    existing_tickets: Sequence[Mapping[str, Any]],
    max_vram_gb: float = 24.0,
    rejected_rules: Optional[Sequence[Mapping[str, Any]]] = None,
) -> ValidationResult:
    """Check auto_gpu scope, approved links, nested archive collisions, depth <= 1, and dry-run proof."""
    errors: List[str] = []
    proj_id = candidate.get("project_id")
    proj_title = candidate.get("project")
    matched_proj = next(
        (
            p for p in progress_lines
            if (proj_id and p.get("id") == proj_id)
            or (proj_title and (p.get("line") == proj_title or p.get("title") == proj_title))
        ),
        None,
    )
    if not matched_proj or matched_proj.get("auto_gpu") is not True:
        errors.append("project_not_auto_gpu")

    links_by_key: Dict[str, Mapping[str, Any]] = {}
    for lnk in links:
        for k in (lnk.get("id"), lnk.get("path")):
            if k:
                links_by_key[str(k)] = lnk
    cited_ids = [str(x) for x in candidate.get("cited_link_ids", [])]
    for lid in cited_ids:
        lnk = links_by_key.get(lid)
        if not lnk or lnk.get("approved") is not True or lnk.get("draft") is True:
            errors.append(f"unapproved_link:{lid}")

    archived_ids, archived_kws = flatten_tree_archive(tree_archive)
    items = list(candidate.get("items") or [])
    cand_ids = {str(candidate.get("id", "")), *cited_ids, *(str(i.get("item_id", "")) for i in items)}
    if (cand_ids - {""}) & archived_ids:
        errors.append("archived_id_collision")

    diff = candidate.get("diff_card") or {}
    corpus_parts = [
        str(candidate.get("short_title", "")),
        str(candidate.get("detail", "")),
        str(diff.get("hypothesis", "")),
        str(diff.get("changes", "")),
        *(str(i.get("label", "")) + " " + str(i.get("cmd", "")) for i in items),
        *(str(k) for i in items for k in i.get("keywords", [])),
    ]
    corpus = " ".join(corpus_parts).lower()
    for kw in sorted(archived_kws):
        if _keyword_in_corpus(kw, corpus):
            errors.append(f"archived_route_collision:{kw}")
            break

    if rejected_rules:
        try:
            from .cognitive_scheduler import matches_rejected_rule
        except ImportError:
            try:
                from cognitive_scheduler import matches_rejected_rule  # type: ignore[no-redef]
            except ImportError:
                matches_rejected_rule = None
        if matches_rejected_rule is not None:
            for rid in matches_rejected_rule(candidate, rejected_rules):
                errors.append(f"rejected_rule_collision:{rid}")
                break

    origin = candidate.get("origin", "agent")
    dep_kind = candidate.get("dependency_kind", "independent")
    target_status = "pending_review"
    if origin == "human" or dep_kind == "independent":
        target_status = "pending_review"
    elif origin == "agent" and dep_kind == "sequential":
        parent_id = candidate.get("parent_ticket_id")
        branch = candidate.get("branch_condition")
        tickets_by_id = {str(t["id"]): t for t in existing_tickets if "id" in t}
        parent = tickets_by_id.get(str(parent_id)) if parent_id else None
        if not parent or branch not in {"if_pass", "if_fail"}:
            errors.append("invalid_sequential_parent_or_branch")
        else:
            hops = _unfinished_ancestor_hops(str(parent_id), tickets_by_id)
            if hops > 1 or (int(parent.get("sequential_depth", 0)) >= 1 and parent.get("status") != "done"):
                errors.append("sequential_depth_exceeded")
            elif hops == 1:
                target_status = "staged"
    else:
        errors.append("invalid_origin_or_dependency")

    if not items:
        errors.append("empty_batch_items")
    for it in items:
        iid = str(it.get("item_id", "?"))
        if not str(it.get("cmd", "")).strip() or not str(it.get("cwd", "")).strip():
            errors.append(f"missing_cmd_or_cwd:{iid}")
        dr = it.get("dry_run") or {}
        vram = dr.get("est_vram_gb", 0.0)
        vram_ok = isinstance(vram, (int, float)) and not isinstance(vram, bool) and 0.0 < float(vram) <= max_vram_gb
        if not (
            dr.get("ok") is True
            and dr.get("deps_ok") is True
            and dr.get("paths_ok") is True
            and dr.get("write_ok") is True
            and vram_ok
        ):
            errors.append(f"dry_run_failed:{iid}")

    if errors:
        return ValidationResult(False, "rejected", tuple(errors))
    return ValidationResult(True, target_status, ())


def apply_batch_decision(
    note: Mapping[str, Any],
    approved_item_ids: AbstractSet[str],
    reject_reasons: Mapping[str, str],
    decided_at: datetime,
    default_reject_reason: str = "",
) -> BatchDecisionResult:
    """Resolve human batch sign-off: approved items enqueue as pending; rejected items archive."""
    if note.get("note_kind") != "replenish_batch":
        raise ValueError("unsupported_note_kind")
    ts_iso = _norm_dt(decided_at).isoformat()
    updated_items: List[Dict[str, Any]] = []
    enqueued: List[Dict[str, Any]] = []
    archived: List[Dict[str, Any]] = []

    for raw_item in note.get("items", []):
        item = dict(raw_item)
        iid = str(item["item_id"])
        if iid in approved_item_ids:
            item.update({"checked": True, "status": "approved", "reject_reason": None})
            enqueued.append({
                "id": iid,
                "title": item["label"],
                "project_id": note.get("project_id"),
                "project": note.get("project"),
                "cmd": item["cmd"],
                "cwd": item["cwd"],
                "gpu_hours": float(item["gpu_hours"]),
                "approved": True,
                "status": "pending",
                "approved_at": ts_iso,
            })
        else:
            reason = (reject_reasons.get(iid) or default_reject_reason).strip()
            if not reason:
                raise ValueError(f"missing_reject_reason:{iid}")
            item.update({"checked": False, "status": "rejected", "reject_reason": reason})
            archived.append({
                "id": iid,
                "title": item["label"],
                "keywords": list(item.get("keywords") or []),
                "reason": reason,
                "archived_at": ts_iso,
                "source": "replenish_reject",
            })
        updated_items.append(item)

    updated_note = dict(note)
    updated_note.update({"status": "done", "done": True, "decided_at": ts_iso, "items": updated_items})
    return BatchDecisionResult(updated_note, enqueued, archived)
