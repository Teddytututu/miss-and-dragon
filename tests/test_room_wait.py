"""Tests for discussion-room routing, zero-token auto-wake waiter, and safe tidy archiving."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board import batch_actions, project, wake_targets
from scripts import room_wait


class RoomWakeTests(unittest.TestCase):
    def test_routing_rules(self):
        self.assertEqual(wake_targets.targets("owner", "anyone here?"), {"Claude", "Gemini"})
        self.assertEqual(wake_targets.targets("owner", "@all check this"), {"Claude", "Gemini", "GPT"})
        self.assertEqual(wake_targets.targets("owner", "@Carbon run check"), {"Gemini"})
        self.assertEqual(wake_targets.targets("owner", "thanks", "GPT"), {"GPT"})
        self.assertEqual(wake_targets.targets("Claude", "status update"), set())
        self.assertEqual(wake_targets.targets("Claude", "@Gemini take card 2"), {"Gemini"})
        self.assertEqual(wake_targets.targets("Gemini", "@everyone done"), {"Claude", "GPT"})

    def test_nudge_and_independent_session_cursors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project.initialize(root, "Demo", "Q", "R", demo=False)
            self.assertIn("--as Claude", room_wait.nudge(root, "Claude"))
            self.assertIn("--session tab1", room_wait.nudge(root, "Claude", session="tab1"))

            beat = room_wait.beat_file(root, "Claude", session="tab1")
            beat.parent.mkdir(parents=True, exist_ok=True)
            beat.touch()
            self.assertEqual(room_wait.nudge(root, "Claude", session="tab1"), "")
            self.assertIn("--session tab2", room_wait.nudge(root, "Claude", session="tab2"))
            os.utime(beat, (time.time() - 120, time.time() - 120))
            self.assertIn("--session tab1", room_wait.nudge(root, "Claude", session="tab1"))

            since = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
            project.post(root, "owner", "@Claude please review this")
            r1 = subprocess.run(
                [sys.executable, str(ROOT / "scripts/room_wait.py"), "--data-dir", str(root), "--as", "Claude", "--session", "tab1", "--since", since, "--once"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("please review this", r1.stdout)
            # Second session has its own cursor and still receives the message
            r2 = subprocess.run(
                [sys.executable, str(ROOT / "scripts/room_wait.py"), "--data-dir", str(root), "--as", "Claude", "--session", "tab2", "--since", since, "--once"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("please review this", r2.stdout)
            # First session cursor already advanced, so a repeat check reports no new messages
            r1_again = subprocess.run(
                [sys.executable, str(ROOT / "scripts/room_wait.py"), "--data-dir", str(root), "--as", "Claude", "--session", "tab1", "--once"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r1_again.returncode, 0, r1_again.stderr)
            self.assertIn("No new messages", r1_again.stdout)

    def test_exchange_note_wakeup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ex = root / "attachments" / "exchange"
            ex.mkdir(parents=True)
            now = datetime.now().astimezone()
            (ex / f"{now:%Y-%m-%d}.md").write_text(
                f"### {now:%Y-%m-%d %H:%M} · Claude → Gemini · Handover\nReady for eval.\n",
                encoding="utf-8",
            )
            got = room_wait.pending_exchange_notes(root, "Gemini", now - timedelta(minutes=2))
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0][1], "Claude")
            self.assertEqual(got[0][2], "Handover")

    def test_tidy_archive_skips_approved_links_and_active_tasks(self):
        overview = {
            "todo": [{
                "id": "dt1",
                "note_kind": "dream_tidy",
                "items": [
                    {"item_id": "draft.md"},
                    {"item_id": "approved.md"},
                    {"item_id": "T10"},
                ],
            }],
            "links": [
                {"id": "draft.md", "path": "draft.md", "approved": False, "draft": True},
                {"id": "approved.md", "path": "approved.md", "approved": True, "draft": False},
            ],
            "tasks": [
                {"id": "T10", "status": "1/3 running"},
            ],
        }
        code, resp = batch_actions.handle_todo_tidy_archive(
            overview, {"note_id": "dt1", "item_ids": ["draft.md", "approved.md", "T10"]}
        )
        self.assertEqual(code, 200)
        self.assertEqual(resp["archived_ids"], ["draft.md"])
        self.assertEqual(sorted(resp["skipped_ids"]), ["T10", "approved.md"])
        self.assertFalse(overview["links"][1].get("archived"))
        self.assertFalse(overview["tasks"][0].get("archived"))

        # All skipped -> 409 conflict
        overview2 = {
            "todo": [{"id": "dt2", "note_kind": "dream_tidy", "items": [{"item_id": "approved.md"}]}],
            "links": [{"id": "approved.md", "path": "approved.md", "approved": True, "draft": False}],
        }
        code2, resp2 = batch_actions.handle_todo_tidy_archive(
            overview2, {"note_id": "dt2", "item_ids": ["approved.md"]}
        )
        self.assertEqual(code2, 409)
        self.assertEqual(resp2["skipped_ids"], ["approved.md"])


if __name__ == "__main__":
    unittest.main()
