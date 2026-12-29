"""python -m solus_brain"""

from __future__ import annotations

import argparse
import json
import sys

from .session import Session
from .stdio_server import run_stdio


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="solus-brain")
    parser.add_argument("--stdio", action="store_true", help="Speak JSON lines on stdin/stdout (Tauri)")
    parser.add_argument("--task", help="Run one task and exit")
    parser.add_argument("--live", action="store_true", help="Disable dry-run for this process")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args(argv)

    if args.stdio or (not args.task and not args.status):
        run_stdio()
        return 0

    session = Session()
    if args.status:
        print(json.dumps(session.status(), indent=2))
        return 0
    result = session.run_task(args.task, dry_run=not args.live)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
