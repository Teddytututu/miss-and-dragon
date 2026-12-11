"""Tests for batch sticky-note endpoints, inbox_cursor deduplication, and reply classification."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from board.app import create_server
from board.inbox_cursor import claim_owner_replies, classify_reply


class BatchEndpointsAndInboxTests(unittest.TestCase):
    def _start_server(self, root: Path):
        server = create_server(root, port=0)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(route: str, payload: dict):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{route}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"},
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                code = exc.code
                data = json.loads(exc.read())
                exc.close()
                return code, data

        return server, post

    def test_batch_decide_stop_loss_and_tidy_archive_http(self):
        overview = {
            "todo": [
                {
                    "id": "b1",
                    "note_kind": "replenish_batch",
                    "project": "KV Cache",
                    "what": "Review batch",
                    "items": [
                        {"item_id": "T201", "label": "Arm A", "cmd": "python a.py", "cwd": "/w", "gpu_hours": 4.0, "keywords": ["arm_a"]},
                        {"item_id": "T202", "label": "Arm B", "cmd": "python b.py", "cwd": "/w", "gpu_hours": 5.0, "keywords": ["arm_b"]},
                    ],
                },
                {"id": "sl1", "note_kind": "stop_loss", "what": "Wait", "cooldown_until": "2026-12-12T00:00:00+00:00"},
                {"id": "dt1", "note_kind": "dream_tidy", "what": "Tidy", "items": [{"item_id": "demo/old.html", "checked": True}]},
            ],
            "links": [{"path": "demo/old.html", "title": "Old draft", "draft": True, "approved": False}],
            "tasks": [{"id": "T150", "title": "Idle task", "status": "todo"}],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "overview.json").write_text(json.dumps(overview) + "\n", encoding="utf-8")
            server, post = self._start_server(root)
            try:
                # Missing reject reason for T202 -> 400
                self.assertEqual(post("/api/todo/batch-decide", {"note_id": "b1", "approved_item_ids": ["T201"]})[0], 400)
                code, body = post("/api/todo/batch-decide", {
                    "note_id": "b1",
                    "approved_item_ids": ["T201"],
                    "default_reject_reason": "Wait for Arm A",
                })
                self.assertEqual((code, body["enqueued"], body["rejected"]), (200, 1, 1))

                code, body = post("/api/todo/batch-decide", {"note_id": "sl1"})
                self.assertEqual(code, 200)
                self.assertEqual(body["cooldown_until"], "2026-12-12T00:00:00+00:00")

                code, body = post("/api/todo/tidy-archive", {"note_id": "dt1", "item_ids": ["demo/old.html", "T150"]})
                self.assertEqual(code, 200)
                self.assertEqual(body["archived_ids"], ["demo/old.html", "T150"])

                self.assertEqual(post("/api/todo/batch-decide", {"note_id": "missing"})[0], 404)
                saved = json.loads((root / "overview.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["todo"], [])
                self.assertEqual(len(saved["todo_done"]), 3)
                self.assertEqual([t["id"] for t in saved["tickets"]], ["T201"])
                self.assertEqual(saved["replenish_cooldown_until"], "2026-12-12T00:00:00+00:00")
                self.assertTrue(saved["links"][0]["archived"])
                self.assertEqual(saved["tasks"][0]["status"], "archived")
                self.assertEqual(len(saved["tree_archive"]), 3)
            finally:
                server.shutdown()
                server.server_close()

    def test_inbox_cursor_claims_once_and_skips_idle_persist(self):
        saved = []
        cursor = {"last_seq": 10, "consumed_digests": []}
        msgs = [
            {"seq": 9, "author": "owner", "text": "#exp old"},
            {"seq": 11, "author": "claude", "text": "#exp bot reply"},
            {"seq": 12, "author": "owner", "text": "改成 seed 7 重跑"},
            {"seq": 12, "author": "owner", "text": "改成 seed 7 重跑"},
        ]
        claimed, next_c = claim_owner_replies(msgs, cursor, persist_cursor=saved.append)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(next_c["last_seq"], 12)
        self.assertEqual(len(saved), 1)

        # Idle replay does not trigger persistence again.
        claimed2, _ = claim_owner_replies(msgs, cursor, persist_cursor=saved.append)
        self.assertEqual(claimed2, [])
        self.assertEqual(len(saved), 1)

    def test_classify_reply_routes(self):
        projects = [{"line": "KV 缓存压缩", "auto_gpu": True}, {"line": "个人简历", "auto_gpu": False}]
        self.assertEqual(classify_reply("收到！", "replenish_batch", projects), "route_b_ack")
        self.assertEqual(classify_reply("#exp 试试 10% 保留率", None, projects), "route_a_experiment")
        self.assertEqual(classify_reply("改成 seed 43 再跑一组", "replenish_batch", projects), "route_a_experiment")
        self.assertEqual(classify_reply("KV 缓存压缩到哪了？", None, projects), "route_b_ack")
        self.assertEqual(classify_reply("KV 缓存压缩可以对比一下分段淘汰", None, projects), "route_a_experiment")
        self.assertEqual(classify_reply("个人简历改一版排版", None, projects), "route_b_ack")


if __name__ == "__main__":
    unittest.main()
