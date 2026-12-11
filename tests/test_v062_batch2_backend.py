"""Unit tests for replenish_gate, dream_tidy, and idle_anomaly pure functions."""
from datetime import datetime, timedelta, timezone
import unittest

from board.dream_tidy import build_tidy_note, collect_stale_items
from board.idle_anomaly import detect_idle_anomaly
from board.replenish_gate import apply_batch_decision, should_trigger, validate_candidate

NOW = datetime(2026, 12, 11, 4, 0, 0, tzinfo=timezone.utc)


def _valid_item(item_id: str = "T208", cmd: str = "python eval_kv.py", vram: float = 18.0) -> dict:
    return {
        "item_id": item_id,
        "label": f"Arm {item_id}",
        "cmd": cmd,
        "cwd": "/workspace/kv-cache",
        "gpu_hours": 6.5,
        "keywords": ["kv_evict_uniform"],
        "dry_run": {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": vram},
    }


class Batch2BackendTests(unittest.TestCase):
    def test_c1_fake_runway_does_not_mask_low_approved_hours(self):
        tickets = [
            {"id": "T1", "approved": True, "status": "pending", "gpu_hours": 8.0},
            {"id": "T2", "approved": False, "status": "pending_review", "gpu_hours": 20.0},
            {"id": "T3", "approved": False, "status": "staged", "gpu_hours": 15.0},
            {"id": "T4", "approved": True, "status": "running", "gpu_hours": 12.0},
        ]
        verdict = should_trigger(tickets, todo_notes=[], now=NOW, threshold_hours=24.0)
        self.assertTrue(verdict.trigger)
        self.assertEqual(verdict.approved_pending_hours, 8.0)

    def test_c2_wip_cap_at_four_trips_circuit_breaker(self):
        tickets = [{"id": "T1", "approved": True, "status": "pending", "gpu_hours": 4.0}]
        notes = [{"id": f"n{i}", "note_kind": "replenish_batch", "status": "pending_review"} for i in range(4)]
        verdict = should_trigger(tickets, todo_notes=notes, now=NOW)
        self.assertFalse(verdict.trigger)
        self.assertEqual(verdict.reason, "wip_cap_reached")

    def test_c3_stop_loss_cooldown_blocks_retrigger(self):
        notes = [{
            "id": "sl1",
            "note_kind": "stop_loss",
            "status": "done",
            "done": True,
            "cooldown_until": (NOW + timedelta(minutes=30)).isoformat(),
        }]
        verdict = should_trigger(tickets=[], todo_notes=notes, now=NOW)
        self.assertFalse(verdict.trigger)
        self.assertEqual(verdict.reason, "stop_loss_cooldown")

    def test_c4_tree_archive_matches_keywords_without_broad_substring_false_positives(self):
        archive = [{"id": "arch1", "title": "旧版实验 v3", "keywords": ["legacy_drop", "v3"]}]
        bad = {
            "project": "KV 缓存压缩",
            "origin": "agent",
            "dependency_kind": "independent",
            "cited_link_ids": ["demo/cache-findings.html"],
            "short_title": "重测旧路线",
            "items": [_valid_item(cmd="python run.py --mode legacy_drop")],
        }
        res_bad = validate_candidate(
            bad,
            progress_lines=[{"line": "KV 缓存压缩", "auto_gpu": True}],
            links=[{"path": "demo/cache-findings.html", "approved": True, "draft": False}],
            tree_archive=archive,
            existing_tickets=[],
        )
        self.assertFalse(res_bad.ok)
        self.assertIn("archived_route_collision:legacy_drop", res_bad.errors)

        good = {**bad, "short_title": "旧版实验对照 v30", "items": [_valid_item(cmd="python run_v30.py")]}
        res_good = validate_candidate(
            good,
            progress_lines=[{"line": "KV 缓存压缩", "auto_gpu": True}],
            links=[{"path": "demo/cache-findings.html", "approved": True, "draft": False}],
            tree_archive=archive,
            existing_tickets=[],
        )
        self.assertTrue(res_good.ok, res_good.errors)

    def test_c5_sequential_depth_one_stages_but_depth_two_rejects(self):
        existing = [
            {"id": "T100", "status": "running", "approved": True},
            {"id": "T101", "status": "staged", "approved": False, "parent_ticket_id": "T100"},
        ]
        base = {
            "project": "KV 缓存压缩",
            "origin": "agent",
            "dependency_kind": "sequential",
            "branch_condition": "if_pass",
            "items": [_valid_item("T102")],
        }
        projects = [{"line": "KV 缓存压缩", "auto_gpu": True}]
        ok_d1 = validate_candidate({**base, "parent_ticket_id": "T100"}, projects, [], [], existing)
        self.assertTrue(ok_d1.ok)
        self.assertEqual(ok_d1.target_status, "staged")

        bad_d2 = validate_candidate({**base, "parent_ticket_id": "T101"}, projects, [], [], existing)
        self.assertFalse(bad_d2.ok)
        self.assertIn("sequential_depth_exceeded", bad_d2.errors)

    def test_c6_dry_run_failure_or_vram_overflow_rejected(self):
        bad_item = _valid_item("T208", vram=26.5)
        bad_item["dry_run"]["write_ok"] = False
        cand = {"project": "KV 缓存压缩", "origin": "human", "dependency_kind": "independent", "items": [bad_item]}
        res = validate_candidate(cand, [{"line": "KV 缓存压缩", "auto_gpu": True}], [], [], [], max_vram_gb=24.0)
        self.assertFalse(res.ok)
        self.assertIn("dry_run_failed:T208", res.errors)

    def test_c7_batch_partial_approve_and_reject_requires_reason(self):
        note = {
            "id": "n1",
            "note_kind": "replenish_batch",
            "project": "KV 缓存压缩",
            "items": [_valid_item("T208"), _valid_item("T209")],
        }
        with self.assertRaises(ValueError):
            apply_batch_decision(note, approved_item_ids={"T208"}, reject_reasons={}, decided_at=NOW)

        dec = apply_batch_decision(
            note,
            approved_item_ids={"T208"},
            reject_reasons={"T209": "Wait for arm T208 first"},
            decided_at=NOW,
        )
        self.assertEqual([t["id"] for t in dec.enqueued_tickets], ["T208"])
        self.assertTrue(dec.enqueued_tickets[0]["approved"])
        self.assertEqual([a["id"] for a in dec.archived_rejections], ["T209"])
        self.assertEqual(dec.archived_rejections[0]["reason"], "Wait for arm T208 first")

    def test_c8_idle_anomaly_threshold_and_telemetry_gap_guard(self):
        snaps_299 = [
            {"ts": NOW.isoformat(), "free_gpu_ids": [2]},
            {"ts": (NOW + timedelta(seconds=150)).isoformat(), "free_gpu_ids": [2]},
            {"ts": (NOW + timedelta(seconds=299)).isoformat(), "free_gpu_ids": [2]},
        ]
        self.assertIsNone(detect_idle_anomaly(snaps_299, approved_pending_count=2, min_idle_seconds=300))

        snaps_300 = [
            {"ts": NOW.isoformat(), "free_gpu_ids": [2]},
            {"ts": (NOW + timedelta(seconds=150)).isoformat(), "free_gpu_ids": [2]},
            {"ts": (NOW + timedelta(seconds=300)).isoformat(), "free_gpu_ids": [2]},
        ]
        msg = detect_idle_anomaly(snaps_300, approved_pending_count=2, min_idle_seconds=300)
        self.assertIsNotNone(msg)
        self.assertIn("#2", msg)

        snaps_gap = [
            {"ts": NOW.isoformat(), "free_gpu_ids": [2]},
            {"ts": (NOW + timedelta(seconds=600)).isoformat(), "free_gpu_ids": [2]},
        ]
        self.assertIsNone(detect_idle_anomaly(snaps_gap, approved_pending_count=2, min_idle_seconds=300, max_gap_seconds=180))

    def test_c9_dream_tidy_path_key_mtime_fallback_and_blocker_exemption(self):
        overview = {
            "links": [
                {"path": "demo/exact7.html", "title": "Exact 7d", "draft": True, "approved": False, "updated_at": (NOW - timedelta(days=7)).isoformat()},
                {"path": "demo/stale8.html", "title": "Stale 8.5d", "draft": True, "approved": False},
            ],
            "tasks": [
                {"id": "T_blocker", "status": "todo", "blocking": True, "updated_at": (NOW - timedelta(days=20)).isoformat()},
                {"id": "T_stale15", "status": "todo", "blocking": False, "updated_at": (NOW - timedelta(days=15)).isoformat()},
            ],
        }
        mtime_map = {"demo/stale8.html": NOW - timedelta(days=8, hours=12)}
        stale = collect_stale_items(overview, now=NOW, draft_days=7, task_days=14, link_mtime=mtime_map.get)
        self.assertEqual([x.item_id for x in stale], ["T_stale15", "demo/stale8.html"])
        note = build_tidy_note(stale, now=NOW)
        self.assertEqual(note["note_kind"], "dream_tidy")
        self.assertNotIn("task", note)


if __name__ == "__main__":
    unittest.main()
