"""Boot- & PID-reuse-safe session registry and generation-fenced mid-turn permission hold RPC.

Pure Python 3.11+ stdlib (zero psutil dependency). Shares native_wake.sqlite3 via wake_store.
Never calls os.kill(pid, 0) on Windows; uses kernel32 OpenProcess + GetProcessTimes + WaitForSingleObject.
Permission holds are cooperative within the same OS user boundary.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
from enum import Enum
import errno
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple
import uuid

from .environment import between
from .wake_store import VALID_ROLES, _loopback_post, open_db, safe_session_tag, validate_role, write_tx

VALID_TRANSPORTS = frozenset({"ide", "cli", "mux", "waiter"})
VALID_STATUSES = frozenset({"running", "active", "idle", "waiting", "offline"})
_PID_MAX = 0x7FFFFFFF
_DEFAULT_HOLD_TTL = 120.0
_SHELL_WRAPPERS = frozenset({"cmd", "powershell", "pwsh", "conhost", "sh", "bash", "dash", "zsh", "py", "pyw"})

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS agent_sessions (
    logical_key TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    session_id TEXT NOT NULL,
    transport TEXT NOT NULL,
    status TEXT NOT NULL,
    owner_pid INTEGER NOT NULL,
    owner_ctime INTEGER NOT NULL,
    generation INTEGER NOT NULL,
    exclusive INTEGER NOT NULL,
    cwd TEXT NOT NULL,
    transcript_path TEXT NOT NULL,
    meta_json TEXT NOT NULL,
    registered_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS permission_holds (
    request_id TEXT PRIMARY KEY,
    logical_key TEXT NOT NULL,
    agent TEXT NOT NULL,
    generation INTEGER NOT NULL,
    owner_pid INTEGER NOT NULL,
    owner_ctime INTEGER NOT NULL,
    tool_name TEXT NOT NULL,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL,
    request_hash TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    decision_note TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    decided_at REAL
);
CREATE INDEX IF NOT EXISTS idx_perm_status ON permission_holds(status, logical_key);
"""


class Liveness(Enum):
    ALIVE = "alive"
    DEAD = "dead"
    UNKNOWN = "unknown"


class PermissionConflictError(ValueError):
    """Raised when creating/deciding an invalid, expired, canceled, or stale-generation permission hold."""


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    create_time: int = 0


def _norm_exe(name: str) -> str:
    low = str(name or "").strip().lower()
    return low[:-4] if low.endswith(".exe") else low


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _permission_hash(
    logical_key: str,
    agent: str,
    generation: int,
    pid: int,
    create_time: int,
    tool_name: str,
    summary_full: str,
    details_json: str,
) -> str:
    payload = _canonical_json([logical_key, agent, generation, pid, create_time, tool_name, summary_full, details_json])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


