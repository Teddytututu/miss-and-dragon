"""Claim-before-act discussion inbox cursor and two-way owner reply classifier."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_AGENT_AUTHORS = frozenset({"agent", "assistant", "bot", "system", "claude", "gpt", "gemini", "deepseek"})
_NON_OWNER_AUTHORS = frozenset({"guest", "visitor", "anonymous"})
_CMD_PREFIX_RE = re.compile(r"^\s*[#/]\s*(?:exp|run|stop)\b", re.IGNORECASE)
_NOTE_REPLY_HEADER_RE = re.compile(r"^\s*(?:@[\w.\-\u4e00-\u9fff]+\s*)?便利贴「([^」]+)」\s*[\r\n]+([\s\S]+)$")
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


def extract_message_text(msg: Mapping[str, Any]) -> Tuple[str, Optional[str]]:
    """Extract (effective_text, sticky_note_title) across body/text/content and note-reply headers."""
    raw = msg.get("body")
    if raw is None or not str(raw).strip():
        raw = msg.get("text")
    if raw is None or not str(raw).strip():
        raw = msg.get("content")
    text = str(raw or "").strip()
    if not text:
        return "", None
    match = _NOTE_REPLY_HEADER_RE.match(text)
    if match:
        return match.group(2).strip(), match.group(1).strip()
    return text, None


def extract_parent_ref(msg: Mapping[str, Any]) -> str:
    """Read the canonical parent link reference across live and public message schemas."""
    for key in ("parent_id", "parent_ref", "reply_to", "note_id"):
        val = msg.get(key)
        if val:
            return str(val).strip()
    return ""


def resolve_parent_note_kind(msg: Mapping[str, Any], notes: Sequence[Mapping[str, Any]]) -> Optional[str]:
    """Resolve parent sticky-note kind via explicit field, ID match, reply header title, or message_id."""
    if msg.get("parent_note_kind"):
        return str(msg["parent_note_kind"])
    pref = extract_parent_ref(msg)
    note_title = str(msg.get("note_title") or "").strip()
    msg_id = str(msg.get("id") or "").strip()
    for note in notes:
        if not isinstance(note, Mapping):
            continue
        kind = note.get("note_kind")
        if not kind:
            continue
        nid = str(note.get("id") or note.get("note_id") or "").strip()
        if pref and nid and (nid == pref or nid in pref):
            return str(kind)
        if note_title and note_title in {str(note.get("what") or "").strip(), str(note.get("short_title") or "").strip()}:
            return str(kind)
        if msg_id:
            for reply in note.get("note_replies") or ():
                if isinstance(reply, Mapping) and str(reply.get("message_id") or "") == msg_id:
                    return str(kind)
    return None


def _is_owner_message(msg: Mapping[str, Any]) -> Tuple[bool, str]:
    author = str(msg.get("author") or msg.get("sender") or msg.get("who") or "").strip().lower()
    if msg.get("deleted") is True:
        return False, author
    if msg.get("is_owner") is True:
        return True, author or "owner"
    if msg.get("is_owner") is False or msg.get("is_agent") is True:
        return False, author
    role = str(msg.get("role") or "").strip().lower()
    if role in _AGENT_AUTHORS or author in _AGENT_AUTHORS or author in _NON_OWNER_AUTHORS:
        return False, author
    return True, author


def claim_owner_replies(
    messages: Sequence[Mapping[str, Any]],
    cursor_state: Dict[str, Any],
    max_digests: int = 200,
    persist_cursor: Optional[Callable[[Dict[str, Any]], None]] = None,
    bootstrap_if_uninitialized: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Advance cursor + sha1[:12] digest ring and persist before returning claimed owner replies."""
    bootstrapping = bootstrap_if_uninitialized and cursor_state.get("initialized") is not True
    last_seq = int(cursor_state.get("last_seq", 0) or 0)
    new_last_seq = last_seq
    digests: List[str] = [str(d) for d in cursor_state.get("consumed_digests", []) if d]
    seen = set(digests)
    claimed: List[Dict[str, Any]] = []

    for msg in messages:
        if not isinstance(msg, Mapping):
            continue
        raw_seq = msg.get("seq")
        has_seq = isinstance(raw_seq, int) and not isinstance(raw_seq, bool)
        if has_seq:
            if not bootstrapping and raw_seq <= last_seq:
                continue
            if raw_seq > new_last_seq:
                new_last_seq = raw_seq

        is_owner, author = _is_owner_message(msg)
        if not is_owner:
            continue

        reply_text, note_title = extract_message_text(msg)
        if not reply_text:
            continue

        mid = str(msg.get("id") or (raw_seq if has_seq else ""))
        parent = extract_parent_ref(msg)
        digest = hashlib.sha1(f"{mid}:{author}:{parent}:{reply_text}".encode("utf-8")).hexdigest()[:12]
        if digest in seen:
            continue

        seen.add(digest)
        digests.append(digest)
        if not bootstrapping:
            entry = {**dict(msg), "digest": digest, "reply_text": reply_text, "parent_ref": parent}
            if note_title:
                entry["note_title"] = note_title
            claimed.append(entry)

    trimmed = digests[-max_digests:] if max_digests > 0 else []
    changed = bootstrapping or bool(claimed) or new_last_seq != last_seq
    next_cursor = {**cursor_state, "last_seq": new_last_seq, "consumed_digests": trimmed}
    if bootstrap_if_uninitialized or cursor_state.get("initialized") is True:
        next_cursor["initialized"] = True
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
    match = _NOTE_REPLY_HEADER_RE.match(clean)
    if match:
        clean = match.group(2).strip()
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
