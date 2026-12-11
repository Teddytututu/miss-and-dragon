"""Tests for idle_ring, run_dream_tidy, and run_patrol_hooks wiring."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

from board.idle_ring import record_and_check_idle
from scripts.run_dream_tidy import run_dream_tidy, safe_link_mtime
from scripts.run_patrol_hooks import run_patrol_once

T0 = datetime(2026, 12, 11, 4, 0, 0, tzinfo=timezone.utc)


class PatrolWiringV064Tests(unittest.TestCase):
    def test_idle_ring_ignores_stale_and_alerts_after_300s(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hist = Path(td) / "gpu_idle_ring.json"
            stale_snap = {"observed_at": T0.isoformat(), "stale": True, "rows": [{"card": 1, "state": "idle"}]}
            self.assertIsNone(record_and_check_idle(hist, stale_snap, approved_pending_count=2))
            self.assertFalse(hist.exists())

            for sec in (0, 150):
                snap = {"observed_at": (T0 + timedelta(seconds=sec)).isoformat(), "stale": False, "rows": [{"card": 1, "state": "idle"}]}
                self.assertIsNone(record_and_check_idle(hist, snap, approved_pending_count=2))

            snap_300 = {"observed_at": (T0 + timedelta(seconds=300)).isoformat(), "stale": False, "rows": [{"card": 1, "state": "idle"}]}
            msg = record_and_check_idle(hist, snap_300, approved_pending_count=2)
            self.assertIsInstance(msg, str)
            self.assertIn("#1", msg or "")

    def test_dream_tidy_idempotent_when_unfinished_note_exists(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ov = Path(td) / "overview.json"
            ov.write_text(json.dumps({
                "todo": [{"id": "todo-dt-open", "note_kind": "dream_tidy", "status": "pending_review"}],
                "links": [{"id": "kv_draft_1", "title": "KV-cache quantization draft", "draft": True, "approved": False, "updated_at": (T0 - timedelta(days=10)).isoformat()}],
            }), encoding="utf-8")
            res = run_dream_tidy(ov, now=T0)
            self.assertEqual(res["action"], "skipped_existing")
            self.assertEqual(len(json.loads(ov.read_text(encoding="utf-8"))["todo"]), 1)

    def test_dream_tidy_out_of_bounds_path_returns_none_safely(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "files"
            base.mkdir()
            outside = Path(td) / "outside_kv_notes.md"
            outside.write_text("kv-cache draft outside", encoding="utf-8")
            inside = base / "kv_eviction_draft.md"
            inside.write_text("kv-cache eviction draft", encoding="utf-8")
            old_ts = (T0 - timedelta(days=9)).timestamp()
            os.utime(outside, (old_ts, old_ts))
            os.utime(inside, (old_ts, old_ts))

            self.assertIsNone(safe_link_mtime(base, "../outside_kv_notes.md"))
            self.assertIsNotNone(safe_link_mtime(base, "kv_eviction_draft.md"))

            ov = base / "overview.json"
            ov.write_text(json.dumps({
                "todo": [],
                "links": [
                    {"path": "../outside_kv_notes.md", "title": "Traversal kv draft", "draft": True, "approved": False},
                    {"path": "kv_eviction_draft.md", "title": "KV-cache eviction draft", "draft": True, "approved": False},
                ],
            }), encoding="utf-8")
            res = run_dream_tidy(ov, files_root=base, now=T0)
            self.assertEqual(res["action"], "created")
            self.assertEqual(res["stale_count"], 1)

    def test_patrol_dedups_duplicate_messages_and_30m_low_runway(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ov, cur, out, msg_f = Path(td) / "ov.json", Path(td) / "cur.json", Path(td) / "out.jsonl", Path(td) / "msg.jsonl"
            ov.write_text(json.dumps({
                "progress_lines": [{"line": "KV-Cache Compression", "auto_gpu": True}],
                "tickets": [{"id": "T1", "approved": True, "status": "pending", "gpu_hours": 6.0}],
                "todo": [],
            }), encoding="utf-8")
            m1 = json.dumps({"seq": 1, "id": "m1", "who": "owner", "body": "#exp run kv-cache int4 ablation --seed 42", "parent_id": "n0"}) + "\n" + json.dumps({"seq": 2, "id": "m2", "author": "guest", "body": "#exp ignored guest"})
            msg_f.write_text(m1 + "\n", encoding="utf-8")

            r1 = run_patrol_once(ov, cur, out, msg_f, now=T0)
            self.assertEqual((r1["route_a_count"], r1["emitted"]), (1, 2))

            msg_f.write_text(m1 + "\n" + m1 + "\n", encoding="utf-8")
            r2 = run_patrol_once(ov, cur, out, msg_f, now=T0 + timedelta(minutes=10))
            self.assertEqual((r2["route_a_count"], r2["emitted"], r2["trigger_reason"]), (0, 0, "low_runway_deduped"))

            r3 = run_patrol_once(ov, cur, out, msg_f, now=T0 + timedelta(minutes=31))
            self.assertEqual(r3["emitted"], 1)
            self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 3)

    def test_patrol_route_b_ack_does_not_write_outbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ov, cur, out, msg_f = Path(td) / "ov.json", Path(td) / "cur.json", Path(td) / "out.jsonl", Path(td) / "msg.jsonl"
            ov.write_text(json.dumps({
                "progress_lines": [{"line": "KV-Cache Compression", "auto_gpu": True}],
                "tickets": [{"id": "T9", "approved": True, "status": "pending", "gpu_hours": 30.0}],
                "todo": [],
            }), encoding="utf-8")
            msg_f.write_text(
                json.dumps({"seq": 1, "author": "owner", "text": "好的"}) + "\n"
                + json.dumps({"seq": 2, "author": "owner", "text": "收到"}) + "\n",
                encoding="utf-8",
            )
            res = run_patrol_once(ov, cur, out, msg_f, now=T0)
            self.assertEqual((res["route_a_count"], res["route_b_count"], res["emitted"]), (0, 2, 0))
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
