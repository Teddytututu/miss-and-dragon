"""CLI entrypoint running one bounded pass of board.collab_orchestrator."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from board.collab_orchestrator import run_orchestrator_once
except ImportError:
    web_dir = ROOT / "网页"
    if web_dir.exists() and str(web_dir) not in sys.path:
        sys.path.insert(0, str(web_dir))
    from collab_orchestrator import run_orchestrator_once  # type: ignore[no-redef]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=ROOT)
    ap.add_argument("--overview", type=Path, required=True)
    ap.add_argument("--outbox", type=Path, required=True)
    ap.add_argument("--state", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--queue-estimate", type=Path, default=None)
    args = ap.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config.is_file() else {"enabled": False}
    res = run_orchestrator_once(args.repo_root, args.overview, args.outbox, args.state, cfg, args.queue_estimate)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
