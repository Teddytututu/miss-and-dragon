"""Optional persistent warm-worker runner bridging WakeBus -> SessionRegistry -> engine_runtime.

Usage:
    python -X utf8 scripts/native_agent_mux.py --data-dir data --as Claude --cmd claude
    python -X utf8 scripts/native_agent_mux.py --data-dir data --as Gemini --cmd agy
    python -X utf8 scripts/native_agent_mux.py --data-dir data --as GPT --cmd codex

Yields automatically whenever an interactive IDE session owns that agent.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board.engine_runtime import (  # noqa: E402
    AGY_CODEC,
    CLAUDE_CODEC,
    CodexAppServerTransport,
    ManagedSessionSupervisor,
    StreamJsonTransport,
)
from board.session_registry import SessionRegistry  # noqa: E402
from board.wake_store import JournalMismatchError, WakeBus, open_db, write_tx  # noqa: E402

_INFRA_KINDS = frozenset({"spawn", "init", "auth", "quota", "network"})


def _record_dead_letter(db_path: Path, role: str, journal_id: str, seq: int, text: str, outcome: Any) -> bool:
    """Persist dead letter durably & idempotently; returns True only after SQLite commit succeeds."""
    try:
        with open_db(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mux_dead_letters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    journal_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    outcome_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    UNIQUE(role, journal_id, seq)
                )
                """
            )
            with write_tx(conn):
                conn.execute(
                    """
                    INSERT OR REPLACE INTO mux_dead_letters(role, journal_id, seq, body, outcome_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (role, journal_id, int(seq), str(text), json.dumps(outcome or {}, ensure_ascii=False), time.time()),
                )
        return True
    except (OSError, sqlite3.Error):
        return False


def _format_event_prompt(ev: Dict[str, Any]) -> str:
    payload = ev.get("payload") or {}
    body = str(payload.get("body") or payload.get("text") or "").strip()
    title = str(payload.get("title") or "").strip()
    kind = str(ev.get("kind") or "")
    if not body and title:
        body = title
    elif not body and kind == "alarm" and payload:
        body = json.dumps(payload, ensure_ascii=False)
    elif title and title not in body:
        body = f"{title}\n{body}"
    if not body:
        return ""
    meta_parts = [p for p in (
        f"kind={kind}" if kind else "",
        f"channel={ev.get('channel')}" if ev.get("channel") else "",
        f"author={ev.get('author')}" if ev.get("author") else "",
        f"id={payload.get('id') or ev.get('source_key')}" if (payload.get("id") or ev.get("source_key")) else "",
    ) if p]
    header = f"[{' | '.join(meta_parts)}]\n" if meta_parts else ""
    return header + body


def _reset_state(state: Dict[str, Any], sup: ManagedSessionSupervisor, new_jid: str) -> None:
    state["journal_id"] = new_jid
    state["enqueued_seq"] = 0
    state["acked_seq"] = 0
    state["pending_ack_seq"] = 0
    state["retries"] = {}
    state["timeout_retries"] = {}
    state["empty_seqs"] = []
    while sup.queue.pop_next_batch(0.0):
        pass


def _build_factory(
    role: str,
    base_cmd: List[str],
    registry: SessionRegistry,
    resume_id: Optional[str],
    cwd: str,
    binding_fn: Callable[[], Optional[Tuple[str, int]]],
):
    if role == "Claude":
        return lambda: StreamJsonTransport([*base_cmd, *CLAUDE_CODEC.default_args], CLAUDE_CODEC, cwd=cwd, resume_id=resume_id)
    if role == "Gemini":
        return lambda: StreamJsonTransport([*base_cmd, *AGY_CODEC.default_args], AGY_CODEC, cwd=cwd, resume_id=resume_id)
    return lambda: CodexAppServerTransport(
        [*base_cmd, "app-server"],
        cwd=cwd,
        thread_id=resume_id,
        registry=registry,
        agent_name=role,
        session_binding=binding_fn,
    )


def _flush_pending_ack(bus: WakeBus, sup: ManagedSessionSupervisor, role: str, session: str, state: Dict[str, Any]) -> bool:
    pending = int(state.get("pending_ack_seq", 0))
    acked = int(state.get("acked_seq", 0))
    jid = str(state.get("journal_id") or "")
    if not jid or pending <= acked:
        return True
    try:
        bus.ack_cursor(role, session, pending, expected_journal_id=jid)
        state["acked_seq"] = pending
        state["pending_ack_seq"] = 0
        return True
    except JournalMismatchError:
        _reset_state(state, sup, getattr(bus, "journal_id", ""))
        return False


def run_mux_cycle(
    bus: WakeBus,
    sup: ManagedSessionSupervisor,
    role: str,
    session: str,
    state: Dict[str, Any],
    *,
    timeout: float = 25.0,
    max_retries: int = 3,
    max_timeout_retries: int = 2,
    backoff_base: float = 0.5,
    yield_sleep: float = 2.0,
) -> Dict[str, Any]:
    """Run one safe poll+drain cycle: journal-scoped, persistent acks, split retries, durable dead-letters."""
    jid = str(state.get("journal_id") or "")
    state.setdefault("acked_seq", 0)
    if not _flush_pending_ack(bus, sup, role, session, state):
        return {"yielded": False, "processed": [], "acked_seq": 0, "pending": 0, "journal_reset": True}

    enqueued_seq = int(state.get("enqueued_seq", 0))
    acked_seq = int(state.get("acked_seq", 0))
    retries: Dict[int, int] = state.setdefault("retries", {})
    timeout_retries: Dict[int, int] = state.setdefault("timeout_retries", {})
    empty_seqs: List[int] = state.setdefault("empty_seqs", [])

    bus_jid = str(getattr(bus, "journal_id", "") or "")
    if jid and bus_jid and bus_jid != jid:
        _reset_state(state, sup, bus_jid)
        jid, enqueued_seq, acked_seq = bus_jid, 0, 0
        retries = state["retries"]
        timeout_retries = state["timeout_retries"]
        empty_seqs = state["empty_seqs"]

    if len(sup.queue) == 0:
        res = bus.wait_for_events(role, session, timeout=timeout, advance=False)
        res_jid = str(res.get("journal_id") or jid)
        if jid and res_jid and res_jid != jid:
            _reset_state(state, sup, res_jid)
            jid, enqueued_seq, acked_seq = res_jid, 0, 0
            retries = state["retries"]
            timeout_retries = state["timeout_retries"]
            empty_seqs = state["empty_seqs"]
        else:
            jid = res_jid
            state["journal_id"] = jid
        for ev in (res.get("events") or []):
            seq = int(ev.get("seq") or 0)
            if seq <= enqueued_seq:
                continue
            prompt = _format_event_prompt(ev)
            if prompt:
                sup.queue.enqueue(prompt, seq=seq, mode_hash=str(ev.get("kind") or "message"))
            else:
                empty_seqs.append(seq)
            enqueued_seq = seq
        state["enqueued_seq"] = enqueued_seq

    processed: List[Dict[str, Any]] = []
    yielded = False
    while len(sup.queue) > 0:
        out = sup.process_next_batch(timeout=0.0)
        if out is None:
            break
        batch = out.get("batch") or []
        last_seq = int(out.get("last_seq") or 0)
        outcome = out.get("outcome") or {}
        err_kind = str(out.get("error_kind") or outcome.get("error_kind") or ("timeout" if outcome.get("status") == "cancelled" else "turn"))

        if out.get("ok"):
            processed.append(out)
            acked_seq = max(acked_seq, last_seq)
            for s in out.get("seqs") or ():
                retries.pop(int(s), None)
                timeout_retries.pop(int(s), None)
            state["pending_ack_seq"] = max(int(state.get("pending_ack_seq", 0)), acked_seq)
            if not _flush_pending_ack(bus, sup, role, session, state):
                return {"yielded": False, "processed": processed, "acked_seq": 0, "pending": 0, "journal_reset": True}
            acked_seq = int(state["acked_seq"])
            if out.get("yielded"):
                yielded = True
                while sup.queue.pop_next_batch(0.0):
                    pass
                state["enqueued_seq"] = acked_seq
                empty_seqs.clear()
                if yield_sleep > 0:
                    time.sleep(yield_sleep)
                break
            continue

        if out.get("yielded"):
            yielded = True
            while sup.queue.pop_next_batch(0.0):
                pass
            state["enqueued_seq"] = acked_seq
            empty_seqs.clear()
            if yield_sleep > 0:
                time.sleep(yield_sleep)
            break

        processed.append(out)

        if err_kind in _INFRA_KINDS:
            sup.queue.requeue_front(batch)
            delay = min(30.0, backoff_base * 4)
            if delay > 0:
                time.sleep(delay)
            break

        if len(batch) > 1:
            singles = [type(m)(text=m.text, seq=m.seq, mode_hash=m.mode_hash, isolate=True, meta=m.meta) for m in batch]
            sup.queue.requeue_front(singles)
            continue

        if err_kind == "timeout":
            t_count = timeout_retries.get(last_seq, 0) + 1
            timeout_retries[last_seq] = t_count
            if t_count < max_timeout_retries:
                sup.queue.requeue_front(batch)
                delay = min(15.0, backoff_base * (2 ** t_count))
                if delay > 0:
                    time.sleep(delay)
                break
            timeout_retries.pop(last_seq, None)
            attempts = t_count
        else:
            count = retries.get(last_seq, 0) + 1
            retries[last_seq] = count
            if count < max_retries:
                sup.queue.requeue_front(batch)
                delay = min(10.0, backoff_base * (2 ** (count - 1)))
                if delay > 0:
                    time.sleep(delay)
                break
            retries.pop(last_seq, None)
            attempts = count

        if hasattr(bus, "db_path") and not _record_dead_letter(Path(bus.db_path), role, jid, last_seq, batch[0].text if batch else "", outcome):
            sup.queue.requeue_front(batch)
            break
        print({"dead_letter_seq": last_seq, "attempts": attempts, "outcome": outcome}, flush=True)
        acked_seq = max(acked_seq, last_seq)
        state["pending_ack_seq"] = max(int(state.get("pending_ack_seq", 0)), acked_seq)
        if not _flush_pending_ack(bus, sup, role, session, state):
            return {"yielded": False, "processed": processed, "acked_seq": 0, "pending": 0, "journal_reset": True}
        acked_seq = int(state["acked_seq"])

    if not yielded and empty_seqs:
        first_pending = sup.queue.peek_first_seq()
        if first_pending is None:
            acked_seq = max(acked_seq, max(empty_seqs))
            empty_seqs.clear()
        else:
            ready = [s for s in empty_seqs if s < first_pending]
            if ready:
                acked_seq = max(acked_seq, max(ready))
                empty_seqs[:] = [s for s in empty_seqs if s >= first_pending]

    if acked_seq > int(state.get("acked_seq", 0)):
        state["pending_ack_seq"] = max(int(state.get("pending_ack_seq", 0)), acked_seq)
        if not _flush_pending_ack(bus, sup, role, session, state):
            return {"yielded": yielded, "processed": processed, "acked_seq": 0, "pending": 0, "journal_reset": True}
    state["acked_seq"] = int(state.get("acked_seq", 0))

    return {"yielded": yielded, "processed": processed, "acked_seq": state["acked_seq"], "pending": len(sup.queue)}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--as", dest="role", required=True, choices=["Claude", "Gemini", "GPT"])
    ap.add_argument("--cmd", required=True, help="Single CLI executable path or name (e.g. claude, agy, codex)")
    ap.add_argument("--arg", dest="extra_args", action="append", default=[], help="Extra argument passed to CLI (repeatable)")
    ap.add_argument("--session", default="mux-default")
    ap.add_argument("--resume", default=None)
    ap.add_argument("--cwd", default=str(ROOT))
    ap.add_argument("--turn-timeout", type=float, default=300.0)
    ap.add_argument("--max-retries", type=int, default=3)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args(argv)

    bus = WakeBus(args.data_dir)
    bus.invalidate()
    bus.init_cursor(args.role, args.session)
    registry = SessionRegistry(bus.db_path)
    base_cmd = [args.cmd, *args.extra_args]
    sup_holder: List[ManagedSessionSupervisor] = []
    sup = ManagedSessionSupervisor(
        args.role,
        registry,
        _build_factory(
            args.role,
            base_cmd,
            registry,
            args.resume,
            args.cwd,
            lambda: sup_holder[0].current_binding() if sup_holder else None,
        ),
        session_id=args.session,
        turn_timeout=args.turn_timeout,
    )
    sup_holder.append(sup)
    state: Dict[str, Any] = {"enqueued_seq": 0, "acked_seq": 0, "pending_ack_seq": 0, "journal_id": bus.journal_id}
    try:
        while True:
            try:
                report = run_mux_cycle(
                    bus,
                    sup,
                    args.role,
                    args.session,
                    state,
                    timeout=0.0 if args.once else 25.0,
                    max_retries=args.max_retries,
                )
                if report["processed"]:
                    print({k: v for k, v in report.items() if k != "processed"} | {"batches": len(report["processed"])}, flush=True)
            except (sqlite3.Error, JournalMismatchError) as exc:
                print({"transient_error": str(exc)}, flush=True)
                time.sleep(1.0)
            if args.once:
                return 0
            time.sleep(0.1)
    except KeyboardInterrupt:
        return 0
    finally:
        sup.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
