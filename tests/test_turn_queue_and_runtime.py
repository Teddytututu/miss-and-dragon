"""Unit tests for Stage 3 board.turn_queue, board.engine_runtime, and scripts.native_agent_mux."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import time
import unittest

from board import engine_runtime as er, session_registry as sr, turn_queue as tq
from scripts import native_agent_mux as mux

_FAKE_STREAM = r"""
import json, os, sys, time
mode = sys.argv[1]
for line in sys.stdin:
    msg = json.loads(line)
    if mode == "slow":
        if msg["message"]["content"] == "slow":
            time.sleep(0.5)
            sys.stdout.write(json.dumps({"type": "result", "result": "ans-slow"}) + "\n")
        else:
            sys.stdout.write(json.dumps({"type": "result", "result": "ans-fast"}) + "\n")
    else:
        ep = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
        ans = f"{ep}:{msg['message']['content']}"
        sys.stdout.write(json.dumps({"type": "system", "session_id": "s-ok"}) + "\n")
        sys.stdout.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": ans}]}}) + "\n")
        sys.stdout.write(json.dumps({"type": "result", "result": ans}) + "\n")
    sys.stdout.flush()
"""


class TurnQueueRuntimeTests(unittest.TestCase):
    def test_batching_timeout_and_dedup(self):
        q = tq.InboundTurnQueue()
        q.enqueue("1", mode_hash="a")
        q.enqueue("2", mode_hash="a")
        q.enqueue("stop", mode_hash="a", isolate=True)
        q.enqueue("3", mode_hash="a")
        self.assertEqual([x.text for x in q.pop_next_batch(0.0)], ["1", "2"])
        self.assertEqual([x.text for x in q.pop_next_batch(0.0)], ["stop"])
        self.assertEqual([x.text for x in q.pop_next_batch(0.0)], ["3"])

        outq = tq.OutboundDeliveryQueue()
        t0 = time.monotonic()
        self.assertEqual(outq.drain_with(lambda _: None, timeout=0.1), (0, 0))
        self.assertGreaterEqual(time.monotonic() - t0, 0.08)

    def test_stream_json_dedup_timeout_isolation_and_mux_cycle(self):
        tr = er.StreamJsonTransport([sys.executable, "-u", "-c", _FAKE_STREAM, "normal"], er.CLAUDE_CODEC)
        try:
            out = tr.send_turn("hello", timeout=5.0)
            self.assertEqual(out["status"], "completed")
            self.assertEqual(out["summary"], "cli:hello")
        finally:
            tr.close()

        tr_slow = er.StreamJsonTransport([sys.executable, "-u", "-c", _FAKE_STREAM, "slow"], er.CLAUDE_CODEC)
        try:
            self.assertEqual(tr_slow.send_turn("slow", timeout=0.12)["status"], "cancelled")
            r2 = tr_slow.send_turn("fast", timeout=5.0)
            self.assertEqual(r2["status"], "completed")
            self.assertEqual(r2["summary"], "ans-fast")
        finally:
            tr_slow.close()

        class _Bus:
            def __init__(self):
                self.acks = []

            def wait_for_events(self, role, session, timeout=0.0, advance=False):
                return {
                    "journal_id": "j1",
                    "seq": 2,
                    "events": [
                        {"seq": 1, "kind": "message", "payload": {"body": "a"}},
                        {"seq": 2, "kind": "exchange", "payload": {"body": "b"}},
                    ],
                }

            def ack_cursor(self, role, session, seq, expected_journal_id=""):
                self.acks.append((seq, expected_journal_id))
                return seq

        class _FT:
            def __init__(self):
                self.sent = []

            def send_turn(self, text, timeout=300.0):
                self.sent.append(text)
                return {"status": "completed"}

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as td:
            reg = sr.SessionRegistry(Path(td) / "native_wake.sqlite3", liveness_fn=lambda p, c: sr.Liveness.ALIVE)
            reg.register_session("Claude", "ide", transport="ide", status="active", pid=10, create_time=1)
            bus, ft = _Bus(), _FT()
            sup = er.ManagedSessionSupervisor("Claude", reg, lambda: ft)
            st = {}
            self.assertTrue(mux.run_mux_cycle(bus, sup, "Claude", "mux-default", st, timeout=0.0, yield_sleep=0.0)["yielded"])
            self.assertEqual(bus.acks, [])
            reg.register_session("Claude", "ide", transport="ide", status="offline", pid=10, create_time=1)
            res = mux.run_mux_cycle(bus, sup, "Claude", "mux-default", st, timeout=0.0, yield_sleep=0.0)
            self.assertEqual(len(ft.sent), 2)
            self.assertIn("a", ft.sent[0])
            self.assertIn("b", ft.sent[1])
            self.assertEqual(res["acked_seq"], 2)
            sup.shutdown()


if __name__ == "__main__":
    unittest.main()
