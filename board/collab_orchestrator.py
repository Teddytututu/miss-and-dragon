"""Pluggable Blackboard + isolated-worktree Builder/Skeptic orchestrator (stdlib only)."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence
import uuid

try:
    from .replenish_gate import flatten_tree_archive, validate_candidate
except ImportError:
    from replenish_gate import flatten_tree_archive, validate_candidate  # type: ignore[no-redef]

ProviderFn = Callable[[str, str, Dict[str, Any], Path], Dict[str, Any]]
ProbeFn = Callable[[Dict[str, Any], Path], Dict[str, Any]]

BUILDER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["note_kind", "short_title", "what"],
    "properties": {
        "note_kind": {"type": "string", "enum": ["replenish_batch", "stop_loss"]},
        "project": {"type": "string"},
        "project_id": {"type": "string"},
        "short_title": {"type": "string"},
        "what": {"type": "string"},
        "brief": {"type": "string"},
        "detail": {"type": "string"},
        "why": {"type": "string"},
        "how": {"type": "string"},
        "cooldown_until": {"type": "string"},
        "origin": {"type": "string"},
        "dependency_kind": {"type": "string"},
        "parent_ticket_id": {"type": ["string", "null"]},
        "branch_condition": {"type": ["string", "null"]},
        "cited_link_ids": {"type": "array", "items": {"type": "string"}},
        "diff_card": {"type": "object"},
        "items": {"type": "array", "items": {"type": "object"}},
    },
}

SKEPTIC_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["verdict", "reason"],
    "properties": {
        "verdict": {"type": "string", "enum": ["approve", "downgrade_to_stop_loss", "reject"]},
        "reason": {"type": "string"},
        "cooldown_until": {"type": "string"},
    },
}


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


@contextmanager
def _single_instance_lock(lock_path: Path, stale_seconds: int = 1800) -> Iterator[bool]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.exists():
        try:
            if time.time() - lock_path.stat().st_mtime > stale_seconds:
                lock_path.unlink(missing_ok=True)
        except OSError:
            pass
    fd: Optional[int] = None
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
    except FileExistsError:
        yield False
        return
    finally:
        if fd is not None:
            os.close(fd)
    try:
        yield True
    finally:
        lock_path.unlink(missing_ok=True)


@contextmanager
def _isolated_workspace(repo_root: Path, worktrees_root: Path, batch_id: str) -> Iterator[Path]:
    target = worktrees_root / batch_id
    worktrees_root.mkdir(parents=True, exist_ok=True)
    used_git = False
    if (repo_root / ".git").exists():
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "add", "--detach", str(target)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        used_git = proc.returncode == 0
    if not used_git:
        target.mkdir(parents=True, exist_ok=True)
    try:
        yield target
    finally:
        if used_git:
            subprocess.run(["git", "-C", str(repo_root), "worktree", "remove", "--force", str(target)], capture_output=True, timeout=30)
        shutil.rmtree(target, ignore_errors=True)


def build_context_packet(
    overview: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
    queue_estimate: Optional[Mapping[str, Any]] = None,
    max_bytes: int = 12_288,
) -> Dict[str, Any]:
    """Pack auto_gpu projects, approved links, flattened tree_archive, active queue summary, and triggers within max_bytes."""
    arch_ids, arch_kws = flatten_tree_archive(overview.get("tree_archive") or [])
    projects = [
        {"line": p.get("line") or p.get("title"), "id": p.get("id")}
        for p in overview.get("progress_lines") or []
        if isinstance(p, Mapping) and p.get("auto_gpu") is True
    ]
    approved_links = [
        {"path": l.get("path"), "id": l.get("id"), "title": l.get("title")}
        for l in overview.get("links") or []
        if isinstance(l, Mapping) and l.get("approved") is True and l.get("draft") is not True
    ][:25]
    running: List[Dict[str, Any]] = []
    if isinstance(queue_estimate, Mapping):
        tasks = queue_estimate.get("tasks")
        if isinstance(tasks, Mapping):
            for tid, info in tasks.items():
                if isinstance(info, Mapping) and (info.get("running") or info.get("pending") or info.get("card_hours_left")):
                    running.append({"task": tid, "running": info.get("running", 0), "pending": info.get("pending", 0), "card_hours_left": info.get("card_hours_left", 0.0)})
    packet: Dict[str, Any] = {
        "auto_gpu_projects": projects,
        "approved_links": approved_links,
        "archived_ids": sorted(arch_ids)[:80],
        "archived_keywords": sorted(arch_kws)[:80],
        "running_queue": running[:12],
        "events": list(events)[-10:],
    }
    while len(json.dumps(packet, ensure_ascii=False).encode("utf-8")) > max_bytes:
        if len(packet["approved_links"]) > 5:
            packet["approved_links"] = packet["approved_links"][:-3]
        elif len(packet["archived_ids"]) > 10:
            packet["archived_ids"] = packet["archived_ids"][:-10]
        elif len(packet["archived_keywords"]) > 10:
            packet["archived_keywords"] = packet["archived_keywords"][:-10]
        elif len(packet["events"]) > 1:
            packet["events"] = packet["events"][1:]
        else:
            break
    return packet


def _parse_cli_json(raw: str) -> Dict[str, Any]:
    text = raw.strip()
    data = json.loads(text)
    if isinstance(data, dict) and isinstance(data.get("structured_output"), dict):
        return data["structured_output"]
    if isinstance(data, dict) and isinstance(data.get("result"), str):
        inner = data["result"].strip()
        if inner.startswith("{"):
            return json.loads(inner)
    if not isinstance(data, dict):
        raise ValueError("cli_output_not_object")
    return data


def _invoke_cli_provider(cfg: Mapping[str, Any], prompt: str, schema: Dict[str, Any], cwd: Path) -> Dict[str, Any]:
    kind = str(cfg.get("kind") or "claude").lower()
    exe = str(cfg.get("exe") or kind)
    timeout = int(cfg.get("timeout_seconds", 600))
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    with tempfile.TemporaryDirectory() as td:
        schema_path = Path(td) / "schema.json"
        out_path = Path(td) / "out.json"
        schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        if kind == "claude":
            cmd = [exe, "-p", prompt, "--output-format", "json", "--json-schema", str(schema_path), "--no-session-persistence"]
            perm = str(cfg.get("permission_mode") or "plan")
            cmd.extend(["--permission-mode", perm])
        elif kind == "codex":
            sandbox = str(cfg.get("sandbox") or "read-only")
            cmd = [exe, "exec", "--output-schema", str(schema_path), "-o", str(out_path), "-s", sandbox, "-a", "never", prompt]
        elif kind == "agy":
            custom = cfg.get("args")
            if isinstance(custom, list) and custom:
                mapping = {"prompt": prompt, "schema": str(schema_path), "out": str(out_path)}
                cmd = [exe, *[str(a).format(**mapping) for a in custom]]
            else:
                cmd = [exe, "-p", prompt, "--output-format", "json", "--json-schema", str(schema_path)]
        else:
            raise ValueError(f"unsupported_provider_kind:{kind}")
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=flags)
        if proc.returncode != 0:
            raise RuntimeError(f"provider_{kind}_rc_{proc.returncode}:{(proc.stderr or proc.stdout)[-200:]}")
        raw = out_path.read_text(encoding="utf-8") if kind == "codex" and out_path.is_file() else proc.stdout
        return _parse_cli_json(raw)


def default_dry_run_probe(item: Dict[str, Any], workspace: Path) -> Dict[str, Any]:
    """Verify non-empty command, existing cwd, and writable directory without spawning GPU work."""
    raw_cwd = str(item.get("cwd") or "").strip()
    cmd = str(item.get("cmd") or "").strip()
    cwd_path = Path(raw_cwd) if raw_cwd else workspace
    paths_ok = bool(raw_cwd) and cwd_path.exists()
    write_ok = paths_ok and os.access(str(cwd_path), os.W_OK)
    est = float((item.get("dry_run") or {}).get("est_vram_gb") or 16.0)
    ok = bool(cmd) and paths_ok and write_ok
    return {"ok": ok, "deps_ok": True, "paths_ok": paths_ok, "write_ok": write_ok, "est_vram_gb": est}


def _update_overview_locked(overview_path: Path, mutator: Callable[[Dict[str, Any]], None]) -> None:
    try:
        from . import storage as pub_storage
        with pub_storage.locked(overview_path.parent):
            ov = pub_storage.read(overview_path, {})
            mutator(ov)
            pub_storage.write(overview_path, ov)
        return
    except ImportError:
        pass
    try:
        from board_storage import update_json as local_update_json
        local_update_json(overview_path, mutator)
        return
    except ImportError:
        pass
    with nullcontext():
        ov = json.loads(overview_path.read_text(encoding="utf-8"))
        mutator(ov)
        _atomic_write_json(overview_path, ov)


def _stamp_note(note: Dict[str, Any], now_utc: datetime) -> Dict[str, Any]:
    stamped = dict(note)
    kind = str(stamped.get("note_kind") or "replenish_batch")
    prefix = "sl" if kind == "stop_loss" else "b"
    nid = str(stamped.get("id") or f"todo-{now_utc.strftime('%Y%m%d')}-{prefix}{uuid.uuid4().hex[:4]}")
    stamped["id"] = nid
    stamped.setdefault("status", "pending_review")
    if not stamped.get("copy_ref"):
        stamped["copy_ref"] = f"[#{nid} | {kind} | {stamped.get('short_title') or stamped.get('what') or kind}]"
    return stamped


def run_orchestrator_once(
    repo_root: Path,
    overview_path: Path,
    outbox_path: Path,
    state_path: Path,
    config: Mapping[str, Any],
    queue_estimate_path: Optional[Path] = None,
    builder_fn: Optional[ProviderFn] = None,
    skeptic_fn: Optional[ProviderFn] = None,
    dry_run_probe: Optional[ProbeFn] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Consume unread outbox lines through Builder -> dry-run probe -> Skeptic -> validate_candidate."""
    if config.get("enabled") is not True:
        return {"status": "disabled", "consumed": 0}
    now_utc = (now if now.tzinfo else now.replace(tzinfo=timezone.utc)) if now else datetime.now(timezone.utc)
    today = now_utc.strftime("%Y-%m-%d")
    lock_path = state_path.with_suffix(".lock")

    with _single_instance_lock(lock_path) as acquired:
        if not acquired:
            return {"status": "locked", "consumed": 0}
        state: Dict[str, Any] = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
        daily = state.get("daily_runs") if isinstance(state.get("daily_runs"), dict) else {}
        used_today = int(daily.get(today, 0))
        cap = int(config.get("max_daily_runs", 6))
        if used_today >= cap:
            return {"status": "daily_cap_reached", "used_today": used_today, "max_daily_runs": cap, "consumed": 0}
        if not outbox_path.is_file():
            return {"status": "idle", "consumed": 0}

        lines = [ln for ln in outbox_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        offset = int(state.get("outbox_offset", 0))
        if offset < 0 or offset > len(lines):
            offset = 0
        pending_lines = lines[offset:]
        if not pending_lines:
            return {"status": "idle", "consumed": 0}

        events = [json.loads(ln) for ln in pending_lines]
        overview = json.loads(overview_path.read_text(encoding="utf-8"))
        queue_est = json.loads(queue_estimate_path.read_text(encoding="utf-8")) if queue_estimate_path and queue_estimate_path.is_file() else None
        rejected_rules: List[Dict[str, Any]] = []
        try:
            from . import cognitive_scheduler as _cog
            rejected_rules = list(_cog.load_state(overview_path.resolve().parent).get("rejected_rules") or [])
        except Exception:
            rejected_rules = []
        packet = build_context_packet(overview, events, queue_est)
        if rejected_rules:
            packet["rejected_rules"] = rejected_rules[-40:]
        batch_id = f"{now_utc.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        probe = dry_run_probe or default_dry_run_probe
        b_cfg = config.get("builder") or {}
        s_cfg = config.get("skeptic") or {}
        call_builder = builder_fn or (lambda _r, p, s, w: _invoke_cli_provider(b_cfg, p, s, w))
        call_skeptic = skeptic_fn or (lambda _r, p, s, w: _invoke_cli_provider(s_cfg, p, s, w))
        max_vram = float(config.get("max_vram_gb", 24.0))

        def _commit_state(extra: Dict[str, Any]) -> Dict[str, Any]:
            daily[today] = used_today + 1
            state.update({"outbox_offset": len(lines), "daily_runs": {today: daily[today]}, "last_run_at": now_utc.isoformat(), "last_result": extra})
            _atomic_write_json(state_path, state)
            return extra

        prompt = (
            "You are the Builder agent. Return strict JSON matching the schema: either `replenish_batch` "
            "(only for auto_gpu projects, citing approved links, avoiding archived routes) or `stop_loss` "
            "with `cooldown_until` when next experiments depend on in-flight results. Context:\n"
            + json.dumps(packet, ensure_ascii=False)
        )
        with _isolated_workspace(repo_root, repo_root / "work" / "agent-worktrees", batch_id) as ws:
            candidate = dict(call_builder("builder", prompt, BUILDER_SCHEMA, ws))
            kind = candidate.get("note_kind")
            skeptic_note = "skipped"

            if kind == "replenish_batch":
                probed_items: List[Dict[str, Any]] = []
                for raw_item in candidate.get("items") or []:
                    item = dict(raw_item)
                    item["dry_run"] = probe(item, ws)
                    if item["dry_run"].get("ok") is not True:
                        return _commit_state({"status": "dry_run_rejected", "item_id": item.get("item_id"), "consumed": len(events)})
                    probed_items.append(item)
                candidate["items"] = probed_items

                if skeptic_fn is not None or s_cfg:
                    s_prompt = "You are the read-only Skeptic reviewer. Inspect the candidate batch and dry-run receipts for missing seeds, unfair baselines, archive collisions, or filler runtime. Output JSON.\n" + json.dumps({"context": packet, "candidate": candidate}, ensure_ascii=False)
                    try:
                        review = call_skeptic("skeptic", s_prompt, SKEPTIC_SCHEMA, ws)
                        verdict = review.get("verdict")
                        skeptic_note = str(verdict)
                        if verdict == "reject":
                            return _commit_state({"status": "skeptic_rejected", "reason": review.get("reason", ""), "consumed": len(events)})
                        if verdict == "downgrade_to_stop_loss":
                            candidate = {
                                "note_kind": "stop_loss",
                                "project": candidate.get("project", ""),
                                "short_title": f"暂缓补票：{candidate.get('short_title', '等待在跑结果')}",
                                "what": "复审判定当前候选收益不足，建议等待前置实验出分",
                                "brief": str(review.get("reason") or ""),
                                "cooldown_until": str(review.get("cooldown_until") or now_utc.isoformat()),
                            }
                            kind = "stop_loss"
                    except Exception as exc:
                        skeptic_note = f"skeptic_fallback:{exc}"

            if kind == "replenish_batch":
                val = validate_candidate(
                    candidate,
                    overview.get("progress_lines") or [],
                    overview.get("links") or [],
                    overview.get("tree_archive") or [],
                    overview.get("tickets") or [],
                    max_vram_gb=max_vram,
                    rejected_rules=rejected_rules or None,
                )
                if not val.ok:
                    return _commit_state({"status": "validation_rejected", "errors": list(val.errors), "skeptic": skeptic_note, "consumed": len(events)})
                stamped = _stamp_note(candidate, now_utc)
                bucket = "staged_candidates" if val.target_status == "staged" else "todo"
            elif kind == "stop_loss":
                stamped = _stamp_note(candidate, now_utc)
                bucket = "todo"
            else:
                return _commit_state({"status": "invalid_note_kind", "consumed": len(events)})

        _update_overview_locked(overview_path, lambda ov: ov.setdefault(bucket, []).append(stamped))
        return _commit_state({"status": "posted", "bucket": bucket, "note_kind": kind, "note_id": stamped["id"], "skeptic": skeptic_note, "consumed": len(events)})
