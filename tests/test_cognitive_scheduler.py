"""Tests for deterministic human-cognition anchors, rejection memory, and slot packing."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
                "progress_lines": [
                    {"id": "proj_kv", "title": "KV缓存实验", "auto_gpu": True},
                    {"id": "proj_other", "title": "另一项目", "auto_gpu": False},
                ],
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

    def test_slot_packing_strict_single_project_respects_prereqs_and_avoids_busy_window(self):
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
        for s in slots:
            self.assertEqual(len({it["project_id"] for it in s["items"]}), 1)
        first = slots[0]
        # 20:00–20:30 is busy so scheduler picks conflict-free windows (19:30–19:50 & 21:00–21:20)
        self.assertEqual((first["start"], first["end"]), ("19:30", "19:50"))
        self.assertEqual(first["primary_project"], "proj_kv")
        self.assertLessEqual(first["used_min"], 20)
        self.assertEqual([x["path"] for x in first["items"]], ["a1.html", "a3.html"])
        # Second distinct project lands in its own separate slot on the same day
        self.assertEqual(slots[1]["primary_project"], "proj_other")
        self.assertEqual((slots[1]["start"], slots[1]["end"]), ("21:00", "21:20"))
        # Dependent a2.html comes strictly after a1.html
        all_paths = [it["path"] for s in slots for it in s["items"]]
        self.assertLess(all_paths.index("a1.html"), all_paths.index("a2.html"))

    def test_record_focus_and_read_and_recap_line(self):
        old_dt = self.now - timedelta(days=3)
        cog.record_focus(self.root, text="KV缓存实验今天先别改参数", project_lines=[{"id": "proj_kv", "title": "KV缓存实验"}], now=old_dt)
        cog.record_read(self.root, path="baseline.html", title="KV 基线结论", project_id="proj_kv", now=old_dt)
        self.assertEqual(cog.load_state(self.root)["anchors"]["proj_kv"]["last_read_title"], "KV 基线结论")
        cog.enqueue_delta(self.root, path="delta.html", title="T205 新对照", project_id="proj_kv", change_note="结果不支持旧假设", now=self.now)
        cog.sync_and_pack(self.root, now=self.now)
        slot = cog.load_state(self.root)["scheduled_slots"][0]
        self.assertIn("3 天", slot["recap_line"])
        self.assertIn("KV 基线结论", slot["recap_line"])
        self.assertEqual(slot["items"][0]["title"], "新对照")
        self.assertEqual(slot["items"][0]["delta_kind"], "overturned")

    def test_extract_digest_project_into_schedule_and_ack(self):
        rep = self.root / "r.html"
        rep.write_text('<html><body><h1>KV 压缩对照</h1><p class="lead"><b>验证通过，显存下降 30%。</b></p></body></html>', encoding="utf-8")
        cog.enqueue_delta(self.root, path="r.html", title="T301 交付成果", project_id="proj_kv", now=self.now)
        cog.sync_and_pack(self.root, now=self.now)
        raw_sched = [{"date": "12-22", "items": [{"time": "09:00–10:00", "what": "晨会", "kind": "课"}]}]
        projected = cog.project_into_schedule(
            raw_sched,
            cog.load_state(self.root),
            project_labels={"proj_kv": "KV缓存实验"},
            url_resolver=lambda p: "/reader/" + p,
            now=self.now,
        )
        self.assertEqual(len(raw_sched[0]["items"]), 1)
        cog_item = projected[0]["items"][1]
        self.assertTrue(cog_item["is_cognition_slot"])
        self.assertEqual(cog_item["items"][0]["title"], "KV 压缩对照")
        self.assertEqual(cog_item["items"][0]["delta_kind"], "confirmed")
        self.assertEqual(cog_item["items"][0]["reader_url"], "/reader/r.html")
        ack = cog.acknowledge_slot(self.root, cog_item["slot_id"], now=self.now)
        self.assertTrue(ack["ok"])
        self.assertEqual(ack["remaining_slots"], 0)
        self.assertEqual(cog.load_state(self.root)["anchors"]["proj_kv"]["last_approved_title"], "KV 压缩对照")


if __name__ == "__main__":
    unittest.main()
