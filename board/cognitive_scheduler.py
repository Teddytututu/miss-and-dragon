"""Deterministic human-cognition anchor & briefing-slot scheduler (pure stdlib).

Tracks four concrete backend capabilities without calling any LLM:
1. anchors: latest owner-approved report, last-read report, ticket IDs, and
   focus timestamp per project.
2. rejected_rules: owner rejection reasons & keywords used to filter future
   auto-proposals.
3. unsynced_deltas / scheduled_slots: newly delivered work enriched with
   structured cognitive diffs (confirmed / overturned / decision / update),
   zero machine IDs, strict single-project 20-minute slots, and 1-line recaps.
4. project_into_schedule / acknowledge_slot: read-only projection onto the
   live schedule without mutating raw overview files, plus one-click slot sync.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import html as _html
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = "human_cognition.v2"
MAX_REJECTED_RULES = 200
MAX_UNSYNCED_DELTAS = 120
_STOP_WORDS = {
    "不", "不要", "不需要", "暂不", "先不", "还是", "觉得", "可以", "这个", "那个", "一下",
    "没有", "因为", "所以", "已经", "我们", "你们", "他们", "需要", "继续", "改成", "去掉",
    "删除", "取消", "跳过", "保留", "全部", "部分", "重复", "提议", "理由", "实验", "参数",
    "the", "and", "for", "with", "that", "this", "from", "skip", "keep", "reason", "experiment",
}
_MACHINE_ID_RE = re.compile(
    r"\[#?T\d{3,}R?[^\]]*\]|（\s*T\d{3,}R?\s*）|\(\s*T\d{3,}R?\s*\)|(?<![A-Za-z0-9])T\d{3,}R?(?:[-_][A-Za-z0-9]+)?(?![A-Za-z0-9])",
    re.I,
)
_GENERIC_NOTE_RE = re.compile(r"^(?:新挂\s+\S+\s+草稿报告|new\s+draft\s+report)$", re.I)
_OVERTURNED_RE = re.compile(r"不支持|不成立|推翻|撤掉|撤回|证伪|否定|overturn|falsif|refut|not\s+supported", re.I)
_DECISION_RE = re.compile(r"待定|待拍板|看不出|二选一|拍板|需要你定|inconclusive|decision|pending\s+sign[- ]?off", re.I)
_CONFIRMED_RE = re.compile(r"确认|成立|验证通过|复核一致|显著优于|confirm|verified|consistent|validated", re.I)
_CANDIDATE_WINDOWS: Tuple[Tuple[str, str], ...] = (
    ("20:00", "20:20"),
    ("19:30", "19:50"),
    ("21:00", "21:20"),
    ("16:30", "16:50"),
    ("10:30", "10:50"),
)


def _now_dt(now: Optional[datetime] = None) -> datetime:
    dt = now if isinstance(now, datetime) else datetime.now().astimezone()
    return dt if dt.tzinfo is not None else dt.astimezone()


def _now_iso(now: Optional[datetime] = None) -> str:
    return _now_dt(now).isoformat(timespec="seconds")


def _parse_dt(raw: Any) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.astimezone()


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", str(raw or "")))).strip()


def strip_machine_ids(text: Any) -> str:
    """Remove T### machine ticket IDs and dangling leading separators for UI display."""
    cleaned = _MACHINE_ID_RE.sub("", str(text or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"^[·:：、\-\s]+", "", cleaned)
    return cleaned.strip()


def infer_delta_kind(change_note: str, blocks_gpu: bool = False) -> str:
    """Classify a cognitive diff into overturned / decision / confirmed / update."""
    note = str(change_note or "").strip()
    if _OVERTURNED_RE.search(note):
        return "overturned"
    if blocks_gpu or _DECISION_RE.search(note):
        return "decision"
    if _CONFIRMED_RE.search(note):
        return "confirmed"
    return "update"


def state_path(root: os.PathLike[str] | str) -> Path:
    base = Path(root)
    preferred = base / "attachments" / "human_cognition.json"
    legacy = base / "human_cognition.json"
    if not preferred.exists() and legacy.is_file():
        return legacy
    return preferred


def _overview_path(root: os.PathLike[str] | str) -> Path:
    return Path(root) / "overview.json"


def _resolve_doc_file(root: os.PathLike[str] | str, rel_path: str) -> Optional[Path]:
    raw = str(rel_path or "").strip()
    if not raw or raw.startswith(("http://", "https://", "/share/")):
        return None
    base = Path(root).resolve()
    p = Path(raw.replace("\\", "/"))
    cand = p if p.is_absolute() else (base / p)
    try:
        resolved = cand.resolve()
        if resolved.suffix.lower() not in {".html", ".htm", ".md", ".markdown"}:
            return None
        if not resolved.is_relative_to(base):
            return None
        return resolved if resolved.is_file() else None
    except OSError:
        return None


def extract_file_digest(root: os.PathLike[str] | str, path: str) -> Tuple[str, str]:
    """Read up to 16KB of a contained HTML/Markdown report and return (doc_title, doc_summary)."""
    doc = _resolve_doc_file(root, path)
    if doc is None:
        return "", ""
    try:
        with doc.open("r", encoding="utf-8-sig", errors="replace") as fh:
            head = fh.read(16384)
    except OSError:
        return "", ""
    suffix = doc.suffix.lower()
    doc_title = ""
    doc_summary = ""
    if suffix in {".html", ".htm"}:
        m = re.search(r"<h1\b[^>]*>(.*?)</h1>", head, re.I | re.S) or re.search(r"<title\b[^>]*>(.*?)</title>", head, re.I | re.S)
        if m:
            doc_title = strip_machine_ids(_clean_text(m.group(1)))[:120]
        lead = (
            re.search(r'<p\b[^>]*class="[^"]*\blead\b[^"]*"[^>]*>\s*<b\b[^>]*>(.*?)</b>', head, re.I | re.S)
            or re.search(r'<p\b[^>]*class="[^"]*\blead\b[^"]*"[^>]*>(.*?)</p>', head, re.I | re.S)
            or re.search(r'<p\b[^>]*class="[^"]*\bcard\b[^"]*"[^>]*>\s*<strong\b[^>]*>(.*?)</strong>', head, re.I | re.S)
        )
        if lead:
            doc_summary = _clean_text(lead.group(1))[:160]
    else:
        for line in head.splitlines():
            s = line.strip()
            if not s:
                continue
            if not doc_title and s.startswith("# "):
                doc_title = strip_machine_ids(s[2:].strip())[:120]
                continue
            if not doc_summary:
                bold = re.search(r"\*\*(.+?)\*\*", s)
                if bold and len(bold.group(1).strip()) >= 8:
                    doc_summary = _clean_text(bold.group(1))[:160]
                    break
    return doc_title, doc_summary


def _update_cognition(root: os.PathLike[str] | str, transform: Callable[[Dict[str, Any]], Any]) -> Dict[str, Any]:
    base = Path(root)
    path = state_path(base)

    def _wrap(cur: Dict[str, Any]) -> Dict[str, Any]:
        cur["schema"] = SCHEMA_VERSION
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
    clean_title = strip_machine_ids(title)
    lines = () if project_id else _read_project_lines(root)
    pid = _norm_project_id(project_id, title=clean_title, path=path, project_lines=lines)
    norm_path = str(path or "").strip()
    tids = [str(t).strip() for t in ticket_ids if str(t).strip()]

    def _mutate(cur: Dict[str, Any]) -> None:
        anc = cur["anchors"].setdefault(pid, {})
        if norm_path:
            anc["last_approved_path"] = norm_path
        if clean_title:
            anc["last_approved_title"] = clean_title[:160]
        anc["last_approved_at"] = ts
        anc["last_focus_at"] = ts
        if tids:
            known = list(dict.fromkeys([*(anc.get("approved_ticket_ids") or []), *tids]))
            anc["approved_ticket_ids"] = known[-60:]
        if norm_path:
            cur["unsynced_deltas"] = [
                d for d in cur["unsynced_deltas"]
                if isinstance(d, dict) and str(d.get("path") or "").strip() != norm_path
            ]

    return _update_cognition(root, _mutate)


def record_read(
    root: os.PathLike[str] | str,
    *,
    path: str = "",
    title: str = "",
    project_id: str = "",
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Record that the owner read a report without falsely marking a draft approved."""
    ts = _now_iso(now)
    clean_title = strip_machine_ids(title)
    norm_path = str(path or "").strip()
    lines = () if project_id else _read_project_lines(root)
    pid = _norm_project_id(project_id, title=clean_title, path=norm_path, project_lines=lines)

    def _mutate(cur: Dict[str, Any]) -> None:
        anc = cur["anchors"].setdefault(pid, {})
        if norm_path:
            anc["last_read_path"] = norm_path
        if clean_title:
            anc["last_read_title"] = clean_title[:160]
        anc["last_focus_at"] = ts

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


def _is_generic_title(title: str, norm_path: str) -> bool:
    t = strip_machine_ids(title)
    return (not t) or t in {"交付成果", "阶段报告"} or t == Path(norm_path).name


def enqueue_delta(
    root: os.PathLike[str] | str,
    *,
    path: str,
    title: str,
    project_id: str = "",
    change_note: str = "",
    delta_kind: str = "",
    est_min: int = 8,
    blocks_gpu: bool = False,
    prereq_ids: Iterable[str] = (),
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    norm_path = str(path or "").strip()
    if not norm_path:
        return load_state(root)
    ts = _now_iso(now)
    clean_title = strip_machine_ids(title)
    clean_note = str(change_note or "").strip()
    if _is_generic_title(clean_title, norm_path) or (not clean_note) or _GENERIC_NOTE_RE.match(clean_note):
        doc_title, doc_summary = extract_file_digest(root, norm_path)
        if _is_generic_title(clean_title, norm_path) and doc_title:
            clean_title = doc_title
        if ((not clean_note) or _GENERIC_NOTE_RE.match(clean_note)) and doc_summary:
            clean_note = doc_summary
    final_title = (clean_title or strip_machine_ids(Path(norm_path).stem) or Path(norm_path).name)[:160]
    final_note = clean_note[:240]
    resolved_kind = str(delta_kind or "").strip() or infer_delta_kind(final_note, blocks_gpu=bool(blocks_gpu))
    lines = () if project_id else _read_project_lines(root)
    pid = _norm_project_id(project_id, title=final_title, path=norm_path, project_lines=lines)
    did = "d_" + hashlib.sha256(norm_path.encode("utf-8")).hexdigest()[:12]
    est = max(2, min(60, int(est_min or 8)))
    prereqs = [str(x).strip() for x in prereq_ids if str(x).strip()]

    def _mutate(cur: Dict[str, Any]) -> None:
        anc = cur["anchors"].get(pid) or {}
        if anc.get("last_approved_path") == norm_path:
            return
        baseline = str(
            anc.get("last_approved_title")
            or anc.get("last_read_title")
            or anc.get("last_approved_path")
            or "initial"
        )[:140]
        deltas = [
            d for d in cur["unsynced_deltas"]
            if isinstance(d, dict) and d.get("delta_id") != did and d.get("path") != norm_path
        ]
        deltas.append({
            "delta_id": did,
            "project_id": pid,
            "path": norm_path,
            "title": final_title,
            "baseline_anchor": baseline,
            "change_note": final_note,
            "delta_kind": resolved_kind,
            "est_min": est,
            "blocks_gpu": bool(blocks_gpu),
            "fast_decision": bool(blocks_gpu),
            "prereq_ids": prereqs,
            "created_at": ts,
        })
        cur["unsynced_deltas"] = deltas[-MAX_UNSYNCED_DELTAS:]

    return _update_cognition(root, _mutate)


def _hm_to_mins(hm: str) -> Optional[int]:
    m = re.match(r"^(\d{1,2}):(\d{2})$", str(hm or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _ranges_overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    ws, we = _hm_to_mins(a_start), _hm_to_mins(a_end)
    is_, ie_ = _hm_to_mins(b_start), _hm_to_mins(b_end)
    if None in (ws, we, is_, ie_):
        return False
    return max(ws, is_) < min(we, ie_)  # type: ignore[arg-type]


def _window_overlaps_schedule(day_entry: Optional[Mapping[str, Any]], start_hm: str, end_hm: str) -> bool:
    if not day_entry:
        return False
    for it in (day_entry.get("items") or []):
        if not isinstance(it, Mapping):
            continue
        rng = str(it.get("time") or "")
        m = re.match(r"\s*(\d{1,2}:\d{2})\s*[–\-~]\s*(\d{1,2}:\d{2})", rng)
        if m and _ranges_overlap(start_hm, end_hm, m.group(1), m.group(2)):
            return True
    return False


def _pick_free_window(
    schedule_days: Sequence[Mapping[str, Any]],
    mm_dd: str,
    default_window: Tuple[str, str],
    claimed_windows: Sequence[Tuple[str, str]] = (),
) -> Optional[Tuple[str, str]]:
    day = next((d for d in schedule_days if isinstance(d, Mapping) and mm_dd in str(d.get("date") or "")), None)
    candidates = [default_window, *[w for w in _CANDIDATE_WINDOWS if w != default_window]]
    for st, ed in candidates:
        if _window_overlaps_schedule(day, st, ed):
            continue
        if any(_ranges_overlap(st, ed, cs, ce) for cs, ce in claimed_windows):
            continue
        return st, ed
    return None


def _build_recap_line(anchor: Mapping[str, Any], slot_dt: datetime, item_count: int) -> str:
    anchor_title = strip_machine_ids(anchor.get("last_approved_title") or anchor.get("last_read_title") or "")
    last_dt = _parse_dt(anchor.get("last_focus_at") or anchor.get("last_approved_at"))
    if anchor_title and last_dt and (slot_dt - last_dt) >= timedelta(hours=48):
        days = max(2, int((slot_dt - last_dt).total_seconds() // 86400))
        return f"前情提要：距上次聚焦已 {days} 天，上次停在「{anchor_title}」；本轮汇总 {item_count} 项认知变化。"
    if anchor_title:
        return f"前情提要：基线锚点「{anchor_title}」；本轮新增 {item_count} 项认知变化。"
    return f"首次对齐：该项目尚无已确认基线，阅毕本槽（{item_count} 项）即建立首份认知锚点。"


def pack_briefing_slots(
    cognition_state: Mapping[str, Any],
    schedule_days: Sequence[Mapping[str, Any]] = (),
    *,
    now: Optional[datetime] = None,
    budget_min: int = 20,
    max_items: int = 3,
    max_slots_per_day: int = 2,
    default_window: Tuple[str, str] = ("20:00", "20:20"),
) -> List[Dict[str, Any]]:
    """Pack unsynced deltas into strict single-project 20-minute slots avoiding conflicts."""
    base_dt = _now_dt(now)
    pool = [dict(d) for d in (cognition_state.get("unsynced_deltas") or []) if isinstance(d, Mapping)]
    if not pool:
        return []
    anchors = cognition_state.get("anchors") if isinstance(cognition_state.get("anchors"), Mapping) else {}
    remaining = list(pool)
    slots: List[Dict[str, Any]] = []
    claimed_by_day: Dict[str, List[Tuple[str, str]]] = {}
    projects_by_day: Dict[str, set] = {}
    day_offset = 0

    while remaining and day_offset < 21:
        slot_dt = base_dt + timedelta(days=day_offset)
        slot_date = slot_dt.strftime("%Y-%m-%d")
        mm_dd = slot_dt.strftime("%m-%d")
        used_projs = projects_by_day.setdefault(mm_dd, set())
        claimed = claimed_by_day.setdefault(mm_dd, [])
        if len(claimed) >= max(1, int(max_slots_per_day)):
            day_offset += 1
            continue

        rem_ids = {str(x.get("delta_id") or "") for x in remaining}
        ready = [d for d in remaining if not (set(d.get("prereq_ids") or []) & rem_ids)]
        if not ready:
            ready = [sorted(remaining, key=lambda d: str(d.get("created_at") or ""))[0]]

        proj_ready = [d for d in ready if str(d.get("project_id") or "") not in used_projs]
        if not proj_ready:
            day_offset += 1
            continue

        window = _pick_free_window(schedule_days, mm_dd, default_window, claimed)
        if window is None:
            day_offset += 1
            continue

        proj_ready.sort(key=lambda d: (not bool(d.get("blocks_gpu")), str(d.get("project_id") or ""), str(d.get("created_at") or "")))
        lead_proj = str(proj_ready[0].get("project_id") or "")
        # Strict single-project purity: never mix two projects in one briefing slot.
        same_proj = sorted(
            [d for d in ready if str(d.get("project_id") or "") == lead_proj],
            key=lambda d: (not bool(d.get("blocks_gpu")), str(d.get("created_at") or "")),
        )
        chosen: List[Dict[str, Any]] = []
        used_min = 0
        for cand in same_proj:
            if len(chosen) >= max_items:
                break
            est = max(1, int(cand.get("est_min") or 8))
            if chosen and used_min + est > budget_min:
                continue
            chosen.append(cand)
            used_min += est
        if not chosen:
            chosen = [same_proj[0]]
            used_min = max(1, int(same_proj[0].get("est_min") or 8))

        st, ed = window
        claimed.append((st, ed))
        used_projs.add(lead_proj)
        anchor = anchors.get(lead_proj) if isinstance(anchors.get(lead_proj), Mapping) else {}
        slot_start_dt = slot_dt.replace(
            hour=int(st.split(":")[0]),
            minute=int(st.split(":")[1]),
            second=0,
            microsecond=0,
        )
        slots.append({
            "slot_id": f"slot_{slot_date.replace('-', '')}_{st.replace(':', '')}",
            "date": slot_date,
            "start": st,
            "end": ed,
            "budget_min": budget_min,
            "used_min": used_min,
            "max_items": max_items,
            "primary_project": lead_proj,
            "recap_line": _build_recap_line(anchor, slot_start_dt, len(chosen)),
            "items": chosen,
        })
        chosen_ids = {str(x.get("delta_id") or "") for x in chosen}
        remaining = [d for d in remaining if str(d.get("delta_id") or "") not in chosen_ids]

    slots.sort(key=lambda s: (str(s.get("date") or ""), str(s.get("start") or "")))
    return slots


def _load_overview(root: os.PathLike[str] | str) -> Dict[str, Any]:
    ov_path = _overview_path(root)
    try:
        ov = json.loads(ov_path.read_text(encoding="utf-8-sig")) if ov_path.is_file() else {}
    except (OSError, ValueError):
        return {}
    return ov if isinstance(ov, dict) else {}


def sync_and_pack(root: os.PathLike[str] | str, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Reconcile approved links out of unsynced_deltas and recompute scheduled_slots."""
    ov = _load_overview(root)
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


def acknowledge_slot(
    root: os.PathLike[str] | str,
    slot_id: str,
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Acknowledge a scheduled cognitive briefing slot, advancing its project anchor."""
    sid = str(slot_id or "").strip()
    if not sid:
        raise KeyError("missing_slot_id")
    ov = _load_overview(root)
    schedule_days = [d for d in (ov.get("schedule") or []) if isinstance(d, Mapping)]
    ts = _now_iso(now)
    result_box: Dict[str, Any] = {}

    def _mutate(cur: Dict[str, Any]) -> None:
        slots = list(cur.get("scheduled_slots") or [])
        if not slots and cur.get("unsynced_deltas"):
            slots = pack_briefing_slots(cur, schedule_days, now=now)
        target = next((s for s in slots if isinstance(s, Mapping) and str(s.get("slot_id") or "") == sid), None)
        if not target:
            raise KeyError(sid)
        items = [it for it in (target.get("items") or []) if isinstance(it, Mapping)]
        pid = str(target.get("primary_project") or "proj_general")
        anc = cur["anchors"].setdefault(pid, {})
        if items:
            last = items[-1]
            if last.get("path"):
                anc["last_approved_path"] = str(last["path"]).strip()
            if last.get("title"):
                anc["last_approved_title"] = strip_machine_ids(last["title"])[:160]
        anc["last_approved_at"] = ts
        anc["last_focus_at"] = ts
        drop_ids = {str(it.get("delta_id") or "") for it in items if it.get("delta_id")}
        drop_paths = {str(it.get("path") or "").strip() for it in items if it.get("path")}
        cur["unsynced_deltas"] = [
            d for d in (cur.get("unsynced_deltas") or [])
            if isinstance(d, dict)
            and str(d.get("delta_id") or "") not in drop_ids
            and str(d.get("path") or "").strip() not in drop_paths
        ]
        cur["scheduled_slots"] = pack_briefing_slots(cur, schedule_days, now=now)
        result_box.update({
            "ok": True,
            "slot_id": sid,
            "project_id": pid,
            "cleared": len(items),
            "remaining_slots": len(cur["scheduled_slots"]),
        })

    _update_cognition(root, _mutate)
    return result_box


def _day_sort_key(item: Mapping[str, Any]) -> Tuple[int, str]:
    m = re.match(r"\s*(\d{1,2}):(\d{2})", str(item.get("time") or ""))
    if m:
        return int(m.group(1)) * 60 + int(m.group(2)), str(item.get("time") or "")
    return 24 * 60 + 1, str(item.get("time") or "")


def project_into_schedule(
    schedule_days: Sequence[Mapping[str, Any]],
    cognition_state: Mapping[str, Any],
    *,
    project_labels: Optional[Mapping[str, str]] = None,
    url_resolver: Optional[Callable[[str], Optional[str]]] = None,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Return a non-mutated copy of schedule_days with virtual cognitive briefing slots merged."""
    base_dt = _now_dt(now)
    days = [
        {**dict(d), "items": [dict(it) for it in (d.get("items") or []) if isinstance(it, Mapping)]}
        for d in (schedule_days or ())
        if isinstance(d, Mapping)
    ]
    slots = [dict(s) for s in (cognition_state.get("scheduled_slots") or []) if isinstance(s, Mapping)]
    if not slots and (cognition_state.get("unsynced_deltas") or []):
        slots = pack_briefing_slots(cognition_state, days, now=base_dt)
    if not slots:
        return days

    labels = dict(project_labels) if project_labels else {}
    uses_iso_year = any(bool(re.match(r"^\d{4}-\d{2}-\d{2}$", str(d.get("date") or "").strip())) for d in days)
    anchors = cognition_state.get("anchors") if isinstance(cognition_state.get("anchors"), Mapping) else {}

    for slot in slots:
        raw_date = str(slot.get("date") or "").strip()
        if not raw_date:
            continue
        mm_dd = raw_date[5:10] if len(raw_date) >= 10 and raw_date[4] == "-" else raw_date
        target_label = raw_date if uses_iso_year else mm_dd
        st = str(slot.get("start") or "20:00")
        ed = str(slot.get("end") or "20:20")
        pid = str(slot.get("primary_project") or "proj_general")
        proj_label = strip_machine_ids(labels.get(pid) or ("主线研究" if pid == "proj_general" else pid)) or "主线研究"
        raw_items = [it for it in (slot.get("items") or []) if isinstance(it, Mapping)]
        if not raw_items:
            continue
        slot_start_dt = _parse_dt(f"{raw_date}T{st}:00") if len(raw_date) == 10 else None
        due_now = bool(slot_start_dt and base_dt >= slot_start_dt)
        recap_line = str(slot.get("recap_line") or "").strip() or _build_recap_line(
            anchors.get(pid) if isinstance(anchors.get(pid), Mapping) else {},
            slot_start_dt or base_dt,
            len(raw_items),
        )
        enriched_items: List[Dict[str, Any]] = []
        for it in raw_items:
            p_str = str(it.get("path") or "").strip()
            note = str(it.get("change_note") or "").strip()
            kind = str(it.get("delta_kind") or "").strip() or infer_delta_kind(note, blocks_gpu=bool(it.get("blocks_gpu")))
            rurl = None
            if url_resolver and p_str:
                try:
                    rurl = url_resolver(p_str)
                except Exception:
                    rurl = None
            enriched_items.append({
                "delta_id": str(it.get("delta_id") or ""),
                "title": strip_machine_ids(it.get("title") or Path(p_str).stem or "阶段报告"),
                "path": p_str,
                "delta_kind": kind,
                "change_note": note,
                "baseline_anchor": strip_machine_ids(it.get("baseline_anchor") or ""),
                "est_min": int(it.get("est_min") or 8),
                "fast_decision": bool(it.get("fast_decision") or it.get("blocks_gpu")),
                "reader_url": rurl,
            })

        used_min = int(slot.get("used_min") or sum(x["est_min"] for x in enriched_items))
        virtual_item = {
            "time": f"{st}–{ed}",
            "what": f"阶段汇报 · {proj_label}（{len(enriched_items)} 项 · 约 {used_min} 分钟）",
            "kind": "汇报",
            "is_cognition_slot": True,
            "slot_id": str(slot.get("slot_id") or f"slot_{raw_date.replace('-', '')}_{st.replace(':', '')}"),
            "project_id": pid,
            "project_label": proj_label,
            "due_now": due_now,
            "recap_line": recap_line,
            "items": enriched_items,
        }
        day_entry = next(
            (d for d in days if str(d.get("date") or "").strip() in {raw_date, mm_dd}),
            None,
        )
        if day_entry is None:
            day_entry = {"date": target_label, "items": []}
            days.append(day_entry)
        day_entry["items"].append(virtual_item)
        day_entry["items"].sort(key=_day_sort_key)

    def _day_key(d: Mapping[str, Any]) -> str:
        text = str(d.get("date") or "").strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
            return text
        if re.match(r"^\d{2}-\d{2}$", text):
            return f"{base_dt.year}-{text}"
        return text

    days.sort(key=_day_key)
    return days