if os.name == "nt":
    from ctypes import wintypes

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _SYNCHRONIZE = 0x00100000
    _WAIT_OBJECT_0 = 0x00000000
    _WAIT_TIMEOUT = 0x00000102
    _STILL_ACTIVE = 259
    _ERROR_ACCESS_DENIED = 5
    _ERROR_INVALID_PARAMETER = 87
    _TH32CS_SNAPPROCESS = 0x00000002

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME)]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.Process32FirstW.restype = wintypes.BOOL
    _kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.Process32NextW.restype = wintypes.BOOL

    def _win_creation_time(handle: int) -> int:
        c_ft, e_ft, k_ft, u_ft = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
        if not _kernel32.GetProcessTimes(handle, ctypes.byref(c_ft), ctypes.byref(e_ft), ctypes.byref(k_ft), ctypes.byref(u_ft)):
            return 0
        return (int(c_ft.dwHighDateTime) << 32) | int(c_ft.dwLowDateTime)

    def _win_process_map() -> Dict[int, Tuple[int, str]]:
        mapping: Dict[int, Tuple[int, str]] = {}
        snap = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if not snap or snap == ctypes.c_void_p(-1).value:
            return mapping
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = _kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                mapping[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID), str(entry.szExeFile))
                ok = _kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            _kernel32.CloseHandle(snap)
        return mapping

    def process_identity(pid: Optional[int] = None) -> ProcessIdentity:
        target = os.getpid() if pid is None else int(pid)
        if not (0 < target <= _PID_MAX):
            return ProcessIdentity(pid=target, create_time=0)
        handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, target)
        if not handle:
            return ProcessIdentity(pid=target, create_time=0)
        try:
            return ProcessIdentity(pid=target, create_time=_win_creation_time(handle))
        finally:
            _kernel32.CloseHandle(handle)

    def check_liveness(pid: int, expected_create_time: int = 0) -> Liveness:
        target = int(pid or 0)
        if not (0 < target <= _PID_MAX):
            return Liveness.DEAD
        has_sync = True
        handle = _kernel32.OpenProcess(_SYNCHRONIZE | _PROCESS_QUERY_LIMITED_INFORMATION, False, target)
        if not handle:
            err = ctypes.get_last_error()
            if err == _ERROR_INVALID_PARAMETER:
                return Liveness.DEAD
            if err == _ERROR_ACCESS_DENIED:
                has_sync = False
                handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, target)
                if not handle:
                    return Liveness.DEAD if ctypes.get_last_error() == _ERROR_INVALID_PARAMETER else Liveness.UNKNOWN
            else:
                return Liveness.UNKNOWN
        try:
            actual_ct = _win_creation_time(handle)
            if expected_create_time > 0:
                if actual_ct == 0:
                    return Liveness.UNKNOWN
                if actual_ct != expected_create_time:
                    return Liveness.DEAD
            if has_sync:
                rc = _kernel32.WaitForSingleObject(handle, 0)
                if rc == _WAIT_TIMEOUT:
                    return Liveness.ALIVE
                if rc == _WAIT_OBJECT_0:
                    return Liveness.DEAD
                return Liveness.UNKNOWN
            code = wintypes.DWORD(0)
            if _kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return Liveness.ALIVE if code.value == _STILL_ACTIVE else Liveness.DEAD
            return Liveness.UNKNOWN
        finally:
            _kernel32.CloseHandle(handle)

    def parent_host_identity(max_hops: int = 8) -> Optional[ProcessIdentity]:
        """Walk up from os.getppid() past shell/launcher wrappers; require parent.ctime <= child.ctime at every hop."""
        self_ident = process_identity()
        ppid = os.getppid()
        pmap = _win_process_map()
        cand = ppid
        cand_ident = process_identity(cand)
        if cand_ident.pid <= 0 or (self_ident.create_time > 0 and cand_ident.create_time > 0 and cand_ident.create_time > self_ident.create_time):
            return None
        seen, handed_on = {os.getpid()}, between()
        for _ in range(max(0, int(max_hops))):
            if not (0 < cand <= _PID_MAX) or cand in seen:
                break
            seen.add(cand)
            info = pmap.get(cand)
            if info is None:
                break
            nxt_ppid, raw_name = info
            if cand not in handed_on and _norm_exe(raw_name) not in _SHELL_WRAPPERS:
                break
            if nxt_ppid in seen or not (0 < nxt_ppid <= _PID_MAX) or nxt_ppid not in pmap:
                break
            nxt_ident = process_identity(nxt_ppid)
            if cand_ident.create_time > 0 and nxt_ident.create_time > 0 and nxt_ident.create_time > cand_ident.create_time:
                break
            cand, cand_ident = nxt_ppid, nxt_ident
        if cand_ident.pid > 0 and check_liveness(cand_ident.pid, cand_ident.create_time) is Liveness.ALIVE:
            return cand_ident
        return None

