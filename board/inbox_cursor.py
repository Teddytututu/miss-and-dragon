"""Claim-before-act discussion inbox cursor and two-way owner reply classifier."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_AGENT_AUTHORS = frozenset({"agent", "assistant", "bot", "system", "claude", "gpt", "gemini", "deepseek"})
_CMD_PREFIX_RE = re.compile(r"^\s*[#/]\s*(?:exp|run|stop)\b", re.IGNORECASE)
_PURE_ACK_SET = frozenset({
    "好", "好的", "收到", "知道了", "明白", "先这样", "辛苦了", "可以", "行", "没问题", "嗯",
    "ok", "okay", "ack", "got it", "thanks", "thx", "lgtm",
})
_ACTION_CUES = (
    "改成", "加跑", "补跑", "重跑", "换成", "别跑", "停掉", "暂停", "试试", "跑一组",
    "验证", "消融", "对比", "参数", "配置", "学习率", "seed", "lr=", "epoch", "--",
)
_PROPOSAL_VERBS = ("跑", "训", "测", "试", "改", "换", "加", "补", "调", "验证", "消融", "对比", "假设")
_STATUS_QUERY_ONLY = ("跑完没", "到哪了", "进度", "还要多久", "几点跑完")


def claim_owner_replies(
    messages: Sequence[Mapping[str, Any]],
    cursor_state: Dict[str, Any],
    max_digests: int = 200,
    persist_cursor: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Advance cursor + sha1[:12] digest ring and persist before returning claimed owner replies."""
    last_seq = int(cursor_state.get("last_seq", 0) or 0)
    new_last_seq = last_seq
    digests: List[str] = [str(d) for d in cursor_state.get("consumed_digests", []) if d]
    seen = set(digests)
    claimed: List[Dict[str, Any]] = []

    for msg in messages:
        raw_seq = msg.get("seq")
        has_seq = isinstance(raw_seq, int) and not isinstance(raw_seq, bool)
        if has_seq:
            if raw_seq <= last_seq:
                continue
            if raw_seq > new_last_seq:
                new_last_seq = raw_seq

        if msg.get("is_owner") is not True:
            role = str(msg.get("role") or "").strip().lower()
            author = str(msg.get("author") or msg.get("sender") or "").strip().lower()
            if msg.get("is_owner") is False or msg.get("is_agent") is True:
                continue
            if role in _AGENT_AUTHORS or author in _AGENT_AUTHORS:
                continue
        else:
            author = str(msg.get("author") or msg.get("sender") or "owner").strip().lower()

        text = str(msg.get("text") or msg.get("content") or "").strip()
        if not text:
            continue

        mid = str(msg.get("id") or (raw_seq if has_seq else ""))
        parent = str(msg.get("parent_ref") or msg.get("reply_to") or msg.get("note_id") or "")
        digest = hashlib.sha1(f"{mid}:{author}:{parent}:{text}".encode("utf-8")).hexdigest()[:12]
        if digest in seen:
            continue

        seen.add(digest)
        digests.append(digest)
        claimed.append({**dict(msg), "digest": digest})

    trimmed = digests[-max_digests:] if max_digests > 0 else []
    changed = bool(claimed) or new_last_seq != last_seq
    next_cursor = {**cursor_state, "last_seq": new_last_seq, "consumed_digests": trimmed}
    if changed:
        cursor_state.update(next_cursor)
        if persist_cursor is not None:
            persist_cursor(next_cursor)
    return claimed, next_cursor


def _extract_auto_gpu_tokens(auto_gpu_projects: Sequence[Any]) -> List[str]:
    tokens: List[str] = []
    for proj in auto_gpu_projects or ():
        if isinstance(proj, Mapping):
            if proj.get("auto_gpu") is False:
                continue
            title = str(proj.get("line") or proj.get("title") or "").strip()
        else:
            title = str(proj or "").strip()
        if not title:
            continue
        low = title.lower()
        tokens.append(low)
        for seg in re.split(r"[·|/\\\-—:：\s]+", low):
            if len(seg) >= 2 and seg not in {"项目", "研究", "实验", "主线"}:
                tokens.append(seg)
    return tokens


def classify_reply(
    text: str,
    parent_note_kind: Optional[str],
    auto_gpu_projects: Sequence[Any],
) -> str:
    """Return 'route_a_experiment' for actionable research/config changes, else 'route_b_ack'."""
    clean = (text or "").strip()
    if not clean:
        return "route_b_ack"
    if _CMD_PREFIX_RE.match(clean):
        return "route_a_experiment"

    norm = re.sub(r"[!！。.,，~～？?\s]+$", "", clean).lower()
    if norm in _PURE_ACK_SET:
        return "route_b_ack"

    has_action = any(cue in norm for cue in _ACTION_CUES)
    if parent_note_kind in {"replenish_batch", "stop_loss"} and has_action:
        return "route_a_experiment"

    proj_tokens = _extract_auto_gpu_tokens(auto_gpu_projects)
    mentions_auto_proj = any(tok in norm for tok in proj_tokens)
    is_pure_status_ask = any(q in norm for q in _STATUS_QUERY_ONLY) and not has_action
    if mentions_auto_proj and not is_pure_status_ask:
        if has_action or any(verb in norm for verb in _PROPOSAL_VERBS):
            return "route_a_experiment"

    return "route_b_ack"
