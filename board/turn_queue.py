"""Mode-aware inbound turn batching, serialized outbound FIFO, and idempotent turn finalizer.

Pure Python 3.11+ stdlib. Absorbs slopus/happy's MessageQueue2, OutgoingMessageQueue,
and single-exit terminal-state cleanup invariants with zero external dependencies.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Tuple
import uuid

TERMINAL_STATES = frozenset({"completed", "cancelled", "failed"})


@dataclass(frozen=True)
class QueuedMessage:
    text: str
    seq: int = 0
    mode_hash: str = "default"
    isolate: bool = False
    meta: Dict[str, Any] = field(default_factory=dict)
    enqueued_at: float = field(default_factory=time.monotonic)


class InboundTurnQueue:
    """Batches consecutive messages sharing mode_hash; isolate=True forms a two-sided barrier."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._items: Deque[QueuedMessage] = deque()
        self._closed = False

    def enqueue(
        self,
        text: str,
        *,
        seq: int = 0,
        mode_hash: str = "default",
        isolate: bool = False,
        meta: Optional[Mapping[str, Any]] = None,
    ) -> QueuedMessage:
        item = QueuedMessage(
            text=str(text),
            seq=int(seq),
            mode_hash=str(mode_hash or "default"),
            isolate=bool(isolate),
            meta=dict(meta or {}),
        )
        with self._lock:
            if self._closed:
                raise RuntimeError("inbound turn queue is closed")
            self._items.append(item)
            self._cond.notify()
        return item

    def pop_next_batch(self, timeout: Optional[float] = None) -> List[QueuedMessage]:
        """Return one batch matching MessageQueue2 barrier rules, or [] on timeout/close."""
        deadline = None if timeout is None else (time.monotonic() + max(0.0, float(timeout)))
        with self._lock:
            while not self._items and not self._closed:
                if deadline is None:
                    self._cond.wait()
                else:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        return []
                    self._cond.wait(timeout=rem)
            if not self._items:
                return []
            head = self._items.popleft()
            batch = [head]
            if head.isolate:
                return batch
            while self._items:
                nxt = self._items[0]
                if nxt.isolate or nxt.mode_hash != head.mode_hash:
                    break
                batch.append(self._items.popleft())
            return batch

    def requeue_front(self, items: List[QueuedMessage]) -> None:
        if not items:
            return
        with self._lock:
            for item in reversed(items):
                self._items.appendleft(item)
            self._cond.notify()

    def peek_first_seq(self) -> Optional[int]:
        with self._lock:
            return int(self._items[0].seq) if self._items else None

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._cond.notify_all()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class OutboundDeliveryQueue:
    """Single-consumer FIFO preserving strict head-of-line ordering across retries."""

    def __init__(self, *, max_retries: int = 2, retry_delay: float = 0.05) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._items: Deque[Any] = deque()
        self._closed = False
        self._draining = False
        self.max_retries = max(0, int(max_retries))
        self.retry_delay = max(0.0, float(retry_delay))

    def enqueue(self, item: Any) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("outbound queue is closed")
            self._items.append(item)
            self._cond.notify()

    def drain_with(
        self,
        send_fn: Callable[[Any], None],
        *,
        timeout: Optional[float] = None,
        on_error: Optional[Callable[[Any, Exception], None]] = None,
    ) -> Tuple[int, int]:
        """Deliver queued items FIFO. timeout=None waits forever, 0 is nonblocking, >0 waits up to timeout."""
        delivered = 0
        failed = 0
        deadline = None if timeout is None else (time.monotonic() + max(0.0, float(timeout)))
        with self._lock:
            if self._draining:
                raise RuntimeError("concurrent drain_with is not allowed")
            self._draining = True
        try:
            while True:
                with self._lock:
                    while not self._items and not self._closed:
                        if deadline is None:
                            self._cond.wait()
                        else:
                            rem = deadline - time.monotonic()
                            if rem <= 0:
                                return delivered, failed
                            self._cond.wait(timeout=rem)
                    if not self._items:
                        return delivered, failed
                    head = self._items[0]
                ok = False
                last_exc: Optional[Exception] = None
                for attempt in range(self.max_retries + 1):
                    try:
                        send_fn(head)
                        ok = True
                        break
                    except Exception as exc:
                        last_exc = exc
                        if attempt >= self.max_retries:
                            break
                        if self.retry_delay > 0:
                            time.sleep(self.retry_delay)
                with self._lock:
                    if self._items and self._items[0] is head:
                        self._items.popleft()
                if ok:
                    delivered += 1
                else:
                    failed += 1
                    if on_error is not None and last_exc is not None:
                        try:
                            on_error(head, last_exc)
                        except Exception:
                            pass
        finally:
            with self._lock:
                self._draining = False
                self._cond.notify_all()

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._cond.notify_all()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class TurnFinalizer:
    """Guarantees every turn finalizes exactly once, with bounded terminal-history retention."""

    def __init__(self, *, max_history: int = 512) -> None:
        self._lock = threading.Lock()
        self._max_history = max(16, int(max_history))
        self._states: Dict[str, str] = {}
        self._outcomes: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._hooks: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}

    def begin(self, turn_id: Optional[str] = None) -> str:
        tid = (turn_id or uuid.uuid4().hex[:12]).strip()
        with self._lock:
            if tid in self._states:
                raise ValueError(f"turn already registered: {tid}")
            self._states[tid] = "running"
            self._hooks[tid] = []
        return tid

    def on_finalize(self, turn_id: str, callback: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if turn_id in self._outcomes:
                outcome = dict(self._outcomes[turn_id])
            elif self._states.get(turn_id) == "running":
                self._hooks.setdefault(turn_id, []).append(callback)
                return
            else:
                return
        callback(outcome)

    def finalize(self, turn_id: str, status: str, *, summary: str = "", error: str = "") -> bool:
        """Transition a registered running turn to terminal status once; run every cleanup hook safely."""
        if status not in TERMINAL_STATES:
            raise ValueError(f"invalid terminal status: {status!r}")
        with self._lock:
            if self._states.get(turn_id) != "running":
                return False
            outcome = {
                "turn_id": turn_id,
                "status": status,
                "summary": str(summary or ""),
                "error": str(error or ""),
                "finished_at": time.time(),
            }
            self._states[turn_id] = status
            self._outcomes[turn_id] = outcome
            self._outcomes.move_to_end(turn_id)
            while len(self._outcomes) > self._max_history:
                old_tid, _ = self._outcomes.popitem(last=False)
                if self._states.get(old_tid) in TERMINAL_STATES:
                    self._states.pop(old_tid, None)
            callbacks = self._hooks.pop(turn_id, [])
        for cb in callbacks:
            try:
                cb(dict(outcome))
            except Exception:
                continue
        return True

    def release(self, turn_id: str) -> None:
        """Explicitly drop a terminal turn outcome once collected."""
        with self._lock:
            if self._states.get(turn_id) in TERMINAL_STATES:
                self._states.pop(turn_id, None)
                self._outcomes.pop(turn_id, None)
                self._hooks.pop(turn_id, None)

    def status_of(self, turn_id: str) -> Optional[str]:
        with self._lock:
            return self._states.get(turn_id)

    def outcome_of(self, turn_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._outcomes.get(turn_id)
            return dict(row) if row is not None else None
