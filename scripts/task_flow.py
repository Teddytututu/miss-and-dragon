"""Move a task through its lifecycle. Claude leads; GPT and Gemini carry tasks out; whoever delivers never reviews."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from board.environment import use_project_environment
from board.lifecycle import ACTIONS, ACTORS, TASK, transition


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=sorted(ACTIONS))
    parser.add_argument('task', nargs='?', help='T-number. For new: leave it out, or write the title here; the next free number is used')
    parser.add_argument('--by', required=True, choices=list(ACTORS))
    parser.add_argument('--owner', choices=list(ACTORS), help='Who a new task goes to')
    parser.add_argument('--data-dir', '--root', type=Path, default=ROOT / 'data')
    for field in ('title', 'when', 'goal', 'node', 'status', 'wait', 'evidence', 'summary', 'node-summary', 'reason', 'owner-step'):
        parser.add_argument('--' + field)
    args = vars(parser.parse_args(argv))
    root = args.pop('data_dir')
    if args['action'] == 'new' and args['task'] and not TASK.fullmatch(args['task']) and not args['title']:
        args.update(title=args['task'], task=None)      # `new "Pick a case"`: the words are the title.
    try:
        print(json.dumps(transition(root, **args), ensure_ascii=True))
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == '__main__':
    use_project_environment(__file__)
    raise SystemExit(main())
