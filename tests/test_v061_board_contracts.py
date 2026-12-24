"""Minimal schema contracts, tree approval persistence, and CSS tail-override guards."""
from pathlib import Path
import json
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from board import demo
from board.app import create_server

ROOT = Path(__file__).resolve().parents[1]


def _walk_tree(nodes):
    for node in nodes or []:
        if isinstance(node, dict):
            yield node
            yield from _walk_tree(node.get("children"))


class BoardContractTests(unittest.TestCase):
    def test_demo_projects_notes_links_and_tree_contract(self):
        for language in ("zh", "en"):
            with self.subTest(language=language):
                self.check_sample(demo.overview(language))

    def check_sample(self, overview):
        projects = overview.get("progress_lines")
        self.assertIsInstance(projects, list)
        self.assertGreater(len(projects), 0)
        for item in projects:
            self.assertIsInstance(item, dict)
            title = item.get("line") or item.get("title")
            self.assertIsInstance(title, str)
            self.assertTrue(title.strip())
            self.assertIsInstance(item.get("auto_gpu"), bool)

        self.assertTrue(overview["todo"] and overview["links"] and overview["tree"])
        for note in overview["todo"]:
            self.assertIsInstance(note, dict)
            self.assertIsInstance(note.get("what"), str)
            self.assertTrue(note["what"].strip())
            for key in ("short_title", "brief", "project", "detail", "why", "how", "when", "task"):
                if key in note and note[key] is not None:
                    self.assertIsInstance(note[key], str)
            if "decision" in note and note["decision"] is not None:
                val = note["decision"]
                self.assertTrue(
                    isinstance(val, str) or (isinstance(val, list) and all(isinstance(x, str) for x in val))
                )

        for link in overview["links"]:
            self.assertIsInstance(link, dict)
            self.assertIsInstance(link.get("title"), str)
            self.assertIsInstance(link.get("path"), str)
            if "approved" in link:
                self.assertIsInstance(link["approved"], bool)
            if "draft" in link:
                self.assertIsInstance(link["draft"], bool)
            if "approved" in link and "draft" in link:
                self.assertFalse(link["approved"] and link["draft"])

        for node in _walk_tree(overview["tree"]):
            self.assertIsInstance(node.get("title"), str)
            self.assertTrue(node["title"].strip())

    def test_tree_approve_endpoint_persists_complementary_booleans(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "overview.json").write_text(
                json.dumps({"links": [{"title": "Demo", "path": "demo/report.html"}]}) + "\n",
                encoding="utf-8",
            )
            server = create_server(root, port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def post(payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/tree/approve",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Origin": f"http://127.0.0.1:{port}",
                    },
                )
                try:
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return resp.status, json.loads(resp.read())
                except urllib.error.HTTPError as exc:
                    return exc.code, json.loads(exc.read())

            try:
                code, body = post({"path": "demo/report.html", "approved": True})
                self.assertEqual(code, 200)
                self.assertTrue(body["approved"])
                saved = json.loads((root / "overview.json").read_text(encoding="utf-8"))
                self.assertIs(saved["links"][0]["approved"], True)
                self.assertIs(saved["links"][0]["draft"], False)

                code, body = post({"path": "demo/report.html", "approved": False})
                self.assertEqual(code, 200)
                self.assertFalse(body["approved"])
                saved = json.loads((root / "overview.json").read_text(encoding="utf-8"))
                self.assertIs(saved["links"][0]["approved"], False)
                self.assertIs(saved["links"][0]["draft"], True)

                self.assertEqual(post({"path": "", "approved": True})[0], 400)
                self.assertEqual(post({"path": "demo/report.html", "approved": "yes"})[0], 400)
                self.assertEqual(post({"path": "demo/missing.html", "approved": True})[0], 404)
            finally:
                server.shutdown()
                server.server_close()

    def test_no_new_important_overrides_in_board_css(self):
        # Ratchet ceilings matching current verified baselines; lower as legacy rules are cleaned up.
        ceilings = {'index-tabs.css': 21, 'todo-notes.css': 3, 'research-view.css': 0}
        for name, limit in ceilings.items():
            text = (ROOT / "board" / name).read_text(encoding="utf-8")
            self.assertNotIn("A single report list", text)
            count = len(re.findall(r"!important\b", text, flags=re.I))
            self.assertLessEqual(count, limit, f"board/{name} gained !important overrides ({count} > {limit})")

    def test_copy_reference_button_is_shared(self):
        self.assertIn("ref-copy-btn", (ROOT / "board/identity.js").read_text(encoding="utf-8"))
        for name in ("index.html", "todo-notes.js", "research-view.js"):
            text = (ROOT / "board" / name).read_text(encoding="utf-8")
            self.assertIn("refButton(", text, f"board/{name} missing copy-reference button")


if __name__ == "__main__":
    unittest.main()
