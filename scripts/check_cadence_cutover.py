"""Check a pinned, two-sided release plan without connecting to the scheduler."""

import argparse
from pathlib import Path
import subprocess
import sys

if __package__:
    from .check_display_overlay import checked_plan
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_display_overlay import checked_plan


# Each revision must use its own settings implementation and interpreter.
_READ_STRATEGY = """
import sys
from pathlib import Path
tree, root = map(Path, sys.argv[1:])
sys.path.insert(0, str(tree / 'backend'))
from app.utils.hashing import stable_hash
from app.workspace.local_compute import local_settings
settings = local_settings(root, root / 'db/research.sqlite3', market_provider='public_composite')
print(stable_hash(settings.load_strategy()))
"""


def strategy_hash(python, tree, root):
    result = subprocess.run(
        [python, "-I", "-B", "-c", _READ_STRATEGY, tree, root],
        capture_output=True, timeout=30, check=True,
    )
    return result.stdout.decode("ascii").strip()


def verify(plan_file, reviewed_sha256, registry, root, target, rollback):
    with plan_file.open("rb") as stream:
        plan = checked_plan(stream.read(4097), reviewed_sha256, registry)
    if target[0] == rollback[0] or (target[0], rollback[0]) != (plan["target"][0], plan["rollback"][0]):
        raise ValueError("source pair mismatch")
    for side, (_, python, tree) in (("target", target), ("rollback", rollback)):
        if strategy_hash(python, tree, root) != plan[side][1]:
            raise ValueError("strategy mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("reviewed_sha256")
    parser.add_argument("registry", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("target_sha")
    parser.add_argument("previous_sha")
    parser.add_argument("previous_python", type=Path)
    parser.add_argument("previous_tree", type=Path)
    args = parser.parse_args()
    try:
        verify(args.plan, args.reviewed_sha256, args.registry, args.root,
               (args.target_sha, sys.executable, Path(__file__).resolve().parents[1]),
               (args.previous_sha, args.previous_python, args.previous_tree))
    except (ValueError, TypeError, OSError, RecursionError, subprocess.SubprocessError):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
