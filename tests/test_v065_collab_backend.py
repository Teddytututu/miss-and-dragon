"""End-to-end offline tests for v065 contract fixes, archive flattening, and Builder/Skeptic orchestrator."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from board.collab_orchestrator import build_context_packet, run_orchestrator_once
from board.idle_ring import record_and_check_idle
from board.inbox_cursor import claim_owner_replies, classify_reply, resolve_parent_note_kind
from board.replenish_gate import flatten_tree_archive, should_trigger, validate_candidate
from scripts.run_dream_tidy import run_dream_tidy, safe_link_mtime
from scripts.run_patrol_hooks import read_queue_extra_hours, run_patrol_once

T0 = datetime(2026, 12, 11, 6, 0, 0, tzinfo=timezone.utc)


def _sample_overview() -> dict:
    return {
        "progress_lines": [{"line": "KV-Cache Compression", "auto_gpu": True}, {"line": "Resume Site", "auto_gpu": False}],
        "links": [{"path": "demo/cache-findings.html", "title": "KV findings", "approved": True, "draft": False}],
        "tree_archive": [{
            "id": "root_arch",
            "title": "Retired branch",
            "children": [{"id": "leaf_arch", "tasks": ["T099"], "keywords": ["uniform_drop_old"], "summary": "长中文描述不应误杀"}],
        }],
        "tickets": [],
        "todo": [],
    }


def _sample_batch(cmd: str = "python eval_kv.py --seed 42") -> dict:
    return {
        "note_kind": "replenish_batch",
        "project": "KV-Cache Compression",
        "origin": "agent",
        "dependency_kind": "independent",
        "cited_link_ids": ["demo/cache-findings.html"],
        "short_title": "KV int4 multi-seed check",
        "what": "Review 1 seed arm",
        "items": [{"item_id": "T301", "label": "Seed 42", "cmd": cmd, "cwd": "/workspace/kv", "gpu_hours": 5.0, "keywords": ["kv_int4"]}],
    }


class CollabBackendV065Tests(unittest.TestCase):
    def test_01_inbox_reads_body_parent_id_note_header_and_skips_deleted_and_guest(self) -> None:
        msgs = [
            {"id": "m1", "author": "guest", "body": "#exp ignore guest"},
            {"id": "m2", "author": "owner_alice", "body": "#exp deleted", "deleted": True},
            {"id": "m3", "author": "owner_alice", "body": "", "images": ["sticker.png"]},
            {"id": "m4", "author": "owner_alice", "parent_id": "b1", "body": "@Claude 便利贴「KV 批审」\n改成 seed 7 重跑"},
        ]
        cur: dict = {}
        claimed, _ = claim_owner_replies(msgs, cur)
        self.assertEqual([m["id"] for m in claimed], ["m4"])
        self.assertEqual(claimed[0]["reply_text"], "改成 seed 7 重跑")
        self.assertEqual(claimed[0]["parent_ref"], "b1")
        notes = [{"id": "n_x", "note_kind": "replenish_batch", "short_title": "KV 批审"}]
        self.assertEqual(resolve_parent_note_kind(claimed[0], notes), "replenish_batch")
        self.assertEqual(classify_reply(claimed[0]["body"], "replenish_batch", []), "route_a_experiment")

    def test_02_inbox_bootstrap_seals_history_without_emitting(self) -> None:
        history = [{"id": "h1", "author": "owner_alice", "body": "#exp old task"}]
        cur: dict = {}
        saved = []
        first, cur = claim_owner_replies(history, cur, persist_cursor=saved.append, bootstrap_if_uninitialized=True)
        self.assertEqual(first, [])
        self.assertTrue(cur["initialized"])
        self.assertEqual(len(saved), 1)
        second, _ = claim_owner_replies([*history, {"id": "h2", "author": "owner_alice", "body": "#exp new task"}], cur, bootstrap_if_uninitialized=True)
        self.assertEqual([m["id"] for m in second], ["h2"])

    def test_03_flatten_tree_archive_catches_nested_children(self) -> None:
        ov = _sample_overview()
        ids, kws = flatten_tree_archive(ov["tree_archive"])
        self.assertIn("T099", ids)
        self.assertIn("leaf_arch", ids)
        self.assertIn("uniform_drop_old", kws)
        cand = _sample_batch(cmd="python eval_kv.py --mode uniform_drop_old")
        cand["items"][0]["dry_run"] = {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": 16.0}
        res = validate_candidate(cand, ov["progress_lines"], ov["links"], ov["tree_archive"], [])
        self.assertFalse(res.ok)
        self.assertIn("archived_route_collision:uniform_drop_old", res.errors)

    def test_04_should_trigger_includes_extra_approved_hours(self) -> None:
        v_low = should_trigger([], [], now=T0, threshold_hours=24.0, extra_approved_hours=3.2)
        self.assertTrue(v_low.trigger)
        self.assertAlmostEqual(v_low.approved_pending_hours, 3.2)
        v_ok = should_trigger([], [], now=T0, threshold_hours=24.0, extra_approved_hours=26.0)
        self.assertFalse(v_ok.trigger)
        self.assertEqual(v_ok.reason, "sufficient_runway")

    def test_05_read_queue_extra_hours_ignores_stale_or_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            qf = Path(td) / "queue.json"
            qf.write_text(json.dumps({"at": (T0 - timedelta(minutes=5)).isoformat(), "tasks": {"T1": {"approved_pending_card_hours_left": 10.5}}}), encoding="utf-8")
            self.assertAlmostEqual(read_queue_extra_hours(qf, T0), 10.5)
            qf.write_text(json.dumps({"at": (T0 - timedelta(minutes=45)).isoformat(), "tasks": {"T1": {"approved_pending_card_hours_left": 10.5}}}), encoding="utf-8")
            self.assertEqual(read_queue_extra_hours(qf, T0), 0.0)

    def test_06_patrol_merges_multiple_ledgers_and_queue_estimate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ov, cur, out, qf = root / "ov.json", root / "cur.json", root / "out.jsonl", root / "q.json"
            m1, m2 = root / "a.jsonl", root / "b.jsonl"
            ov.write_text(json.dumps(_sample_overview()), encoding="utf-8")
            qf.write_text(json.dumps({"at": T0.isoformat(), "tasks": {"T1": {"approved_pending_card_hours_left": 28.0}}}), encoding="utf-8")
            m1.write_text(json.dumps({"id": "x1", "author": "owner", "created_at": T0.isoformat(), "body": "#exp old"}) + "\n", encoding="utf-8")
            m2.write_text(json.dumps({"id": "x1", "author": "owner", "created_at": T0.isoformat(), "body": "#exp old"}) + "\n", encoding="utf-8")
            r_boot = run_patrol_once(ov, cur, out, [m1, m2], now=T0, queue_estimate_path=qf, bootstrap=True)
            self.assertEqual((r_boot["route_a_count"], r_boot["emitted"], r_boot["trigger_reason"]), (0, 0, "sufficient_runway"))

    def test_07_orchestrator_builder_probe_skeptic_approve_posts_note(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ov, out, st = root / "overview.json", root / "outbox.jsonl", root / "state.json"
            ov.write_text(json.dumps(_sample_overview()), encoding="utf-8")
            out.write_text(json.dumps({"kind": "low_runway_replenish"}) + "\n", encoding="utf-8")
            res = run_orchestrator_once(
                root, ov, out, st, {"enabled": True, "max_daily_runs": 6},
                builder_fn=lambda *_: _sample_batch(),
                skeptic_fn=lambda *_: {"verdict": "approve", "reason": "clean ablation"},
                dry_run_probe=lambda *_: {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": 14.0},
                now=T0,
            )
            self.assertEqual((res["status"], res["bucket"], res["skeptic"]), ("posted", "todo", "approve"))
            saved = json.loads(ov.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["todo"]), 1)
            self.assertTrue(saved["todo"][0]["copy_ref"].startswith("[#todo-"))

    def test_08_orchestrator_skeptic_downgrades_to_stop_loss(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ov, out, st = root / "overview.json", root / "outbox.jsonl", root / "state.json"
            ov.write_text(json.dumps(_sample_overview()), encoding="utf-8")
            out.write_text(json.dumps({"kind": "low_runway_replenish"}) + "\n", encoding="utf-8")
            res = run_orchestrator_once(
                root, ov, out, st, {"enabled": True, "max_daily_runs": 6},
                builder_fn=lambda *_: _sample_batch(),
                skeptic_fn=lambda *_: {"verdict": "downgrade_to_stop_loss", "reason": "Wait for running eval", "cooldown_until": (T0 + timedelta(hours=3)).isoformat()},
                dry_run_probe=lambda *_: {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": 14.0},
                now=T0,
            )
            self.assertEqual((res["status"], res["note_kind"]), ("posted", "stop_loss"))

    def test_09_orchestrator_blocks_failed_dry_run_and_supports_skeptic_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ov, out, st = root / "overview.json", root / "outbox.jsonl", root / "state.json"
            ov.write_text(json.dumps(_sample_overview()), encoding="utf-8")
            out.write_text(json.dumps({"kind": "low_runway_replenish"}) + "\n", encoding="utf-8")
            res_fail = run_orchestrator_once(
                root, ov, out, st, {"enabled": True, "max_daily_runs": 6},
                builder_fn=lambda *_: _sample_batch(),
                skeptic_fn=lambda *_: {"verdict": "approve", "reason": "ok"},
                dry_run_probe=lambda *_: {"ok": False, "deps_ok": True, "paths_ok": False, "write_ok": False, "est_vram_gb": 14.0},
                now=T0,
            )
            self.assertEqual(res_fail["status"], "dry_run_rejected")
            self.assertEqual(json.loads(ov.read_text(encoding="utf-8"))["todo"], [])

            with open(out, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"kind": "low_runway_replenish"}) + "\n")

            def _boom(*_):
                raise RuntimeError("quota_exhausted")

            res_fb = run_orchestrator_once(
                root, ov, out, st, {"enabled": True, "max_daily_runs": 6},
                builder_fn=lambda *_: _sample_batch(),
                skeptic_fn=_boom,
                dry_run_probe=lambda *_: {"ok": True, "deps_ok": True, "paths_ok": True, "write_ok": True, "est_vram_gb": 14.0},
                now=T0,
            )
            self.assertEqual(res_fb["status"], "posted")
            self.assertTrue(res_fb["skeptic"].startswith("skeptic_fallback:"))

    def test_shipped_providers_are_off_and_only_read(self) -> None:
        shipped = json.loads((Path(__file__).resolve().parents[1] / "collab-providers.json").read_text(encoding="utf-8"))
        self.assertIs(shipped["enabled"], False)
        self.assertEqual((shipped["builder"]["permission_mode"], shipped["skeptic"]["sandbox"]), ("plan", "read-only"))

    def test_10_orchestrator_enforces_daily_cap_and_context_budget(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ov, out, st = root / "overview.json", root / "outbox.jsonl", root / "state.json"
            ov.write_text(json.dumps(_sample_overview()), encoding="utf-8")
            out.write_text(json.dumps({"kind": "low_runway_replenish"}) + "\n", encoding="utf-8")
            st.write_text(json.dumps({"daily_runs": {T0.strftime("%Y-%m-%d"): 6}, "outbox_offset": 0}), encoding="utf-8")
            res = run_orchestrator_once(root, ov, out, st, {"enabled": True, "max_daily_runs": 6}, now=T0)
            self.assertEqual(res["status"], "daily_cap_reached")
            pkt = build_context_packet(_sample_overview(), [{"kind": "low_runway_replenish", "note": "x" * 500}], max_bytes=1024)
            self.assertLessEqual(len(json.dumps(pkt, ensure_ascii=False).encode("utf-8")), 12_288)

    def test_11_idle_ring_and_dream_tidy_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            hist = base / "ring.json"
            self.assertIsNone(record_and_check_idle(hist, {"observed_at": T0.isoformat(), "stale": True, "rows": [{"card": 0, "state": "idle"}]}, 1))
            self.assertIsNone(safe_link_mtime(base, "../escape.md"))
            ov = base / "overview.json"
            ov.write_text(json.dumps({"todo": [{"id": "d1", "note_kind": "dream_tidy", "status": "pending_review"}], "links": []}), encoding="utf-8")
            self.assertEqual(run_dream_tidy(ov, now=T0)["action"], "skipped_existing")


if __name__ == "__main__":
    unittest.main()
