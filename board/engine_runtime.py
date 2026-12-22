"""Persistent stdio transports for Claude, Antigravity (agy), and Codex (app-server).

Pure Python 3.11+ stdlib:
- StreamJsonTransport: shared NDJSON bidirectional pipe for Claude (CLAUDE_CODE_ENTRYPOINT=cli)
  and Antigravity (agy), with serialized generation startup, single-owner process-tree cleanup,
  generation-fenced metadata, and publish-before-callback completion.
- CodexAppServerTransport: JSON-RPC 2.0 over stdio (`codex app-server`), matching notifications
  by (thread_id, turn_id), honoring `params.turn.status`, allowlisting approval methods,
  pausing turn timeouts during approvals, and cancelling holds on turn end.
- ManagedSessionSupervisor: monitors ownership mid-turn, preempts immediately on IDE takeover,
  supports non-blocking shutdown(), and binds Codex approvals to the canonical claim key.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

from .session_registry import SessionRegistry, process_identity
from .turn_queue import InboundTurnQueue, OutboundDeliveryQueue, TurnFinalizer

_MANAGED_ENV_FLAG = "MISS_DRAGON_MANAGED_WORKER"
_DEFAULT_TURN_TIMEOUT = 300.0
_ALLOWED_APPROVAL_METHODS = frozenset({
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/permissions/requestApproval",
})


@dataclass(frozen=True)
class ProviderCodec:
    """Normalizes Claude and Antigravity stream-json envelopes into one lifecycle."""
    name: str
    default_args: Tuple[str, ...]
    resume_flag: str
    session_keys: Tuple[str, ...]

    def encode_user_turn(self, text: str, turn_id: str) -> Dict[str, Any]:
        if self.name == "claude":
            return {"type": "user", "message": {"role": "user", "content": str(text)}, "turn_id": turn_id}
        return {"type": "user", "content": str(text), "turn_id": turn_id}

    def extract_session_id(self, msg: Mapping[str, Any]) -> Optional[str]:
        for key in self.session_keys:
            val = msg.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None

    def extract_assistant_text(self, msg: Mapping[str, Any]) -> str:
        if msg.get("type") != "assistant":
            return ""
        m = msg.get("message")
        if not isinstance(m, Mapping):
            return ""
        content = m.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [str(x.get("text") or "") for x in content if isinstance(x, Mapping) and x.get("type") == "text"]
            return "\n".join(p for p in parts if p)
        return ""

    def extract_result_text(self, msg: Mapping[str, Any]) -> str:
        if msg.get("type") == "result" and isinstance(msg.get("result"), str):
            return str(msg["result"])
        return ""

    def extract_error(self, msg: Mapping[str, Any]) -> str:
        parts: List[str] = []
        for k in ("subtype", "error", "result"):
            v = msg.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
        errs = msg.get("errors")
        if isinstance(errs, list) and errs:
            parts.extend(str(e) for e in errs[:3] if e)
        return " | ".join(parts)

    def is_turn_end(self, msg: Mapping[str, Any]) -> Optional[str]:
        mtype = str(msg.get("type") or "")
        if mtype == "result":
            return "failed" if (msg.get("is_error") or str(msg.get("subtype") or "").startswith("error")) else "completed"
        if mtype in {"turn_completed", "done"}:
            return "completed"
        if mtype == "error":
            return "failed"
        return None


CLAUDE_CODEC = ProviderCodec(
    name="claude",
    default_args=("--input-format", "stream-json", "--output-format", "stream-json", "--verbose"),
    resume_flag="--resume",
    session_keys=("session_id",),
)

AGY_CODEC = ProviderCodec(
    name="agy",
    default_args=("--input-format", "stream-json", "--output-format", "stream-json"),
    resume_flag="--conversation",
    session_keys=("conversation_id", "session_id"),
)


def _resolve_command(cmd: Sequence[str]) -> List[str]:
    argv = list(cmd)
    if not argv:
        raise ValueError("command must not be empty")
    exe = argv[0]
    if not os.path.isabs(exe):
        found = shutil.which(exe)
        if found:
            argv[0] = found
    return argv


def _popen_kwargs(*, cwd: Optional[str], env: Mapping[str, str]) -> Dict[str, Any]:
    kw: Dict[str, Any] = {
        "cwd": cwd,
        "env": dict(env),
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    return kw


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        used_taskkill = False
        try:
            res = subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3.0,
                check=False,
            )
            used_taskkill = (res.returncode == 0)
        except (OSError, subprocess.SubprocessError):
            used_taskkill = False
        if not used_taskkill:
            try:
                proc.kill()
            except OSError:
                pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            try:
                proc.kill()
            except OSError:
                pass


def _close_process(
    proc: Optional[subprocess.Popen[str]],
    *,
    threads: Sequence[Optional[threading.Thread]] = (),
    timeout: float = 2.0,
) -> None:
    if proc is not None:
        if os.name == "nt":
            _kill_process_tree(proc)
            try:
                proc.wait(timeout=timeout)
            except (OSError, subprocess.TimeoutExpired):
                pass
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass
            try:
                proc.wait(timeout=timeout)
            except (OSError, subprocess.TimeoutExpired):
                pass
            _kill_process_tree(proc)
            try:
                proc.wait(timeout=timeout)
            except (OSError, subprocess.TimeoutExpired):
                pass
    me = threading.current_thread()
    for th in threads:
        if th is not None and th is not me and th.is_alive():
            th.join(timeout=timeout)
    if proc is not None:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass


def _drain_stderr(stream, buf: Deque[str]) -> None:
    try:
        for line in stream:
            buf.append(line.rstrip("\r\n"))
    except (OSError, ValueError):
        pass


@dataclass
class _StreamGen:
    proc: subprocess.Popen[str]
    outbound: OutboundDeliveryQueue
    stderr: Deque[str] = field(default_factory=lambda: deque(maxlen=50))
    stdin_lock: threading.Lock = field(default_factory=threading.Lock)
    state_lock: threading.Lock = field(default_factory=threading.Lock)
    close_lock: threading.Lock = field(default_factory=threading.Lock)
    closed_once: bool = False
    active_turn: Optional[str] = None
    turn_text: List[str] = field(default_factory=list)
    done_events: Dict[str, threading.Event] = field(default_factory=dict)
    reader: Optional[threading.Thread] = None
    err_reader: Optional[threading.Thread] = None
    writer: Optional[threading.Thread] = None
    retired: bool = False


class StreamJsonTransport:
    """Shared persistent stream-json subprocess transport for Claude and Antigravity."""

    def __init__(
        self,
        cmd: Sequence[str],
        codec: ProviderCodec,
        *,
        cwd: Optional[os.PathLike[str] | str] = None,
        resume_id: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
        finalizer: Optional[TurnFinalizer] = None,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.cmd = list(cmd)
        self.codec = codec
        self.cwd = str(cwd) if cwd else None
        self.resume_id = resume_id
        self.env = dict(os.environ if env is None else env)
        self.env[_MANAGED_ENV_FLAG] = "1"
        if codec.name == "claude":
            self.env["CLAUDE_CODE_ENTRYPOINT"] = "cli"
        self.finalizer = finalizer or TurnFinalizer()
        self.on_event = on_event

        self._lifecycle_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._closed = False
        self._gen: Optional[_StreamGen] = None
        self._session_id: Optional[str] = resume_id
        self.usage_snapshot: Dict[str, Any] = {}

    @property
    def session_id(self) -> Optional[str]:
        with self._lifecycle_lock:
            return self._session_id

    def _retire_gen(self, gen: _StreamGen, *, reason: str = "transport_retired") -> None:
        with gen.close_lock:
            if gen.closed_once:
                return
            gen.closed_once = True
        with gen.state_lock:
            gen.retired = True
            active_tid = gen.active_turn
            gen.active_turn = None
            ev = gen.done_events.pop(active_tid, None) if active_tid else None
        gen.outbound.close()
        with self._lifecycle_lock:
            if self._gen is gen:
                self._gen = None
        if active_tid:
            self.finalizer.finalize(active_tid, "cancelled", error=reason)
        if ev is not None:
            ev.set()
        _close_process(gen.proc, threads=(gen.reader, gen.err_reader, gen.writer))

    def start(self) -> None:
        with self._start_lock:
            with self._lifecycle_lock:
                if self._closed:
                    raise RuntimeError("transport is closed")
                if self._gen is not None and not self._gen.retired and self._gen.proc.poll() is None:
                    return
                old = self._gen
                self._gen = None
            if old is not None:
                self._retire_gen(old, reason="restarting")
            argv = _resolve_command(self.cmd)
            with self._lifecycle_lock:
                if self._closed:
                    raise RuntimeError("transport is closed")
                if self._session_id:
                    argv.extend([self.codec.resume_flag, self._session_id])
            proc = subprocess.Popen(argv, **_popen_kwargs(cwd=self.cwd, env=self.env))
            gen = _StreamGen(proc=proc, outbound=OutboundDeliveryQueue(max_retries=0, retry_delay=0.0))
            gen.err_reader = threading.Thread(target=_drain_stderr, args=(proc.stderr, gen.stderr), daemon=True, name=f"{self.codec.name}-stderr")
            gen.reader = threading.Thread(target=self._read_loop, args=(gen,), daemon=True, name=f"{self.codec.name}-stdout")
            gen.writer = threading.Thread(target=self._write_loop, args=(gen,), daemon=True, name=f"{self.codec.name}-stdin")
            with self._lifecycle_lock:
                if self._closed:
                    discard = True
                else:
                    self._gen = gen
                    discard = False
            if discard:
                self._retire_gen(gen, reason="transport_closed")
                raise RuntimeError("transport is closed")
            gen.err_reader.start()
            gen.reader.start()
            gen.writer.start()

    def _write_raw(self, gen: _StreamGen, item: Tuple[str, Mapping[str, Any]]) -> None:
        _, envelope = item
        if gen.retired or gen.proc.stdin is None or gen.proc.poll() is not None:
            raise BrokenPipeError("agent subprocess stdin is unavailable")
        line = json.dumps(dict(envelope), ensure_ascii=False) + "\n"
        with gen.stdin_lock:
            gen.proc.stdin.write(line)
            gen.proc.stdin.flush()

    def _on_write_error(self, gen: _StreamGen, item: Tuple[str, Mapping[str, Any]], exc: Exception) -> None:
        tid, _ = item
        with gen.state_lock:
            if gen.active_turn == tid:
                gen.active_turn = None
                gen.turn_text = []
            ev = gen.done_events.pop(tid, None)
            gen.retired = True
        self.finalizer.finalize(tid, "failed", error=f"stdin_write_failed: {exc}")
        if ev is not None:
            ev.set()
        gen.outbound.close()

    def _write_loop(self, gen: _StreamGen) -> None:
        while not gen.outbound.is_closed and not gen.retired and gen.proc.poll() is None:
            gen.outbound.drain_with(
                lambda item: self._write_raw(gen, item),
                on_error=lambda item, exc: self._on_write_error(gen, item, exc),
            )

    def _read_loop(self, gen: _StreamGen) -> None:
        proc = gen.proc
        if proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                with self._lifecycle_lock:
                    is_current = (self._gen is gen)
                if is_current:
                    sid = self.codec.extract_session_id(msg)
                    with self._lifecycle_lock:
                        if self._gen is gen:
                            if sid:
                                self._session_id = sid
                            if msg.get("type") in {"rate_limit_event", "usage"}:
                                self.usage_snapshot = dict(msg)
                assistant_chunk = self.codec.extract_assistant_text(msg)
                result_chunk = self.codec.extract_result_text(msg)
                end_state = self.codec.is_turn_end(msg)
                summary = ""
                ev: Optional[threading.Event] = None
                with gen.state_lock:
                    active_tid = gen.active_turn
                    if assistant_chunk and active_tid:
                        gen.turn_text.append(assistant_chunk)
                    if end_state and active_tid:
                        summary = result_chunk if result_chunk else "\n".join(gen.turn_text)
                        gen.active_turn = None
                        gen.turn_text = []
                        ev = gen.done_events.pop(active_tid, None)
                if end_state and active_tid:
                    err_text = self.codec.extract_error(msg) if end_state == "failed" else ""
                    self.finalizer.finalize(active_tid, end_state, summary=summary, error=err_text)
                    if ev is not None:
                        ev.set()
                if self.on_event is not None:
                    try:
                        self.on_event(msg)
                    except Exception:
                        pass
        finally:
            if gen.err_reader is not None and gen.err_reader is not threading.current_thread():
                gen.err_reader.join(timeout=1.0)
            with gen.state_lock:
                gen.retired = True
                active_tid = gen.active_turn
                summary = "\n".join(gen.turn_text)
                gen.active_turn = None
                gen.turn_text = []
                ev = gen.done_events.pop(active_tid, None) if active_tid else None
            if active_tid:
                tail = " | ".join(list(gen.stderr)[-5:])
                self.finalizer.finalize(active_tid, "failed", summary=summary, error=tail or "child_eof")
            if ev is not None:
                ev.set()

    def send_turn(self, text: str, *, timeout: float = _DEFAULT_TURN_TIMEOUT) -> Dict[str, Any]:
        tid = self.finalizer.begin()
        done = threading.Event()
        try:
            self.start()
        except Exception as exc:
            status = "cancelled" if "closed" in str(exc).lower() else "failed"
            self.finalizer.finalize(tid, status, error=str(exc))
            return dict(self.finalizer.outcome_of(tid) or {})
        with self._lifecycle_lock:
            gen = self._gen
            if self._closed or gen is None or gen.retired:
                self.finalizer.finalize(tid, "cancelled", error="transport_closed")
                return dict(self.finalizer.outcome_of(tid) or {})
            with gen.state_lock:
                if gen.active_turn is not None:
                    self.finalizer.finalize(tid, "failed", error="turn_already_active")
                    return dict(self.finalizer.outcome_of(tid) or {})
                gen.active_turn = tid
                gen.turn_text = []
                gen.done_events[tid] = done
        try:
            gen.outbound.enqueue((tid, self.codec.encode_user_turn(text, tid)))
        except RuntimeError as exc:
            with gen.state_lock:
                if gen.active_turn == tid:
                    gen.active_turn = None
                gen.done_events.pop(tid, None)
            self.finalizer.finalize(tid, "failed", error=str(exc))
            return dict(self.finalizer.outcome_of(tid) or {})
        deadline = time.monotonic() + max(0.0, float(timeout))
        while not done.is_set():
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            done.wait(timeout=min(0.25, rem))
        if not done.is_set():
            with gen.state_lock:
                still_mine = (gen.active_turn == tid)
            if still_mine:
                self._retire_gen(gen, reason="turn_timeout")
        return dict(self.finalizer.outcome_of(tid) or {})

    def close(self) -> None:
        with self._lifecycle_lock:
            self._closed = True
            gen, self._gen = self._gen, None
        if gen is not None:
            self._retire_gen(gen, reason="transport_closed")


@dataclass
class _RpcGen:
    proc: subprocess.Popen[str]
    outbound: OutboundDeliveryQueue
    stdin_lock: threading.Lock = field(default_factory=threading.Lock)
    rpc_lock: threading.Lock = field(default_factory=threading.Lock)
    close_lock: threading.Lock = field(default_factory=threading.Lock)
    closed_once: bool = False
    next_id: int = 1
    pending_rpc: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    active_turn: Optional[str] = None
    active_server_turn_id: Optional[str] = None
    awaiting_start_id: bool = False
    early_events: List[Tuple[str, Dict[str, Any]]] = field(default_factory=list)
    pending_approvals: int = 0
    item_texts: Dict[str, str] = field(default_factory=dict)
    done_events: Dict[str, threading.Event] = field(default_factory=dict)
    stderr: Deque[str] = field(default_factory=lambda: deque(maxlen=50))
    reader: Optional[threading.Thread] = None
    err_reader: Optional[threading.Thread] = None
    writer: Optional[threading.Thread] = None
    retired: bool = False


def _approval_result(method: str, params: Mapping[str, Any], decision: str) -> Dict[str, Any]:
    if method == "item/permissions/requestApproval":
        return {"permissions": dict(params.get("permissions") or {}) if decision == "accept" else {}, "scope": "turn"}
    return {"decision": decision}


def _classify_error_kind(err: str, *, default: str = "turn") -> str:
    low = str(err or "").lower()
    if any(k in low for k in ("winerror 2", "filenotfounderror", "no such file", "spawn")):
        return "spawn"
    if any(k in low for k in ("init_failed", "initialize")):
        return "init"
    if any(k in low for k in ("turn_timeout", "timeout")):
        return "timeout"
    if any(k in low for k in ("unauthorized", "login", "authentication", "api key")):
        return "auth"
    if any(k in low for k in ("usage limit", "rate_limit", "quota")):
        return "quota"
    if any(k in low for k in ("connection error", "brokenpipe", "stdin_write_failed", "child_eof")):
        return "network"
    return default


class CodexAppServerTransport:
    """JSON-RPC 2.0 persistent stdio transport for `codex app-server` with approval bridging."""

    def __init__(
        self,
        cmd: Sequence[str],
        *,
        cwd: Optional[os.PathLike[str] | str] = None,
        thread_id: Optional[str] = None,
        registry: Optional[SessionRegistry] = None,
        agent_name: str = "GPT",
        env: Optional[Mapping[str, str]] = None,
        finalizer: Optional[TurnFinalizer] = None,
        session_binding: Optional[Callable[[], Optional[Tuple[str, int]]]] = None,
    ) -> None:
        self.cmd = list(cmd)
        self.cwd = str(cwd) if cwd else None
        self.thread_id = thread_id
        self.registry = registry
        self.agent_name = agent_name
        self.env = dict(os.environ if env is None else env)
        self.env[_MANAGED_ENV_FLAG] = "1"
        self.finalizer = finalizer or TurnFinalizer()
        self.session_binding = session_binding

        self._lifecycle_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._closed = False
        self._gen: Optional[_RpcGen] = None

    def _retire_gen(self, gen: _RpcGen, *, reason: str = "transport_retired") -> None:
        with gen.close_lock:
            if gen.closed_once:
                return
            gen.closed_once = True
        with gen.rpc_lock:
            gen.retired = True
            for slot in gen.pending_rpc.values():
                slot["error"] = reason
                slot["event"].set()
            gen.pending_rpc.clear()
            active_tid = gen.active_turn
            gen.active_turn = None
            gen.active_server_turn_id = None
            gen.awaiting_start_id = False
            gen.early_events.clear()
            gen.item_texts = {}
            ev = gen.done_events.pop(active_tid, None) if active_tid else None
        gen.outbound.close()
        with self._lifecycle_lock:
            if self._gen is gen:
                self._gen = None
        if active_tid:
            self.finalizer.finalize(active_tid, "cancelled", error=reason)
        if ev is not None:
            ev.set()
        _close_process(gen.proc, threads=(gen.reader, gen.err_reader, gen.writer))

    def _write_raw(self, gen: _RpcGen, msg: Mapping[str, Any]) -> None:
        if gen.retired or gen.proc.stdin is None or gen.proc.poll() is not None:
            raise BrokenPipeError("codex app-server stdin unavailable")
        line = json.dumps(dict(msg), ensure_ascii=False) + "\n"
        with gen.stdin_lock:
            gen.proc.stdin.write(line)
            gen.proc.stdin.flush()

    def _send_json(self, gen: _RpcGen, msg: Mapping[str, Any]) -> None:
        gen.outbound.enqueue(dict(msg))

    def _write_loop(self, gen: _RpcGen) -> None:
        while not gen.outbound.is_closed and not gen.retired and gen.proc.poll() is None:
            gen.outbound.drain_with(
                lambda item: self._write_raw(gen, item),
                on_error=lambda _item, exc: threading.Thread(target=self._retire_gen, args=(gen,), kwargs={"reason": f"stdin_write_failed: {exc}"}, daemon=True).start(),
            )

    def _rpc_call(self, gen: _RpcGen, method: str, params: Mapping[str, Any], timeout: float = 15.0) -> Any:
        ev = threading.Event()
        with gen.rpc_lock:
            if gen.retired:
                raise BrokenPipeError("codex generation retired")
            rid = gen.next_id
            gen.next_id += 1
            slot: Dict[str, Any] = {"event": ev, "result": None, "error": None, "method": method}
            gen.pending_rpc[rid] = slot
        try:
            self._send_json(gen, {"jsonrpc": "2.0", "id": rid, "method": method, "params": dict(params)})
            if not ev.wait(timeout=timeout):
                raise TimeoutError(f"codex RPC timeout: {method}")
        finally:
            with gen.rpc_lock:
                gen.pending_rpc.pop(rid, None)
        if slot["error"] is not None:
            err = slot["error"]
            if isinstance(err, dict):
                raise _RpcRejectedError(f"codex RPC error in {method}: {err}")
            raise BrokenPipeError(f"codex RPC transport error in {method}: {err}")
        return slot["result"]

    def _spawn_and_init(self) -> _RpcGen:
        argv = _resolve_command(self.cmd)
        proc = subprocess.Popen(argv, **_popen_kwargs(cwd=self.cwd, env=self.env))
        gen = _RpcGen(proc=proc, outbound=OutboundDeliveryQueue(max_retries=0, retry_delay=0.0))
        gen.err_reader = threading.Thread(target=_drain_stderr, args=(proc.stderr, gen.stderr), daemon=True, name="codex-rpc-stderr")
        gen.reader = threading.Thread(target=self._read_loop, args=(gen,), daemon=True, name="codex-rpc-stdout")
        gen.writer = threading.Thread(target=self._write_loop, args=(gen,), daemon=True, name="codex-rpc-stdin")
        gen.err_reader.start()
        gen.reader.start()
        gen.writer.start()
        try:
            self._rpc_call(gen, "initialize", {"clientInfo": {"name": "miss-and-dragon", "version": "1.0"}}, timeout=10.0)
            self._send_json(gen, {"jsonrpc": "2.0", "method": "initialized", "params": {}})
            if self.thread_id:
                res = self._rpc_call(gen, "thread/resume", {"threadId": self.thread_id}, timeout=10.0)
            else:
                res = self._rpc_call(gen, "thread/start", {}, timeout=10.0)
            if isinstance(res, Mapping):
                t_obj = res.get("thread")
                if isinstance(t_obj, Mapping) and t_obj.get("id"):
                    self.thread_id = str(t_obj["id"])
                elif res.get("threadId"):
                    self.thread_id = str(res["threadId"])
        except Exception:
            self._retire_gen(gen, reason="init_failed")
            raise
        return gen

    def start(self) -> None:
        with self._start_lock:
            with self._lifecycle_lock:
                if self._closed:
                    raise RuntimeError("transport is closed")
                if self._gen is not None and not self._gen.retired and self._gen.proc.poll() is None:
                    return
                old = self._gen
                self._gen = None
            if old is not None:
                self._retire_gen(old, reason="restarting")
            gen = self._spawn_and_init()
            with self._lifecycle_lock:
                if self._closed:
                    should_retire = True
                else:
                    self._gen = gen
                    should_retire = False
            if should_retire:
                self._retire_gen(gen, reason="transport_closed")
                raise RuntimeError("transport is closed")

    def _handle_approval(self, gen: _RpcGen, turn_id: Optional[str], req_id: Any, method: str, params: Mapping[str, Any]) -> None:
        decision = "decline"
        hold_id: Optional[str] = None
        try:
            if self.registry is not None and turn_id is not None:
                ident = process_identity()
                binding = self.session_binding() if self.session_binding is not None else None
                kwargs: Dict[str, Any] = {
                    "pid": ident.pid,
                    "create_time": ident.create_time,
                    "details": dict(params),
                }
                if binding is not None:
                    kwargs["logical_key"], kwargs["generation"] = binding
                else:
                    kwargs["logical_key"] = f"{self.agent_name}:{self.thread_id or 'rpc'}"
                    kwargs["standalone"] = True
                try:
                    hold = self.registry.create_permission(
                        self.agent_name,
                        method,
                        str(params.get("reason") or params.get("command") or method),
                        **kwargs,
                    )
                    hold_id = str(hold["request_id"])
                    self.finalizer.on_finalize(
                        turn_id,
                        lambda _o, hid=hold_id: self.registry.cancel_permission(hid, note="turn_ended") if self.registry else None,
                    )
                    resolved = self.registry.wait_permission(hold_id, timeout=30.0, expected_generation=binding[1] if binding else None)
                    while resolved.get("status") == "pending":
                        with gen.rpc_lock:
                            still_active = (not gen.retired) and (gen.active_turn == turn_id) and (gen.proc.poll() is None)
                        if not still_active:
                            self.registry.cancel_permission(hold_id, note="turn_ended")
                            break
                        resolved = self.registry.wait_permission(hold_id, timeout=30.0, expected_generation=binding[1] if binding else None)
                    with gen.rpc_lock:
                        still_active = (not gen.retired) and (gen.active_turn == turn_id) and (gen.proc.poll() is None)
                    if still_active and resolved.get("status") == "approved":
                        decision = "accept"
                except Exception:
                    decision = "decline"
            with gen.rpc_lock:
                can_send = (not gen.retired) and (gen.proc.poll() is None) and (turn_id is None or gen.active_turn == turn_id)
            if can_send:
                result_obj = _approval_result(method, params, decision)
                try:
                    self._send_json(gen, {"jsonrpc": "2.0", "id": req_id, "result": result_obj})
                except (OSError, ValueError, RuntimeError):
                    pass
        finally:
            with gen.rpc_lock:
                gen.pending_approvals = max(0, gen.pending_approvals - 1)

    def _apply_turn_notification(self, gen: _RpcGen, method: str, params: Mapping[str, Any]) -> None:
        if method == "item/agentMessage/delta":
            ev_thread = str(params.get("threadId") or "")
            if self.thread_id and ev_thread and ev_thread != self.thread_id:
                return
            ev_turn = str(params.get("turnId") or "")
            with gen.rpc_lock:
                if gen.active_server_turn_id and ev_turn and ev_turn != gen.active_server_turn_id:
                    return
                if gen.active_turn is not None:
                    item_id = str(params.get("itemId") or "0")
                    scoped_key = f"{ev_thread or self.thread_id or 'default'}:{item_id}"
                    gen.item_texts[scoped_key] = gen.item_texts.get(scoped_key, "") + str(params.get("delta") or "")
        elif method in {"turn/completed", "turn/interrupted"}:
            turn_obj = params.get("turn") if isinstance(params.get("turn"), Mapping) else {}
            ev_turn_id = str(turn_obj.get("id") or params.get("turnId") or "")
            ev_thread_id = str(params.get("threadId") or turn_obj.get("threadId") or "")
            if self.thread_id and ev_thread_id and ev_thread_id != self.thread_id:
                return
            with gen.rpc_lock:
                if gen.active_server_turn_id and ev_turn_id and ev_turn_id != gen.active_server_turn_id:
                    return
                active_tid = gen.active_turn
                gen.active_turn = None
                gen.active_server_turn_id = None
                gen.awaiting_start_id = False
                summary = "\n".join(gen.item_texts.values())
                gen.item_texts = {}
                ev = gen.done_events.pop(active_tid, None) if active_tid else None
            if active_tid:
                raw_status = str(turn_obj.get("status") or params.get("status") or "").lower()
                err_obj = turn_obj.get("error") or params.get("error") or ""
                if method == "turn/interrupted" or raw_status == "interrupted":
                    status = "cancelled"
                elif raw_status == "failed":
                    status = "failed"
                elif raw_status in {"", "completed"}:
                    status = "completed"
                else:
                    status = "failed"
                    err_obj = err_obj or f"unexpected turn status: {raw_status}"
                self.finalizer.finalize(active_tid, status, summary=summary, error=str(err_obj) if status != "completed" else "")
            if ev is not None:
                ev.set()

    def _read_loop(self, gen: _RpcGen) -> None:
        proc = gen.proc
        if proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if "id" in msg and "method" not in msg:
                    rid = msg.get("id")
                    replay: List[Tuple[str, Dict[str, Any]]] = []
                    with gen.rpc_lock:
                        slot = gen.pending_rpc.pop(int(rid), None) if isinstance(rid, int) and not isinstance(rid, bool) else None
                        if slot is not None and slot.get("method") == "turn/start" and msg.get("error") is None:
                            res_obj = msg.get("result")
                            if isinstance(res_obj, Mapping):
                                turn_obj = res_obj.get("turn") if isinstance(res_obj.get("turn"), Mapping) else {}
                                st_id = str(turn_obj.get("id") or res_obj.get("turnId") or "")
                                if st_id and gen.active_turn is not None:
                                    gen.active_server_turn_id = st_id
                            gen.awaiting_start_id = False
                            replay = list(gen.early_events)
                            gen.early_events.clear()
                    if slot is not None:
                        slot["result"] = msg.get("result")
                        slot["error"] = msg.get("error")
                        slot["event"].set()
                    for emethod, eparams in replay:
                        self._apply_turn_notification(gen, emethod, eparams)
                    continue
                method = str(msg.get("method") or "")
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                if "id" in msg:
                    with gen.rpc_lock:
                        if gen.awaiting_start_id:
                            gen.early_events.append((method, params))
                            continue
                    if method in _ALLOWED_APPROVAL_METHODS:
                        ev_thread = str(params.get("threadId") or "")
                        ev_turn = str(params.get("turnId") or "")
                        with gen.rpc_lock:
                            tid = gen.active_turn
                            thread_ok = not (self.thread_id and ev_thread and ev_thread != self.thread_id)
                            turn_ok = not (gen.active_server_turn_id and ev_turn and ev_turn != gen.active_server_turn_id)
                            if tid is not None and thread_ok and turn_ok:
                                gen.pending_approvals += 1
                                dispatch_tid = tid
                            else:
                                dispatch_tid = None
                        if dispatch_tid is not None:
                            threading.Thread(
                                target=self._handle_approval,
                                args=(gen, dispatch_tid, msg["id"], method, params),
                                daemon=True,
                            ).start()
                        else:
                            try:
                                self._send_json(gen, {"jsonrpc": "2.0", "id": msg["id"], "result": _approval_result(method, params, "decline")})
                            except (OSError, ValueError, RuntimeError):
                                pass
                    else:
                        try:
                            self._send_json(gen, {
                                "jsonrpc": "2.0",
                                "id": msg["id"],
                                "error": {"code": -32601, "message": f"unsupported server request: {method}"},
                            })
                        except (OSError, ValueError, RuntimeError):
                            pass
                    continue
                if method in {"item/agentMessage/delta", "turn/completed", "turn/interrupted"}:
                    with gen.rpc_lock:
                        if gen.awaiting_start_id:
                            gen.early_events.append((method, params))
                            continue
                    self._apply_turn_notification(gen, method, params)
        finally:
            if gen.err_reader is not None and gen.err_reader is not threading.current_thread():
                gen.err_reader.join(timeout=1.0)
            with gen.rpc_lock:
                gen.retired = True
                for slot in gen.pending_rpc.values():
                    slot["error"] = "child_eof"
                    slot["event"].set()
                gen.pending_rpc.clear()
                active_tid = gen.active_turn
                gen.active_turn = None
                gen.active_server_turn_id = None
                gen.awaiting_start_id = False
                gen.early_events.clear()
                summary = "\n".join(gen.item_texts.values())
                gen.item_texts = {}
                ev = gen.done_events.pop(active_tid, None) if active_tid else None
            if active_tid:
                tail = " | ".join(list(gen.stderr)[-5:])
                self.finalizer.finalize(active_tid, "failed", summary=summary, error=tail or "child_eof")
            if ev is not None:
                ev.set()

    def send_turn(self, text: str, *, timeout: float = _DEFAULT_TURN_TIMEOUT) -> Dict[str, Any]:
        tid = self.finalizer.begin()
        try:
            self.start()
        except Exception as exc:
            status = "cancelled" if "closed" in str(exc).lower() else "failed"
            self.finalizer.finalize(tid, status, error=str(exc))
            return dict(self.finalizer.outcome_of(tid) or {})
        ev = threading.Event()
        with self._lifecycle_lock:
            gen = self._gen
            if self._closed or gen is None or gen.retired:
                self.finalizer.finalize(tid, "cancelled", error="transport_closed")
                return dict(self.finalizer.outcome_of(tid) or {})
            with gen.rpc_lock:
                if gen.active_turn is not None:
                    self.finalizer.finalize(tid, "failed", error="turn_already_active")
                    return dict(self.finalizer.outcome_of(tid) or {})
                gen.active_turn = tid
                gen.active_server_turn_id = None
                gen.awaiting_start_id = True
                gen.early_events.clear()
                gen.item_texts = {}
                gen.done_events[tid] = ev
        try:
            self._rpc_call(
                gen,
                "turn/start",
                {"threadId": self.thread_id, "input": [{"type": "text", "text": str(text)}]},
                timeout=15.0,
            )
        except _RpcRejectedError as exc:
            with gen.rpc_lock:
                if gen.active_turn == tid:
                    gen.active_turn = None
                    gen.active_server_turn_id = None
                    gen.awaiting_start_id = False
                    gen.early_events.clear()
                gen.done_events.pop(tid, None)
            self.finalizer.finalize(tid, "failed", error=f"turn_start_failed: {exc}")
            return dict(self.finalizer.outcome_of(tid) or {})
        except Exception as exc:
            self._retire_gen(gen, reason=f"turn_start_ambiguous: {exc}")
            self.finalizer.finalize(tid, "failed", error=f"turn_start_ambiguous: {exc}")
            return dict(self.finalizer.outcome_of(tid) or {})

        remaining = max(0.0, float(timeout))
        wall_deadline = time.monotonic() + max(remaining * 4.0, 900.0)
        timed_out = False
        while not ev.is_set():
            now = time.monotonic()
            if now >= wall_deadline:
                timed_out = True
                break
            with gen.rpc_lock:
                paused = gen.pending_approvals > 0
            if not paused and remaining <= 0:
                timed_out = True
                break
            slice_sec = min(0.25, remaining if not paused else 0.25, max(0.01, wall_deadline - now))
            t0 = time.monotonic()
            if ev.wait(timeout=slice_sec):
                break
            if not paused:
                remaining -= (time.monotonic() - t0)
        if timed_out and not ev.is_set():
            with gen.rpc_lock:
                srv_tid = gen.active_server_turn_id if gen.active_turn == tid else None
            if srv_tid:
                try:
                    self._send_json(gen, {"jsonrpc": "2.0", "id": 0, "method": "turn/interrupt", "params": {"threadId": self.thread_id, "turnId": srv_tid}})
                except (OSError, ValueError, RuntimeError):
                    pass
                ev.wait(timeout=1.0)
            if self.finalizer.status_of(tid) == "running":
                self._retire_gen(gen, reason="turn_timeout")
        return dict(self.finalizer.outcome_of(tid) or {})

    def close(self) -> None:
        with self._lifecycle_lock:
            self._closed = True
            gen, self._gen = self._gen, None
        if gen is not None:
            self._retire_gen(gen, reason="transport_closed")


class _RpcRejectedError(RuntimeError):
    """Explicit JSON-RPC server error (safe to keep child alive)."""


class ManagedSessionSupervisor:
    """Routes batched queue events into one persistent worker while yielding immediately on IDE takeover."""

    def __init__(
        self,
        agent: str,
        registry: SessionRegistry,
        transport_factory: Callable[[], Any],
        *,
        session_id: str = "mux-default",
        turn_timeout: float = _DEFAULT_TURN_TIMEOUT,
        watch_interval: float = 0.5,
    ) -> None:
        self.agent = agent
        self.registry = registry
        self.transport_factory = transport_factory
        self.session_id = session_id
        self.turn_timeout = max(0.1, float(turn_timeout))
        self.watch_interval = max(0.05, float(watch_interval))
        self.queue = InboundTurnQueue()
        self._transport: Any = None
        self._transport_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._shutdown = False
        self._current_gen: Optional[int] = None
        self._current_key: Optional[str] = None

    def current_binding(self) -> Optional[Tuple[str, int]]:
        if self._current_key is None or self._current_gen is None:
            return None
        return (self._current_key, self._current_gen)

    def _owns_current(self, key: str, gen: int) -> bool:
        try:
            snap = self.registry.snapshot()
        except Exception:
            return True
        return any(
            s.get("logical_key") == key and int(s.get("generation") or 0) == gen and s.get("status") != "offline"
            for s in snap.get("sessions") or ()
        )

    def process_next_batch(self, *, timeout: float = 0.0) -> Optional[Dict[str, Any]]:
        with self._run_lock:
            if self._shutdown:
                return None
            if self.registry.has_active_interactive_owner(self.agent):
                return {"ok": False, "yielded": True, "reason": "interactive_owner_active"}
            batch = self.queue.pop_next_batch(timeout=timeout)
            if not batch:
                return None
            try:
                claim = self.registry.register_session(
                    self.agent,
                    self.session_id,
                    transport="mux",
                    status="running",
                    exclusive=True,
                )
            except Exception:
                self.queue.requeue_front(batch)
                raise
            if claim.get("conflict"):
                self.queue.requeue_front(batch)
                return {"ok": False, "yielded": True, "reason": claim.get("reason", "conflict")}
            sess = claim["session"]
            key = str(sess["logical_key"])
            gen = int(sess["generation"])
            self._current_key = key
            self._current_gen = gen
            combined = "\n\n".join(m.text for m in batch)
            seqs = [int(m.seq) for m in batch]
            stop_watch = threading.Event()
            preempted = threading.Event()

            def _watch_owner() -> None:
                while not stop_watch.wait(timeout=self.watch_interval):
                    if self._shutdown or not self._owns_current(key, gen):
                        preempted.set()
                        with self._transport_lock:
                            tr_now, self._transport = self._transport, None
                        if tr_now is not None:
                            try:
                                tr_now.close()
                            except Exception:
                                pass
                        return

            watcher = threading.Thread(target=_watch_owner, daemon=True, name=f"mux-watch-{self.agent}")
            watcher.start()
            try:
                if self._shutdown:
                    self.queue.requeue_front(batch)
                    return None
                with self._transport_lock:
                    if self._shutdown:
                        self.queue.requeue_front(batch)
                        return None
                    if self._transport is None:
                        self._transport = self.transport_factory()
                    transport = self._transport
                outcome = transport.send_turn(combined, timeout=self.turn_timeout)
                stop_watch.set()
                watcher.join(timeout=1.0)
                ok = outcome.get("status") == "completed"
                if ok:
                    return {
                        "ok": True,
                        "yielded": preempted.is_set() or not self._owns_current(key, gen),
                        "batch_size": len(batch),
                        "last_seq": max(seqs) if seqs else 0,
                        "seqs": seqs,
                        "batch": batch,
                        "outcome": outcome,
                    }
                if preempted.is_set() or not self._owns_current(key, gen):
                    return {
                        "ok": False,
                        "yielded": True,
                        "preempted": True,
                        "reason": "preempted_mid_turn",
                        "batch_size": len(batch),
                        "last_seq": max(seqs) if seqs else 0,
                        "seqs": seqs,
                        "batch": batch,
                        "outcome": {"status": "preempted", "error_kind": "preempted"},
                    }
                err_kind = _classify_error_kind(str(outcome.get("error") or ""), default="timeout" if outcome.get("status") == "cancelled" else "turn")
                return {
                    "ok": False,
                    "error_kind": err_kind,
                    "batch_size": len(batch),
                    "last_seq": max(seqs) if seqs else 0,
                    "seqs": seqs,
                    "batch": batch,
                    "outcome": {**outcome, "error_kind": err_kind},
                }
            except Exception as exc:
                err_kind = _classify_error_kind(f"{type(exc).__name__}: {exc}", default="init")
                return {
                    "ok": False,
                    "error_kind": err_kind,
                    "batch_size": len(batch),
                    "last_seq": max(seqs) if seqs else 0,
                    "seqs": seqs,
                    "batch": batch,
                    "outcome": {"status": "failed", "error": str(exc), "error_kind": err_kind},
                }
            finally:
                stop_watch.set()
                watcher.join(timeout=1.0)
                if not self._shutdown and not preempted.is_set() and self._current_gen == gen:
                    try:
                        self.registry.register_session(
                            self.agent,
                            self.session_id,
                            transport="mux",
                            status="idle",
                            exclusive=True,
                            expected_generation=gen,
                        )
                    except Exception:
                        pass

    def shutdown(self) -> None:
        self._shutdown = True
        self.queue.close()
        with self._transport_lock:
            tr, self._transport = self._transport, None
        if tr is not None:
            try:
                tr.close()
            except Exception:
                pass
        with self._run_lock:
            gen = self._current_gen
            self._current_gen = None
            self._current_key = None
        if gen is not None:
            try:
                self.registry.register_session(
                    self.agent,
                    self.session_id,
                    transport="mux",
                    status="offline",
                    exclusive=True,
                    expected_generation=gen,
                )
            except Exception:
                pass
