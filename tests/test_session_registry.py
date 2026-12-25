"""Unit tests for Stage 2 board.session_registry and HTTP session/permission routes."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from board import app, session_registry as sr, storage


def _seed_root(tmp: Path) -> Path:
    (tmp / "attachments" / "discussion").mkdir(parents=True, exist_ok=True)
    storage.write(tmp / "project.json", {"name": "Demo", "user_name": "owner", "onboarding_complete": True})
    storage.write(tmp / "overview.json", {"links": [], "todo": [], "schedule": []})
    (tmp / "board.md").write_text("# Board\n", encoding="utf-8")
    return tmp


def _post(port: int, path: str, body: dict, *, origin: str | None = None) -> tuple[int, dict]:
    raw = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=raw,
        method="POST",
        headers={
            "Host": f"127.0.0.1:{port}",
            "Origin": origin if origin is not None else f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
            "Content-Length": str(len(raw)),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        code = exc.code
        data = json.loads(exc.read().decode("utf-8"))
        exc.close()
        return code, data


class SessionRegistryTests(unittest.TestCase):
    def test_parent_host_identity_skips_shell_wrapper(self):
        import os, subprocess, sys
        repo_root = str(Path(__file__).resolve().parents[1])
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "probe.py"
            probe.write_text(
                f"import sys; sys.path.insert(0, {repo_root!r})\n"
                "from board import session_registry as sr\n"
                "print(sr.parent_host_identity().pid)\n",
                encoding="utf-8",
            )
            res = subprocess.run(f'"{sys.executable}" -X utf8 "{probe}"', shell=True, capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(int(res.stdout.strip().splitlines()[-1]), os.getpid())
            # The same from a script that first hands itself to the project's interpreter.
            passes = Path(td) / "passes.py"
            passes.write_text(
                f"import os, subprocess, sys; sys.path.insert(0, {repo_root!r})\n"
                "from board.environment import PASSED_ON, between\n"
                f"chain = ' '.join(map(str, [*between(), os.getpid()]))\n"
                f"print(subprocess.check_output([sys.executable, {str(probe)!r}], env={{**os.environ, PASSED_ON: chain}}, text=True))\n",
                encoding="utf-8",
            )
            res = subprocess.run([sys.executable, "-X", "utf8", str(passes)], capture_output=True, text=True, timeout=10, check=True)
            self.assertEqual(int(res.stdout.strip().splitlines()[-1]), os.getpid())

    def test_http_session_hook_validation_and_permission_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            root = _seed_root(Path(td))
            server = app.create_server(root, port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                ident = sr.process_identity()

                # Non-finite JSON (NaN) rejected with 400.
                raw_nan = b'{"agent":"Gemini","session_id":"s","pid":' + str(ident.pid).encode() + b',"meta":{"x":NaN}}'
                req_nan = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/agent/session-hook",
                    data=raw_nan,
                    method="POST",
                    headers={
                        "Host": f"127.0.0.1:{port}",
                        "Origin": f"http://127.0.0.1:{port}",
                        "Content-Type": "application/json",
                        "Content-Length": str(len(raw_nan)),
                    },
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_nan:
                    urllib.request.urlopen(req_nan, timeout=5)
                self.assertEqual(ctx_nan.exception.code, 400)
                ctx_nan.exception.close()

                # Strict JSON type & bound checks return 400.
                code_b1, _ = _post(port, "/api/agent/session-hook", {
                    "agent": "Gemini", "session_id": "s", "pid": ident.pid, "takeover": "false",
                })
                self.assertEqual(code_b1, 400)
                code_b2, _ = _post(port, "/api/agent/session-hook", {
                    "agent": "Gemini", "session_id": "s", "pid": 2 ** 40,
                })
                self.assertEqual(code_b2, 400)
                # Foreign Origin blocked with 403.
                code_org, _ = _post(port, "/api/agent/session-hook", {
                    "agent": "Gemini", "session_id": "s", "pid": ident.pid,
                }, origin="http://evil.example")
                self.assertEqual(code_org, 403)

                code, sres = _post(port, "/api/agent/session-hook", {
                    "agent": "Gemini",
                    "session_id": "ide-main",
                    "transport": "ide",
                    "status": "active",
                    "pid": ident.pid,
                    "create_time": ident.create_time,
                })
                self.assertEqual(code, 200)
                self.assertEqual(sres["session"]["generation"], 1)

                # Background mux conflicts with live IDE session (even with takeover=True).
                code_m, _ = _post(port, "/api/agent/session-hook", {
                    "agent": "Gemini",
                    "session_id": "bg",
                    "transport": "mux",
                    "status": "idle",
                    "pid": ident.pid,
                    "create_time": ident.create_time,
                    "takeover": True,
                })
                self.assertEqual(code_m, 409)

                # Blank request_id rejected with 400.
                code_blank, _ = _post(port, "/api/permission/request", {
                    "agent": "Gemini", "logical_key": "Gemini:ide-main", "generation": 1,
                    "pid": ident.pid, "create_time": ident.create_time, "request_id": "   ",
                })
                self.assertEqual(code_blank, 400)

                # Mid-turn permission request + concurrent wait + strict-typed approve
                code_p, pres = _post(port, "/api/permission/request", {
                    "agent": "Gemini",
                    "logical_key": "Gemini:ide-main",
                    "generation": 1,
                    "tool_name": "gpu_submit",
                    "summary": "Submit eval run",
                    "pid": ident.pid,
                    "create_time": ident.create_time,
                })
                self.assertEqual(code_p, 201)
                req_id = pres["permission"]["request_id"]

                # Non-exact-int generation on decide rejected with 400.
                code_bad_gen, _ = _post(port, "/api/permission/decide", {
                    "request_id": req_id, "approved": True, "generation": True,
                })
                self.assertEqual(code_bad_gen, 400)

                box = {}

                def waiter():
                    t0 = time.monotonic()
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/permission/wait?id={req_id}&timeout=5", timeout=8) as r:
                        box["data"] = json.loads(r.read().decode("utf-8"))
                        box["elapsed"] = time.monotonic() - t0

                wt = threading.Thread(target=waiter)
                wt.start()
                time.sleep(0.08)
                code_d, dres = _post(port, "/api/permission/decide", {
                    "request_id": req_id, "approved": True, "note": "go", "generation": 1,
                })
                self.assertEqual(code_d, 200)
                self.assertEqual(dres["permission"]["status"], "approved")
                wt.join(timeout=3.0)
                self.assertEqual(box["data"]["permission"]["status"], "approved")
                self.assertLess(box["elapsed"], 0.45)

                # Re-deciding same permission returns 409
                code_dup, _ = _post(port, "/api/permission/decide", {"request_id": req_id, "approved": False})
                self.assertEqual(code_dup, 409)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
