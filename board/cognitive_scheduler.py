"""Deterministic human-cognition anchor & briefing-slot scheduler (pure stdlib).

Tracks three concrete backend artifacts without calling any LLM:
1. anchors: latest owner-approved report, ticket IDs, and focus timestamp per project.
2. rejected_rules: owner rejection reasons & keywords used to filter future auto-proposals.
3. unsynced_deltas / scheduled_slots: newly delivered work queued for quiet,
   dependency-ordered, same-project-batched briefing windows.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = "human_cognition.v1"
MAX_REJECTED_RULES = 200
MAX_UNSYNCED_DELTAS = 120
_STOP_WORDS = {
    "不", "不要", "不需要", "暂不", "先不", "还是", "觉得", "可以", "这个", "那个", "一下",
    "没有", "因为", "所以", "已经", "我们", "你们", "他们", "需要", "继续", "改成", "去掉",
    "删除", "取消", "跳过", "保留", "全部", "部分", "重复", "提议", "理由", "实验", "参数",
    "the", "and", "for", "with", "that", "this", "from", "skip", "keep", "reason", "experiment",
}


def _now_iso(now: Optional[datetime] = None) -> str:
    dt = now if isinstance(now, datetime) else datetime.now().astimezone()
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.isoformat(timespec="seconds")


def state_path(root: os.PathLike[str] | str) -> Path:
    base = Path(root)
    preferred = base / "attachments" / "human_cognition.json"
    legacy = base / "human_cognition.json"
    if not preferred.exists() and legacy.is_file():
        return legacy
    return preferred


def _overview_path(root: os.PathLike[str] | str) -> Path:
    return Path(root) / "overview.json"


def _update_cognition(root: os.PathLike[str] | str, transform: Callable[[Dict[str, Any]], Any]) -> Dict[str, Any]:
    base = Path(root)
    path = state_path(base)

    def _wrap(cur: Dict[str, Any]) -> Dict[str, Any]:
        cur.setdefault("schema", SCHEMA_VERSION)
        cur.setdefault("anchors", {})
        cur.setdefault("rejected_rules", [])
        cur.setdefault("unsynced_deltas", [])
        cur.setdefault("scheduled_slots", [])
        transform(cur)
        return cur

    try:
        from . import storage as _st  # type: ignore[import-not-found]
    except ImportError:
        try:
            import storage as _st  # type: ignore[no-redef]
        except ImportError:
            _st = None
    if _st is not None and hasattr(_st, "locked") and hasattr(_st, "read") and hasattr(_st, "write"):
        with _st.locked(base):
            cur = _st.read(path, {})
            if not isinstance(cur, dict):
                cur = {}
            _wrap(cur)
            _st.write(path, cur)
            return cur
    path.parent.mkdir(parents=True, exist_ok=True)
    cur = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    if not isinstance(cur, dict):
        cur = {}
    _wrap(cur)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return cur


def load_state(root: os.PathLike[str] | str) -> Dict[str, Any]:
    path = state_path(root)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "schema": raw.get("schema") or SCHEMA_VERSION,
        "anchors": dict(raw.get("anchors") or {}) if isinstance(raw.get("anchors"), dict) else {},
        "rejected_rules": list(raw.get("rejected_rules") or []) if isinstance(raw.get("rejected_rules"), list) else [],
        "unsynced_deltas": list(raw.get("unsynced_deltas") or []) if isinstance(raw.get("unsynced_deltas"), list) else [],
        "scheduled_slots": list(raw.get("scheduled_slots") or []) if isinstance(raw.get("scheduled_slots"), list) else [],
    }


def _read_project_lines(root: os.PathLike[str] | str) -> List[Mapping[str, Any]]:
    ov_path = _overview_path(root)
    try:
        ov = json.loads(ov_path.read_text(encoding="utf-8-sig")) if ov_path.is_file() else {}
    except (OSError, ValueError):
        return []
    if not isinstance(ov, dict):
        return []
    return [p for p in (ov.get("progress_lines") or []) if isinstance(p, Mapping)]


def _norm_project_id(
    project_id: str = "",
    title: str = "",
    path: str = "",
    project_lines: Sequence[Mapping[str, Any]] = (),
) -> str:
    pid = str(project_id or "").strip()
    if pid:
        return pid
    blob = f"{path} {title}".lower()
    for p in project_lines or ():
        if not isinstance(p, Mapping):
            continue
        cand_id = str(p.get("id") or "").strip()
        label = str(p.get("title") or p.get("line") or "").strip()
        if (cand_id and cand_id.lower() in blob) or (label and label.lower() in blob):
            if cand_id:
                return cand_id
            return "proj_" + hashlib.sha256(label.encode("utf-8")).hexdigest()[:8]
    return "proj_general"


def extract_keywords(reason: str, extra: Iterable[str] = ()) -> List[str]:
    out: List[str] = []
    seen = set()
    for raw in extra:
        tok = str(raw or "").strip()
        if len(tok) >= 2 and tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.eE+-]{1,32}|[\u4e00-\u9fff]{2,8}", str(reason or "")):
        low = tok.lower()
        if low in _STOP_WORDS or low in seen or len(tok) < 2:
            continue
        seen.add(low)
        out.append(tok)
        if len(out) >= 12:
            break
    return out


def _kw_hit(keyword: str, corpus: str) -> bool:
    kw = str(keyword or "").strip().lower()
    if len(kw) < 2 or not corpus:
        return False
    if re.fullmatch(r"[a-z0-9_.-]+", kw):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", corpus))
    return kw in corpus


def matches_rejected_rule(
    candidate: Mapping[str, Any],
    rejected_rules: Optional[Sequence[Mapping[str, Any]]],
) -> List[str]:
    if not rejected_rules:
        return []
    diff = candidate.get("diff_card") if isinstance(candidate.get("diff_card"), Mapping) else {}
    items = list(candidate.get("items") or [])
    cand_ids = {str(candidate.get("id") or "")} | {str(i.get("item_id") or "") for i in items if isinstance(i, Mapping)}
    cand_ids.discard("")
    corpus = " ".join([
        str(candidate.get("short_title") or ""),
        str(candidate.get("detail") or ""),
        str(diff.get("hypothesis") or ""),
        str(diff.get("changes") or ""),
        *(str(i.get("label") or "") + " " + str(i.get("cmd") or "") for i in items if isinstance(i, Mapping)),
        *(str(k) for i in items if isinstance(i, Mapping) for k in (i.get("keywords") or [])),
    ]).lower()
    proj_id = str(candidate.get("project_id") or "").strip()
    hits: List[str] = []
    for rule in rejected_rules:
        if not isinstance(rule, Mapping):
            continue
        rproj = str(rule.get("project_id") or "").strip()
        if rproj and proj_id and rproj != proj_id:
            continue
        rid = str(rule.get("id") or "rule")
        r_items = {str(x) for x in (rule.get("item_ids") or []) if x}
        if cand_ids & r_items:
            hits.append(rid)
            continue
        for kw in (rule.get("keywords") or []):
            if _kw_hit(str(kw), corpus):
                hits.append(rid)
                break
    return hits


def record_approval(
    root: os.PathLike[str] | str,
    *,
    path: str = "",
    title: str = "",
    project_id: str = "",
    ticket_ids: Iterable[str] = (),
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    ts = _now_iso(now)
    lines = () if project_id else _read_project_lines(root)
    pid = _norm_project_id(project_id, title=title, path=path, project_lines=lines)
    norm_path = str(path or "").strip()
    tids = [str(t).strip() for t in ticket_ids if str(t).strip()]

    def _mutate(cur: Dict[str, Any]) -> None:
        anc = cur["anchors"].setdefault(pid, {})
        if norm_path:
            anc["last_approved_path"] = norm_path
        if title:
            anc["last_approved_title"] = str(title).strip()[:160]
        anc["last_approved_at"] = ts
        if tids:
            known = list(dict.fromkeys([*(anc.get("approved_ticket_ids") or []), *tids]))
            anc["approved_ticket_ids"] = known[-60:]
        if norm_path:
            cur["unsynced_deltas"] = [
                d for d in cur["unsynced_deltas"]
                if isinstance(d, dict) and str(d.get("path") or "").strip() != norm_path
            ]

    return _update_cognition(root, _mutate)


def record_rejection(
    root: os.PathLike[str] | str,
    *,
    project_id: str = "",
    reason: str = "",
    keywords: Iterable[str] = (),
    item_ids: Iterable[str] = (),
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    reason_clean = str(reason or "").strip()
    iids = [str(x).strip() for x in item_ids if str(x).strip()]
    kws = extract_keywords(reason_clean, keywords)
    if not reason_clean and not kws and not iids:
        return load_state(root)
    ts = _now_iso(now)
    pid = str(project_id or "").strip()
    sig = hashlib.sha256(json.dumps([pid, reason_clean.lower(), sorted(kws), sorted(iids)], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    rid = f"rej_{sig}"

    def _mutate(cur: Dict[str, Any]) -> None:
        rules = [r for r in cur["rejected_rules"] if isinstance(r, dict) and r.get("id") != rid]
        rules.append({
            "id": rid,
            "project_id": pid,
            "reason": reason_clean[:240],
            "keywords": kws,
            "item_ids": iids,
            "recorded_at": ts,
        })
        cur["rejected_rules"] = rules[-MAX_REJECTED_RULES:]

    return _update_cognition(root, _mutate)


def record_focus(
    root: os.PathLike[str] | str,
    *,
    text: str = "",
    project_lines: Sequence[Mapping[str, Any]] = (),
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        return load_state(root)
    low = raw.lower()
    lines = project_lines if project_lines else _read_project_lines(root)
    matched_pids: List[str] = []
    for p in lines:
        if not isinstance(p, Mapping):
            continue
        title = str(p.get("title") or p.get("line") or "").strip()
        pid = str(p.get("id") or "").strip()
        if (title and title.lower() in low) or (pid and pid.lower() in low):
            matched_pids.append(pid or _norm_project_id(title=title, project_lines=lines))
    if not matched_pids:
        return load_state(root)
    ts = _now_iso(now)

    def _mutate(cur: Dict[str, Any]) -> None:
        for pid in dict.fromkeys(matched_pids):
            anc = cur["anchors"].setdefault(pid, {})
            anc["last_focus_at"] = ts

    return _update_cognition(root, _mutate)


def enqueue_delta(
    root: os.PathLike[str] | str,
    *,
    path: str,
    title: str,
    project_id: str = "",
    change_note: str = "",
    est_min: int = 8,
    blocks_gpu: bool = False,
    prereq_ids: Iterable[str] = (),
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    norm_path = str(path or "").strip()
    if not norm_path:
        return load_state(root)
    ts = _now_iso(now)
    lines = () if project_id else _read_project_lines(root)
    pid = _norm_project_id(project_id, title=title, path=norm_path, project_lines=lines)
    did = "d_" + hashlib.sha256(norm_path.encode("utf-8")).hexdigest()[:12]
    est = max(2, min(60, int(est_min or 8)))
    prereqs = [str(x).strip() for x in prereq_ids if str(x).strip()]

    def _mutate(cur: Dict[str, Any]) -> None:
        anc = cur["anchors"].get(pid) or {}
        if anc.get("last_approved_path") == norm_path:
            return
        deltas = [d for d in cur["unsynced_deltas"] if isinstance(d, dict) and d.get("delta_id") != did and d.get("path") != norm_path]
        deltas.append({
            "delta_id": did,
            "project_id": pid,
            "path": norm_path,
            "title": str(title or Path(norm_path).name).strip()[:160],
            "baseline_anchor": str(anc.get("last_approved_title") or anc.get("last_approved_path") or "initial")[:140],
            "change_note": str(change_note or "").strip()[:240],
            "est_min": est,
            "blocks_gpu": bool(blocks_gpu),
            "prereq_ids": prereqs,
            "created_at": ts,
        })
        cur["unsynced_deltas"] = deltas[-MAX_UNSYNCED_DELTAS:]

    return _update_cognition(root, _mutate)


def _window_overlaps_schedule(day_entry: Mapping[str, Any], start_hm: str, end_hm: str) -> bool:
    def _mins(hm: str) -> Optional[int]:
        m = re.match(r"^(\d{1,2}):(\d{2})$", hm.strip())
        return int(m.group(1)) * 60 + int(m.group(2)) if m else None

    ws, we = _mins(start_hm), _mins(end_hm)
    if ws is None or we is None:
        return False
    for it in (day_entry.get("items") or []):
        if not isinstance(it, Mapping):
            continue
        rng = str(it.get("time") or "")
        m = re.match(r"\s*(\d{1,2}:\d{2})\s*[–\-~]\s*(\d{1,2}:\d{2})", rng)
        if not m:
            continue
        is_, ie_ = _mins(m.group(1)), _mins(m.group(2))
        if is_ is not None and ie_ is not None and max(ws, is_) < min(we, ie_):
            return True
    return False


def _pick_free_window(schedule_days: Sequence[Mapping[str, Any]], mm_dd: str, default_window: Tuple[str, str]) -> Tuple[str, str]:
    day = next((d for d in schedule_days if isinstance(d, Mapping) and mm_dd in str(d.get("date") or "")), None)
    if not day:
        return default_window
    candidates = [default_window, ("19:30", "19:50"), ("21:00", "21:20"), ("16:30", "16:50"), ("10:30", "10:50")]
    for st, ed in candidates:
        if not _window_overlaps_schedule(day, st, ed):
            return st, ed
    return default_window


def pack_briefing_slots(
    cognition_state: Mapping[str, Any],
    schedule_days: Sequence[Mapping[str, Any]] = (),
    *,
    now: Optional[datetime] = None,
    budget_min: int = 20,
    max_items: int = 3,
    default_window: Tuple[str, str] = ("20:00", "20:20"),
) -> List[Dict[str, Any]]:
    """Pack unsynced deltas respecting prerequisites, GPU priority, and same-project batching."""
    base_dt = now if isinstance(now, datetime) else datetime.now().astimezone()
    if base_dt.tzinfo is None:
        base_dt = base_dt.astimezone()
    pool = [dict(d) for d in (cognition_state.get("unsynced_deltas") or []) if isinstance(d, Mapping)]
    if not pool:
        return []
    remaining = list(pool)
    slots: List[Dict[str, Any]] = []
    day_offset = 0
    while remaining and day_offset < 14:
        rem_ids = {str(x.get("delta_id") or "") for x in remaining}
        ready = [d for d in remaining if not (set(d.get("prereq_ids") or []) & rem_ids)]
        if not ready:
            ready = [sorted(remaining, key=lambda d: str(d.get("created_at") or ""))[0]]
        ready.sort(key=lambda d: (not bool(d.get("blocks_gpu")), str(d.get("project_id") or ""), str(d.get("created_at") or "")))
        chosen: List[Dict[str, Any]] = []
        used_min = 0
        lead_proj = str(ready[0].get("project_id") or "")
        ordered_candidates = sorted(
            ready,
            key=lambda d: (str(d.get("project_id") or "") != lead_proj, not bool(d.get("blocks_gpu")), str(d.get("created_at") or "")),
        )
        for cand in ordered_candidates:
            if len(chosen) >= max_items:
                break
            est = max(1, int(cand.get("est_min") or 8))
            if chosen and used_min + est > budget_min:
                continue
            chosen.append(cand)
            used_min += est
        if not chosen:
            chosen = [ready[0]]
            used_min = int(ready[0].get("est_min") or 8)
        slot_date = (base_dt + timedelta(days=day_offset)).strftime("%Y-%m-%d")
        mm_dd = (base_dt + timedelta(days=day_offset)).strftime("%m-%d")
        st, ed = _pick_free_window(schedule_days, mm_dd, default_window)
        slots.append({
            "slot_id": f"slot_{slot_date.replace('-', '')}_{st.replace(':', '')}",
            "date": slot_date,
            "start": st,
            "end": ed,
            "budget_min": budget_min,
            "used_min": used_min,
            "max_items": max_items,
            "primary_project": lead_proj,
            "items": chosen,
        })
        chosen_ids = {str(x.get("delta_id") or "") for x in chosen}
        remaining = [d for d in remaining if str(d.get("delta_id") or "") not in chosen_ids]
        day_offset += 1
    return slots


def sync_and_pack(root: os.PathLike[str] | str, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Reconcile approved links out of unsynced_deltas and recompute scheduled_slots."""
    ov_path = _overview_path(root)
    try:
        ov = json.loads(ov_path.read_text(encoding="utf-8-sig")) if ov_path.is_file() else {}
    except (OSError, ValueError):
        ov = {}
    if not isinstance(ov, dict):
        ov = {}
    approved_paths = {
        str(l.get("path") or "").strip()
        for l in (ov.get("links") or [])
        if isinstance(l, Mapping) and l.get("approved") is True and not l.get("draft")
    }
    approved_paths.discard("")
    schedule_days = [d for d in (ov.get("schedule") or []) if isinstance(d, Mapping)]

    def _mutate(cur: Dict[str, Any]) -> None:
        if approved_paths:
            cur["unsynced_deltas"] = [
                d for d in cur["unsynced_deltas"]
                if isinstance(d, dict) and str(d.get("path") or "").strip() not in approved_paths
            ]
        cur["scheduled_slots"] = pack_briefing_slots(cur, schedule_days, now=now)

    updated = _update_cognition(root, _mutate)
    return {
        "status": "ok",
        "anchors": len(updated["anchors"]),
        "rejected_rules": len(updated["rejected_rules"]),
        "unsynced_deltas": len(updated["unsynced_deltas"]),
        "scheduled_slots": len(updated["scheduled_slots"]),
    }
