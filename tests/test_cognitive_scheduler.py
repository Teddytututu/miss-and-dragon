"""Tests for deterministic human-cognition anchors, rejection memory, and slot packing."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board import cognitive_scheduler as cog
from board import replenish_gate


class CognitiveSchedulerTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        (self.root / "overview.json").write_text(
            json.dumps({
                "progress_lines": [{"id": "proj_kv", "title": "KV缓存实验", "auto_gpu": True}],
                "links": [],
                "schedule": [{"date": "12-22", "items": [{"time": "20:00–20:30", "what": "晚间会议"}]}],
            }),
            encoding="utf-8",
        )
        self.now = datetime(2026, 12, 22, 10, 0, tzinfo=timezone(timedelta(hours=8)))

    def test_approval_advances_anchor_and_clears_delta(self):
        cog.enqueue_delta(self.root, path="r1.html", title="报告1", project_id="proj_kv", now=self.now)
        self.assertEqual(len(cog.load_state(self.root)["unsynced_deltas"]), 1)
        cog.record_approval(self.root, path="r1.html", title="报告1", project_id="proj_kv", ticket_ids=["T101"], now=self.now)
        st = cog.load_state(self.root)
        self.assertEqual(st["anchors"]["proj_kv"]["last_approved_path"], "r1.html")
        self.assertIn("T101", st["anchors"]["proj_kv"]["approved_ticket_ids"])
        self.assertEqual(st["unsynced_deltas"], [])

    def test_rejection_blocks_candidate_via_replenish_gate(self):
        cog.record_rejection(self.root, project_id="proj_kv", reason="欠训练8步1e-6，禁止重复提议", item_ids=["T900"], now=self.now)
        rules = cog.load_state(self.root)["rejected_rules"]
        self.assertTrue(rules)
        cand = {
            "id": "b1",
            "project_id": "proj_kv",
            "short_title": "补票：尝试 1e-6 小步长复跑",
            "origin": "agent",
            "dependency_kind": "independent",
            "items": [{"item_id": "T901", "cmd": "python train.py --lr 1e-6", "cwd": "/work", "dry_run": {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": 12.0}}],
        }
        verdict = replenish_gate.validate_candidate(
            cand,
            [{"id": "proj_kv", "auto_gpu": True}],
            [],
            [],
            [],
            rejected_rules=rules,
        )
        self.assertFalse(verdict.ok)
        self.assertTrue(any(e.startswith("rejected_rule_collision:") for e in verdict.errors))

    def test_slot_packing_batches_same_project_respects_prereqs_and_avoids_busy_window(self):
        cog.enqueue_delta(self.root, path="a1.html", title="KV 基础结果", project_id="proj_kv", est_min=8, blocks_gpu=True, now=self.now)
        st = cog.load_state(self.root)
        d_a1 = st["unsynced_deltas"][0]["delta_id"]
        cog.enqueue_delta(self.root, path="b1.html", title="另一项目报告", project_id="proj_other", est_min=8, blocks_gpu=False, now=self.now)
        cog.enqueue_delta(self.root, path="a2.html", title="KV 后续分支", project_id="proj_kv", est_min=8, blocks_gpu=False, prereq_ids=[d_a1], now=self.now)
        cog.enqueue_delta(self.root, path="a3.html", title="KV 第三份超预算", project_id="proj_kv", est_min=10, blocks_gpu=False, now=self.now)

        res = cog.sync_and_pack(self.root, now=self.now)
        self.assertEqual(res["status"], "ok")
        slots = cog.load_state(self.root)["scheduled_slots"]
        self.assertGreaterEqual(len(slots), 2)
        first = slots[0]
        # 20:00–20:30 is busy so scheduler picks a conflict-free window (19:30–19:50)
        self.assertEqual((first["start"], first["end"]), ("19:30", "19:50"))
        self.assertEqual(first["primary_project"], "proj_kv")
        self.assertLessEqual(first["used_min"], 20)
        self.assertEqual([x["path"] for x in first["items"]], ["a1.html", "a3.html"])
        # Dependent a2.html comes strictly after a1.html
        all_paths = [it["path"] for s in slots for it in s["items"]]
        self.assertLess(all_paths.index("a1.html"), all_paths.index("a2.html"))

    def test_record_focus_updates_project_timestamp(self):
        cog.record_focus(self.root, text="KV缓存实验今天先别改参数", project_lines=[{"id": "proj_kv", "title": "KV缓存实验"}], now=self.now)
        self.assertIn("last_focus_at", cog.load_state(self.root)["anchors"]["proj_kv"])


if __name__ == "__main__":
    unittest.main()