else:

    def _posix_stat_info(pid: int) -> Tuple[str, int, str, int]:
        try:
            text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="ignore")
            lparen = text.find("(")
            rparen = text.rfind(")")
            if lparen < 0 or rparen <= lparen:
                return "", 0, "", 0
            comm = text[lparen + 1 : rparen].strip()
            fields = text[rparen + 2 :].split()
            state = fields[0] if fields else ""
            ppid = int(fields[1]) if len(fields) > 1 else 0
            ticks = int(fields[19]) if len(fields) > 19 else 0
            return state, ticks, comm, ppid
        except (OSError, ValueError):
            return "", 0, "", 0

    def process_identity(pid: Optional[int] = None) -> ProcessIdentity:
        target = os.getpid() if pid is None else int(pid)
        if not (0 < target <= _PID_MAX):
            return ProcessIdentity(pid=target, create_time=0)
        _, ticks, _, _ = _posix_stat_info(target)
        return ProcessIdentity(pid=target, create_time=ticks)

    def check_liveness(pid: int, expected_create_time: int = 0) -> Liveness:
        target = int(pid or 0)
        if not (0 < target <= _PID_MAX):
            return Liveness.DEAD
        state, actual_ct, _, _ = _posix_stat_info(target)
        if state == "Z":
            return Liveness.DEAD
        if expected_create_time > 0 and actual_ct > 0 and actual_ct != expected_create_time:
            return Liveness.DEAD
        try:
            os.kill(target, 0)
        except (ProcessLookupError, OverflowError):
            return Liveness.DEAD
        except PermissionError:
            return Liveness.UNKNOWN
        except OSError as exc:
            return Liveness.DEAD if exc.errno == errno.ESRCH else Liveness.UNKNOWN
        if expected_create_time > 0 and actual_ct == 0:
            return Liveness.UNKNOWN
        return Liveness.ALIVE

    def parent_host_identity(max_hops: int = 8) -> Optional[ProcessIdentity]:
        self_ident = process_identity()
        ppid = os.getppid()
        cand = ppid
        cand_ident = process_identity(cand)
        if cand_ident.pid <= 0 or (self_ident.create_time > 0 and cand_ident.create_time > 0 and cand_ident.create_time > self_ident.create_time):
            return None
        seen, handed_on = {os.getpid()}, between()
        for _ in range(max(0, int(max_hops))):
            if not (0 < cand <= _PID_MAX) or cand in seen:
                break
            seen.add(cand)
            _, _, comm, nxt_ppid = _posix_stat_info(cand)
            if cand not in handed_on and _norm_exe(comm) not in _SHELL_WRAPPERS:
                break
            if nxt_ppid in seen or not (0 < nxt_ppid <= _PID_MAX):
                break
            nxt_ident = process_identity(nxt_ppid)
            if cand_ident.create_time > 0 and nxt_ident.create_time > 0 and nxt_ident.create_time > cand_ident.create_time:
                break
            cand, cand_ident = nxt_ppid, nxt_ident
        if cand_ident.pid > 0 and check_liveness(cand_ident.pid, cand_ident.create_time) is Liveness.ALIVE:
            return cand_ident
        return None


def report_session_hook(
    port: int,
    payload: Mapping[str, Any],
    timeout: float = 0.12,
    *,
    use_parent: bool = False,
) -> bool:
    """Best-effort loopback session registration (use_parent=True binds to the long-lived host PID)."""
    body = dict(payload)
    if not body.get("pid"):
        ident = parent_host_identity() if use_parent else process_identity()
        if ident is None:
            return False
        body["pid"] = ident.pid
        body["create_time"] = ident.create_time
    elif "create_time" not in body:
        body["create_time"] = process_identity(int(body["pid"])).create_time
    ok, _ = _loopback_post(port, "/api/agent/session-hook", body, timeout=timeout)
    return ok


