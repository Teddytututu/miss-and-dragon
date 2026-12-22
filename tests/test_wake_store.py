"""Unit tests for Stage 1 wake_store and /api/room/{wait,poke,ack} HTTP routes."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from board import app, project, storage, wake_store


def _seed_root(tmp: Path) -> Path:
    (tmp / "attachments" / "discussion").mkdir(parents=True, exist_ok=True)
    storage.write(tmp / "project.json", {"name": "Demo", "user_name": "owner", "onboarding_complete": True})
    storage.write(tmp / "overview.json", {"links": [], "todo": [], "schedule": []})
    (tmp / "board.md").write_text("# Board\n", encoding="utf-8")
    return tmp


class WakeStoreTests(unittest.TestCase):
    def test_http_long_poll_ack_journal_id_and_security(self):
        with tempfile.TemporaryDirectory() as td:
            root = _seed_root(Path(td))
            server = app.create_server(root, port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # Initialize cursor explicitly via WakeBus (GET /api/room/wait is strictly read-only).
                local_bus = wake_store.WakeBus(root)
                local_bus.invalidate()
                local_bus.init_cursor("Gemini", "")
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=0&advance=1", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    init = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(init["events"], [])
                    jid = init["journal_id"]
                    self.assertEqual(jid, local_bus.journal_id)

                box = {}

                def waiter():
                    t0 = time.monotonic()
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=5", timeout=8) as r:
                        box["status"] = r.status
                        box["data"] = json.loads(r.read().decode("utf-8"))
                        box["elapsed"] = time.monotonic() - t0

                wt = threading.Thread(target=waiter)
                wt.start()
                time.sleep(0.08)

                project.post(root, "owner", "@Gemini wake up now")
                self.assertTrue(wake_store.poke_board(port, timeout=1.0))

                wt.join(timeout=3.0)
                self.assertEqual(box["status"], 200)
                self.assertEqual(len(box["data"]["events"]), 1)
                self.assertLess(box["elapsed"], 0.45)

                # GET with advance=1 must NOT advance cursor (protects against cross-site GET CSRF).
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=0&advance=1", timeout=5) as r:
                    self.assertEqual(len(json.loads(r.read().decode("utf-8"))["events"]), 1)

                # Direct HTTP POST omitting journal_id must be rejected with 400 by the server.
                body_no_jid = json.dumps({"as": "Gemini", "seq": int(box["data"]["seq"])}).encode("utf-8")
                req_no_jid = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/room/ack",
                    data=body_no_jid,
                    method="POST",
                    headers={
                        "Host": f"127.0.0.1:{port}",
                        "Origin": f"http://127.0.0.1:{port}",
                        "Content-Type": "application/json",
                        "Content-Length": str(len(body_no_jid)),
                    },
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_nj:
                    urllib.request.urlopen(req_no_jid, timeout=5)
                self.assertEqual(ctx_nj.exception.code, 400)
                ctx_nj.exception.close()

                # Wrong journal_id on ack must be rejected with 409.
                ok_bad, code_bad = wake_store.ack_board(port, "Gemini", "", int(box["data"]["seq"]), journal_id="wrong-jid")
                self.assertFalse(ok_bad)
                self.assertEqual(code_bad, 409)

                # Matching journal_id ack commits delivery.
                ev_seq = int(box["data"]["seq"])
                ev_ts = box["data"]["events"][-1]["created_at"]
                ok_good, code_good = wake_store.ack_board(port, "Gemini", "", ev_seq, ev_ts, journal_id=jid)
                self.assertTrue(ok_good)
                self.assertEqual(code_good, 200)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=0", timeout=5) as r:
                    self.assertEqual(json.loads(r.read().decode("utf-8"))["events"], [])

                for url, headers, method, body in [
                    (f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=0", {"X-Forwarded-For": "203.0.113.10"}, "GET", None),
                    (f"http://127.0.0.1:{port}/api/room/wait?as=Gemini&timeout=0", {"Origin": "https://evil.example"}, "GET", None),
                    (f"http://127.0.0.1:{port}/api/room/poke", {"Origin": "https://evil.example", "Content-Type": "application/json", "Content-Length": "2"}, "POST", b"{}"),
                ]:
                    req = urllib.request.Request(url, data=body, method=method, headers=headers)
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req, timeout=5)
                    self.assertEqual(ctx.exception.code, 403)
                    ctx.exception.close()
            finally:
                server.shutdown()
                server.server_close()

    def test_gbk_exchange_note_does_not_block_message_wakeup(self):
        with tempfile.TemporaryDirectory() as td:
            root = _seed_root(Path(td))
            ex = root / "attachments" / "exchange"
            ex.mkdir(parents=True, exist_ok=True)
            (ex / "2026-12-23.md").write_bytes("### 2026-12-23 03:00 · Claude → Gemini · 测试\n你好世界\n".encode("gbk"))
            bus = wake_store.WakeBus(root, poll_slice=2.5)
            bus.wait_for_events("Gemini", timeout=0.0, advance=False, persist_init=True)
            project.post(root, "owner", "@Gemini still wakes")
            bus.invalidate()
            res = bus.wait_for_events("Gemini", timeout=0.0, advance=False)
            self.assertEqual(len(res["events"]), 1)
            self.assertIn("still wakes", res["events"][0]["payload"]["body"])


if __name__ == "__main__":
    unittest.main()
