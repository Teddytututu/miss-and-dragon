"""Tests for read-only /topology/ interactive graph view and guest isolation."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from board import app, storage, topology_view
from board.plugins import account_roles


def _seed_workspace(root: Path) -> None:
    (root / "attachments").mkdir(parents=True, exist_ok=True)
    storage.write(root / "project.json", {"name": "Test Board", "user_name": "Owner"})
    (root / "board.md").write_text("# Board\n", encoding="utf-8")
    storage.write(root / "overview.json", {
        "progress_lines": [{"id": "proj_kv", "title": "KV Cache Study", "auto_gpu": True}],
        "todo": [{"what": "Review batch"}],
        "links": [{"title": "Summary", "path": "demo.md", "approved": True, "draft": False}],
        "tree_archive": [{"id": "old_route"}],
        "tickets": [{"id": "T101", "approved": True, "status": "pending", "gpu_hours": 6.5}],
    })
    storage.write(root / "attachments/human_cognition.json", {
        "schema": "human_cognition.v1",
        "anchors": {"proj_kv": {"last_approved_path": "demo.md"}},
        "rejected_rules": [{"id": "rej_1", "keywords": ["1e-6"]}],
        "unsynced_deltas": [],
        "scheduled_slots": [],
    })


class TopologyViewTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        _seed_workspace(self.root)
        self.server = app.create_server(self.root, 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def _get(self, path: str, method: str = "GET"):
        url = f"http://127.0.0.1:{self.port}{path}"
        req = Request(url, method=method, headers={"Origin": f"http://127.0.0.1:{self.port}"})
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except HTTPError as err:
            return err.code, err.read(), dict(err.headers)

    def test_topology_html_csp_and_live_snapshot(self):
        st, body, hdrs = self._get("/topology/")
        self.assertEqual(st, 200)
        self.assertIn("Content-Security-Policy", hdrs)
        html = body.decode("utf-8")
        self.assertIn("computeRelations", html)
        self.assertNotIn("!important", html)

        before = (self.root / "overview.json").read_bytes()
        st, raw, _ = self._get("/topology/api/live")
        self.assertEqual(st, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["overview_counts"]["projects_auto_gpu"], 1)
        self.assertEqual(data["overview_counts"]["links_approved"], 1)
        self.assertEqual(data["queue_summary"]["approved_pending_hours"], 6.5)
        self.assertEqual(data["cognition_summary"]["anchors"], 1)
        self.assertEqual(data["cognition_summary"]["rejected_rules"], 1)
        self.assertEqual((self.root / "overview.json").read_bytes(), before)

    def test_topology_post_blocked_and_unknown_404(self):
        st, _, _ = self._get("/topology/api/live", method="POST")
        self.assertIn(st, (400, 405))
        st, _, _ = self._get("/topology/missing")
        self.assertEqual(st, 404)

    def test_guest_blocked_from_topology_routes(self):
        self.assertFalse(account_roles.allowed("guest", "GET", "/topology/"))
        self.assertFalse(account_roles.allowed("guest", "GET", "/topology/api/live"))
        self.assertTrue(account_roles.allowed("owner", "GET", "/topology/"))

    def test_topology_graph_has_valid_edges_and_no_orphans(self):
        html = (ROOT / "board/topology.html").read_text(encoding="utf-8")
        m = re.search(r"<script>([\s\S]*?)</script>", html)
        self.assertIsNotNone(m)
        script = m.group(1)
        node_check = (
            "const fs=require('fs'),vm=require('vm');"
            "const code=fs.readFileSync(process.argv[1],'utf8').match(/<script>([\\s\\S]*?)<\\/script>/)[1]"
            ".replace(/\\}\\)\\(\\);\\s*$/,'return {NODES,EDGES,computeRelations};})();');"
            "const mk=()=>({style:{},dataset:{},classList:{add(){},remove(){},toggle(){}},"
            "addEventListener(){},setAttribute(){},append(){},appendChild(){},replaceChildren(){},"
            "closest(){return null},getBoundingClientRect(){return{left:0,top:0,width:1120,height:704}},"
            "querySelectorAll(){return[]},setPointerCapture(){},textContent:'',hidden:false,className:''});"
            "const els=new Map();"
            "const doc={getElementById(id){if(!els.has(id))els.set(id,mk());return els.get(id)},"
            "querySelectorAll(){return[]},createElement:mk,createElementNS:mk,addEventListener(){}};"
            "const api=vm.runInNewContext(code,{document:doc,window:{},location:{protocol:'file:'},"
            "fetch:async()=>{throw new Error('off')},Set,Map,Array,Object,Number,Math,String,RegExp,Error,console});"
            "const ids=new Set(api.NODES.map(n=>n.id));"
            "for(const e of api.EDGES){if(!ids.has(e.from)||!ids.has(e.to))throw new Error('bad edge '+e.from+'->'+e.to);}"
            "const deg=new Map([...ids].map(id=>[id,0]));"
            "for(const e of api.EDGES){deg.set(e.from,deg.get(e.from)+1);deg.set(e.to,deg.get(e.to)+1);}"
            "const orphans=[...deg.entries()].filter(([,d])=>d===0).map(([id])=>id);"
            "if(orphans.length)throw new Error('orphans:'+orphans.join(','));"
            "const r=api.computeRelations('ops_cog','chain');"
            "if(!r.active||r.upNodes.size<2||r.downNodes.size<2)throw new Error('bad chain');"
        )
        proc = subprocess.run(["node", "-e", node_check, str(ROOT / "board/topology.html")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