def _aggregate_presence(sessions: List[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Aggregate presence using strict '>' so newest equally-ranked session determines displayed transport."""
    rank = {"running": 4, "active": 3, "waiting": 2, "idle": 1}
    summary: Dict[str, Dict[str, Any]] = {
        role: {"status": "offline", "sessions": 0, "transport": ""}
        for role in sorted(VALID_ROLES)
    }
    for s in sessions:
        role = str(s.get("agent") or "")
        if role not in summary:
            continue
        cur = summary[role]
        cur["sessions"] += 1
        st = str(s.get("status") or "")
        if rank.get(st, 0) > rank.get(cur["status"], 0):
            cur["status"] = st
            cur["transport"] = str(s.get("transport") or "")
    return summary


class SessionRegistry:
    """SQLite-backed exclusive session ownership & crash-safe mid-turn permission hold RPC."""

    def __init__(self, db_path: os.PathLike[str] | str, *, liveness_fn=check_liveness) -> None:
        self.db_path = Path(db_path)
        self._liveness_fn = liveness_fn
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._gen = 0
        self._ensure_schema()
        self.startup_reset()

    def _ensure_schema(self) -> None:
        with open_db(self.db_path) as conn:
            conn.executescript(_SCHEMA_SQL)
            with write_tx(conn):
                cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(permission_holds)").fetchall()}
                if "expires_at" not in cols:
                    conn.execute("ALTER TABLE permission_holds ADD COLUMN expires_at REAL NOT NULL DEFAULT 0.0")
                if "request_hash" not in cols:
                    conn.execute("ALTER TABLE permission_holds ADD COLUMN request_hash TEXT NOT NULL DEFAULT ''")

    def _with_schema_retry(self, fn):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            self._ensure_schema()
            return fn()

    def _bump(self) -> None:
        with self._lock:
            self._gen += 1
            self._cond.notify_all()

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> Dict[str, Any]:
        try:
            meta = json.loads(row["meta_json"])
        except ValueError:
            meta = {}
        return {
            "logical_key": str(row["logical_key"]),
            "agent": str(row["agent"]),
            "session_id": str(row["session_id"]),
            "transport": str(row["transport"]),
            "status": str(row["status"]),
            "owner_pid": int(row["owner_pid"]),
            "owner_ctime": int(row["owner_ctime"]),
            "generation": int(row["generation"]),
            "exclusive": bool(row["exclusive"]),
            "cwd": str(row["cwd"]),
            "transcript_path": str(row["transcript_path"]),
            "meta": meta if isinstance(meta, dict) else {},
            "registered_at": float(row["registered_at"]),
            "updated_at": float(row["updated_at"]),
        }

    @staticmethod
    def _row_to_permission(row: sqlite3.Row) -> Dict[str, Any]:
        try:
            details = json.loads(row["details_json"])
        except ValueError:
            details = {}
        return {
            "request_id": str(row["request_id"]),
            "logical_key": str(row["logical_key"]),
            "agent": str(row["agent"]),
            "generation": int(row["generation"]),
            "owner_pid": int(row["owner_pid"]),
            "owner_ctime": int(row["owner_ctime"]),
            "tool_name": str(row["tool_name"]),
            "summary": str(row["summary"]),
            "details": details if isinstance(details, dict) else {},
            "status": str(row["status"]),
            "decision_note": str(row["decision_note"]),
            "created_at": float(row["created_at"]),
            "expires_at": float(row["expires_at"]) if "expires_at" in row.keys() else 0.0,
            "decided_at": float(row["decided_at"]) if row["decided_at"] is not None else None,
        }

    @staticmethod
    def _retire_session_locked(conn: sqlite3.Connection, logical_key: str, next_gen: int, reason: str, now: float) -> None:
        conn.execute(
            "UPDATE agent_sessions SET status = 'offline', generation = ?, updated_at = ? WHERE logical_key = ?",
            (next_gen, now, logical_key),
        )
        conn.execute(
            """
            UPDATE permission_holds
            SET status = 'canceled', decision_note = ?, decided_at = ?
            WHERE logical_key = ? AND status = 'pending' AND generation < ?
            """,
            (reason, now, logical_key, next_gen),
        )

    def _sweep_locked(self, conn: sqlite3.Connection, now: float) -> bool:
        changed = False
        sess_rows = conn.execute(
            "SELECT logical_key, owner_pid, owner_ctime, generation FROM agent_sessions WHERE status != 'offline'"
        ).fetchall()
        for sr in sess_rows:
            if self._liveness_fn(int(sr["owner_pid"]), int(sr["owner_ctime"])) is Liveness.DEAD:
                self._retire_session_locked(conn, str(sr["logical_key"]), int(sr["generation"]) + 1, "owner_process_exited", now)
                changed = True

        perm_rows = conn.execute(
            "SELECT request_id, owner_pid, owner_ctime, expires_at FROM permission_holds WHERE status = 'pending'"
        ).fetchall()
        for pr in perm_rows:
            exp = float(pr["expires_at"] or 0.0)
            reason = ""
            if exp > 0 and now >= exp:
                reason = "permission_expired"
            elif self._liveness_fn(int(pr["owner_pid"]), int(pr["owner_ctime"])) is Liveness.DEAD:
                reason = "owner_process_exited"
            if reason:
                conn.execute(
                    "UPDATE permission_holds SET status = 'canceled', decision_note = ?, decided_at = ? WHERE request_id = ? AND status = 'pending'",
                    (reason, now, str(pr["request_id"])),
                )
                changed = True
        return changed

    def _retire_mux_for_agent(self, conn: sqlite3.Connection, agent: str, now: float) -> bool:
        rows = conn.execute(
            "SELECT logical_key, generation FROM agent_sessions WHERE agent = ? AND transport = 'mux' AND status != 'offline'",
            (agent,),
        ).fetchall()
        for r in rows:
            self._retire_session_locked(conn, str(r["logical_key"]), int(r["generation"]) + 1, "interactive_owner_preempted_mux", now)
        return bool(rows)

    def startup_reset(self) -> int:
        def _op() -> int:
            now = time.time()
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    before = int(conn.execute("SELECT COUNT(*) AS c FROM permission_holds WHERE status = 'pending'").fetchone()["c"])
                    changed = self._sweep_locked(conn, now)
                    after = int(conn.execute("SELECT COUNT(*) AS c FROM permission_holds WHERE status = 'pending'").fetchone()["c"])
            if changed:
                self._bump()
            return max(0, before - after)
        return self._with_schema_retry(_op)

    def register_session(
        self,
        agent: str,
        session_id: str = "",
        *,
        transport: str = "cli",
        status: str = "idle",
        pid: Optional[int] = None,
        create_time: Optional[int] = None,
        exclusive: bool = True,
        takeover: bool = False,
        expected_generation: Optional[int] = None,
        cwd: str = "",
        transcript_path: str = "",
        meta: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        validate_role(agent)
        if transport not in VALID_TRANSPORTS:
            raise ValueError(f"invalid transport: {transport!r}")
        if status not in VALID_STATUSES:
            raise ValueError(f"invalid status: {status!r}")
        sid = safe_session_tag(session_id) or "default"
        logical_key = f"{agent}:{transport}:{sid}" if transport == "waiter" else f"{agent}:{sid}"
        ident = process_identity(pid) if create_time is None else ProcessIdentity(int(pid or os.getpid()), int(create_time))
        meta_serialized = _canonical_json(dict(meta)) if meta is not None else None

        def _op() -> Dict[str, Any]:
            swept = False
            mutated = False
            result: Dict[str, Any] = {}
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    now = time.time()
                    swept = self._sweep_locked(conn, now)
                    if status != "offline" and self._liveness_fn(ident.pid, ident.create_time) is Liveness.DEAD:
                        result = {"ok": False, "conflict": True, "reason": "incoming_owner_dead"}
                    else:
                        existing = conn.execute("SELECT * FROM agent_sessions WHERE logical_key = ?", (logical_key,)).fetchone()
                        if transport == "mux" and status != "offline":
                            ide_owner = conn.execute(
                                "SELECT * FROM agent_sessions WHERE agent = ? AND transport IN ('ide', 'cli') AND status != 'offline' ORDER BY updated_at DESC LIMIT 1",
                                (agent,),
                            ).fetchone()
                            if ide_owner is not None:
                                result = {"ok": False, "conflict": True, "reason": "interactive_owner_active", "owner": self._row_to_session(ide_owner)}

                        if not result:
                            if existing is not None:
                                same_owner = int(existing["owner_pid"]) == ident.pid and int(existing["owner_ctime"]) == ident.create_time
                                was_active = str(existing["status"]) != "offline"
                                preempt_same_key_mux = (
                                    transport in {"ide", "cli"}
                                    and status != "offline"
                                    and was_active
                                    and str(existing["transport"]) == "mux"
                                )
                                keep_cwd = cwd or str(existing["cwd"])
                                keep_tp = transcript_path or str(existing["transcript_path"])
                                keep_meta = meta_serialized if meta_serialized is not None else str(existing["meta_json"])

                                if status == "offline":
                                    if not same_owner:
                                        result = {"ok": False, "conflict": True, "reason": "offline_owner_mismatch", "owner": self._row_to_session(existing)}
                                    elif not was_active:
                                        result = {"ok": True, "conflict": False, "session": self._row_to_session(existing)}
                                    elif expected_generation is not None and int(existing["generation"]) != int(expected_generation):
                                        result = {"ok": False, "conflict": True, "reason": "stale_generation", "owner": self._row_to_session(existing)}
                                    else:
                                        self._retire_session_locked(conn, logical_key, int(existing["generation"]) + 1, "session_went_offline", now)
                                        mutated = True
                                elif expected_generation is not None and int(existing["generation"]) != int(expected_generation):
                                    result = {"ok": False, "conflict": True, "reason": "stale_generation", "owner": self._row_to_session(existing)}
                                elif preempt_same_key_mux:
                                    next_gen = int(existing["generation"]) + 1
                                    conn.execute(
                                        """
                                        UPDATE agent_sessions
                                        SET transport = ?, status = ?, owner_pid = ?, owner_ctime = ?, generation = ?,
                                            exclusive = ?, cwd = ?, transcript_path = ?, meta_json = ?, updated_at = ?
                                        WHERE logical_key = ?
                                        """,
                                        (transport, status, ident.pid, ident.create_time, next_gen, 1 if exclusive else 0, keep_cwd, keep_tp, keep_meta, now, logical_key),
                                    )
                                    conn.execute(
                                        "UPDATE permission_holds SET status = 'canceled', decision_note = 'interactive_owner_preempted_mux', decided_at = ? WHERE logical_key = ? AND status = 'pending' AND generation < ?",
                                        (now, logical_key, next_gen),
                                    )
                                    mutated = True
                                elif was_active and bool(existing["exclusive"]) and not same_owner and not takeover:
                                    result = {"ok": False, "conflict": True, "reason": "session_already_owned", "owner": self._row_to_session(existing)}
                                elif same_owner and was_active:
                                    conn.execute(
                                        """
                                        UPDATE agent_sessions
                                        SET transport = ?, status = ?, exclusive = ?, cwd = ?, transcript_path = ?, meta_json = ?, updated_at = ?
                                        WHERE logical_key = ?
                                        """,
                                        (transport, status, 1 if exclusive else 0, keep_cwd, keep_tp, keep_meta, now, logical_key),
                                    )
                                    mutated = True
                                else:
                                    next_gen = int(existing["generation"]) + 1
                                    conn.execute(
                                        """
                                        UPDATE agent_sessions
                                        SET transport = ?, status = ?, owner_pid = ?, owner_ctime = ?, generation = ?,
                                            exclusive = ?, cwd = ?, transcript_path = ?, meta_json = ?, updated_at = ?
                                        WHERE logical_key = ?
                                        """,
                                        (transport, status, ident.pid, ident.create_time, next_gen, 1 if exclusive else 0, keep_cwd, keep_tp, keep_meta, now, logical_key),
                                    )
                                    conn.execute(
                                        "UPDATE permission_holds SET status = 'canceled', decision_note = 'ownership_replaced', decided_at = ? WHERE logical_key = ? AND status = 'pending' AND generation < ?",
                                        (now, logical_key, next_gen),
                                    )
                                    mutated = True
                            elif status == "offline":
                                result = {"ok": False, "conflict": True, "reason": "session_not_found"}
                            else:
                                conn.execute(
                                    """
                                    INSERT INTO agent_sessions
                                        (logical_key, agent, session_id, transport, status, owner_pid, owner_ctime,
                                         generation, exclusive, cwd, transcript_path, meta_json, registered_at, updated_at)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        logical_key, agent, sid, transport, status, ident.pid, ident.create_time,
                                        1 if exclusive else 0, cwd, transcript_path, meta_serialized if meta_serialized is not None else "{}", now, now,
                                    ),
                                )
                                mutated = True

                            if not result:
                                if transport in {"ide", "cli"} and status != "offline":
                                    if self._retire_mux_for_agent(conn, agent, now):
                                        mutated = True
                                saved = conn.execute("SELECT * FROM agent_sessions WHERE logical_key = ?", (logical_key,)).fetchone()
                                result = {"ok": True, "conflict": False, "session": self._row_to_session(saved)}

            if swept or mutated:
                self._bump()
            return result
        return self._with_schema_retry(_op)

    def has_active_interactive_owner(self, agent: str) -> bool:
        validate_role(agent)
        def _op() -> bool:
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    changed = self._sweep_locked(conn, time.time())
                    row = conn.execute(
                        "SELECT 1 FROM agent_sessions WHERE agent = ? AND transport IN ('ide', 'cli') AND status != 'offline' LIMIT 1",
                        (agent,),
                    ).fetchone()
            if changed:
                self._bump()
            return row is not None
        return self._with_schema_retry(_op)

    def create_permission(
        self,
        agent: str,
        tool_name: str,
        summary: str,
        *,
        logical_key: str = "",
        generation: Optional[int] = None,
        pid: Optional[int] = None,
        create_time: Optional[int] = None,
        details: Optional[Mapping[str, Any]] = None,
        request_id: Optional[str] = None,
        ttl_seconds: float = _DEFAULT_HOLD_TTL,
        standalone: bool = False,
    ) -> Dict[str, Any]:
        validate_role(agent)
        if request_id is not None:
            req_id = str(request_id).strip()
            if not req_id:
                raise ValueError("request_id cannot be blank")
        else:
            req_id = uuid.uuid4().hex[:16]
        lkey = logical_key.strip() or f"{agent}:default"
        ident = process_identity(pid) if create_time is None else ProcessIdentity(int(pid or os.getpid()), int(create_time))
        tool_full = str(tool_name)
        tool_str = tool_full[:80]
        summary_full = str(summary or "")
        summary_text = (summary_full[:297] + "...") if len(summary_full) > 300 else summary_full
        details_json = _canonical_json(dict(details or {}))

        def _op() -> Dict[str, Any]:
            conflict_err: Optional[str] = None
            swept = False
            created_rec: Optional[Dict[str, Any]] = None
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    now = time.time()
                    expires_at = now + max(10.0, float(ttl_seconds))
                    swept = self._sweep_locked(conn, now)
                    sess = conn.execute("SELECT * FROM agent_sessions WHERE logical_key = ?", (lkey,)).fetchone()
                    gen: Optional[int] = None
                    if sess is None:
                        if not standalone:
                            conflict_err = "session not registered"
                        else:
                            gen = int(generation) if generation is not None else 1
                    else:
                        if str(sess["status"]) == "offline":
                            conflict_err = "session is offline"
                        elif str(sess["agent"]) != agent:
                            conflict_err = "agent does not match session owner"
                        elif int(sess["owner_pid"]) != ident.pid or int(sess["owner_ctime"]) != ident.create_time:
                            conflict_err = "owner identity does not match session"
                        elif generation is None or int(generation) != int(sess["generation"]):
                            conflict_err = "stale or missing session generation"
                        else:
                            gen = int(sess["generation"])

                    existing_req = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (req_id,)).fetchone()
                    if existing_req is not None:
                        if conflict_err is None and gen is not None:
                            want_hash = _permission_hash(lkey, agent, gen, ident.pid, ident.create_time, tool_full, summary_full, details_json)
                            stored_hash = str(existing_req["request_hash"] or "") if "request_hash" in existing_req.keys() else ""
                            same_binding = (
                                str(existing_req["logical_key"]) == lkey
                                and str(existing_req["agent"]) == agent
                                and int(existing_req["generation"]) == gen
                                and int(existing_req["owner_pid"]) == ident.pid
                                and int(existing_req["owner_ctime"]) == ident.create_time
                                and str(existing_req["tool_name"]) == tool_str
                                and (stored_hash == want_hash if stored_hash else (str(existing_req["summary"]) == summary_text and str(existing_req["details_json"]) == details_json))
                            )
                            if same_binding:
                                created_rec = self._row_to_permission(existing_req)
                            else:
                                conflict_err = "request_id already exists with different binding"
                    elif conflict_err is None and gen is not None:
                        req_hash = _permission_hash(lkey, agent, gen, ident.pid, ident.create_time, tool_full, summary_full, details_json)
                        conn.execute(
                            """
                            INSERT INTO permission_holds
                                (request_id, logical_key, agent, generation, owner_pid, owner_ctime,
                                 tool_name, summary, details_json, request_hash, status, decision_note, created_at, expires_at, decided_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '', ?, ?, NULL)
                            """,
                            (req_id, lkey, agent, gen, ident.pid, ident.create_time, tool_str, summary_text, details_json, req_hash, now, expires_at),
                        )
                        row = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (req_id,)).fetchone()
                        created_rec = self._row_to_permission(row)

            if swept or created_rec is not None:
                self._bump()
            if conflict_err is not None:
                raise PermissionConflictError(conflict_err)
            return created_rec  # type: ignore[return-value]
        return self._with_schema_retry(_op)

    def wait_permission(self, request_id: str, timeout: float = 25.0, *, expected_generation: Optional[int] = None) -> Dict[str, Any]:
        timeout = max(0.0, min(float(timeout), 30.0))
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                seen_gen = self._gen
            now = time.time()
            def _read_snap():
                with open_db(self.db_path) as conn:
                    conn.execute("BEGIN")
                    try:
                        r = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (request_id,)).fetchone()
                        s = conn.execute("SELECT generation, status FROM agent_sessions WHERE logical_key = ?", (str(r["logical_key"]),)).fetchone() if r is not None else None
                        return r, s
                    finally:
                        conn.execute("COMMIT")
            row, sess = self._with_schema_retry(_read_snap)
            if row is None:
                raise KeyError(f"permission request not found: {request_id}")
            rec = self._row_to_permission(row)
            want_gen = int(expected_generation) if expected_generation is not None else rec["generation"]
            if rec["generation"] != want_gen or (sess is not None and (int(sess["generation"]) != want_gen or str(sess["status"]) == "offline")):
                return {**rec, "status": "canceled", "decision_note": "stale_generation_on_wait"}
            if rec["status"] != "pending":
                return rec
            exp = float(rec.get("expires_at") or 0.0)
            if (exp > 0 and now >= exp) or (self._liveness_fn(rec["owner_pid"], rec["owner_ctime"]) is Liveness.DEAD):
                def _do_sweep():
                    with open_db(self.db_path) as conn:
                        with write_tx(conn):
                            self._sweep_locked(conn, time.time())
                self._with_schema_retry(_do_sweep)
                self._bump()
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return rec
            with self._lock:
                if self._gen == seen_gen:
                    self._cond.wait(timeout=min(1.0, remaining))

    def decide_permission(
        self,
        request_id: str,
        approved: bool,
        *,
        note: str = "",
        expected_generation: Optional[int] = None,
    ) -> Dict[str, Any]:
        if type(approved) is not bool:
            raise ValueError("approved must be a boolean")
        next_status = "approved" if approved else "denied"

        def _op() -> Dict[str, Any]:
            swept = False
            conflict_err: Optional[str] = None
            missing = False
            updated_rec: Optional[Dict[str, Any]] = None
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    now = time.time()
                    swept = self._sweep_locked(conn, now)
                    row = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (request_id,)).fetchone()
                    if row is None:
                        missing = True
                    elif str(row["status"]) != "pending":
                        conflict_err = f"permission already {row['status']}"
                    elif expected_generation is not None and int(row["generation"]) != int(expected_generation):
                        conflict_err = "stale generation for permission decision"
                    else:
                        decide_now = time.time()
                        cur = conn.execute(
                            """
                            UPDATE permission_holds
                            SET status = ?, decision_note = ?, decided_at = ?
                            WHERE request_id = ? AND status = 'pending' AND (expires_at = 0.0 OR expires_at > ?)
                            """,
                            (next_status, str(note or "")[:300], decide_now, request_id, decide_now),
                        )
                        if cur.rowcount == 0:
                            conflict_err = "permission already decided or expired"
                        else:
                            updated = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (request_id,)).fetchone()
                            updated_rec = self._row_to_permission(updated)
            if swept or updated_rec is not None:
                self._bump()
            if missing:
                raise KeyError(f"permission request not found: {request_id}")
            if conflict_err is not None:
                raise PermissionConflictError(conflict_err)
            return updated_rec  # type: ignore[return-value]
        return self._with_schema_retry(_op)

    def cancel_permission(self, request_id: str, *, note: str = "turn_ended") -> Optional[Dict[str, Any]]:
        req_id = str(request_id or "").strip()
        if not req_id:
            return None
        def _op() -> Optional[Dict[str, Any]]:
            updated_rec: Optional[Dict[str, Any]] = None
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    now = time.time()
                    cur = conn.execute(
                        "UPDATE permission_holds SET status = 'canceled', decision_note = ?, decided_at = ? WHERE request_id = ? AND status = 'pending'",
                        (str(note or "turn_ended")[:300], now, req_id),
                    )
                    if cur.rowcount:
                        row = conn.execute("SELECT * FROM permission_holds WHERE request_id = ?", (req_id,)).fetchone()
                        updated_rec = self._row_to_permission(row) if row is not None else None
            if updated_rec is not None:
                self._bump()
            return updated_rec
        return self._with_schema_retry(_op)

    def list_pending(self) -> List[Dict[str, Any]]:
        def _op() -> List[Dict[str, Any]]:
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    swept = self._sweep_locked(conn, time.time())
                    rows = conn.execute("SELECT * FROM permission_holds WHERE status = 'pending' ORDER BY created_at ASC").fetchall()
            if swept:
                self._bump()
            return [self._row_to_permission(r) for r in rows]
        return self._with_schema_retry(_op)

    def snapshot(self) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            with open_db(self.db_path) as conn:
                with write_tx(conn):
                    swept = self._sweep_locked(conn, time.time())
                    s_rows = conn.execute("SELECT * FROM agent_sessions WHERE status != 'offline' ORDER BY agent, updated_at DESC").fetchall()
                    p_rows = conn.execute("SELECT * FROM permission_holds WHERE status = 'pending' ORDER BY created_at ASC").fetchall()
            if swept:
                self._bump()
            return {
                "sessions": [self._row_to_session(r) for r in s_rows],
                "pending_permissions": [self._row_to_permission(r) for r in p_rows],
            }
        return self._with_schema_retry(_op)

    def presence_summary(self) -> Dict[str, Dict[str, Any]]:
        return _aggregate_presence(self.snapshot()["sessions"])


def read_board_presence(db_path: os.PathLike[str] | str, *, liveness_fn=check_liveness) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Pure mode=ro single-snapshot presence & pending permissions query (zero DDL / zero write lock)."""
    path = Path(db_path)
    if not path.is_file():
        return _aggregate_presence([]), []
    try:
        uri = f"{path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN")
            s_rows = conn.execute("SELECT * FROM agent_sessions WHERE status != 'offline' ORDER BY agent, updated_at DESC").fetchall()
            p_rows = conn.execute("SELECT * FROM permission_holds WHERE status = 'pending' ORDER BY created_at ASC").fetchall()
            conn.execute("COMMIT")
        finally:
            conn.close()
    except (OSError, sqlite3.Error, ValueError):
        return _aggregate_presence([]), []

    live_sessions = [
        SessionRegistry._row_to_session(r)
        for r in s_rows
        if liveness_fn(int(r["owner_pid"]), int(r["owner_ctime"])) is not Liveness.DEAD
    ]
    now = time.time()
    pending = [
        SessionRegistry._row_to_permission(r)
        for r in p_rows
        if (float(r["expires_at"] or 0.0) == 0.0 or now < float(r["expires_at"]))
        and liveness_fn(int(r["owner_pid"]), int(r["owner_ctime"])) is not Liveness.DEAD
    ]
    return _aggregate_presence(live_sessions), pending
