import argparse
import sys
from pathlib import Path

from omni.bench.goals import goals_main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omni")
    commands = parser.add_subparsers(dest="command", required=True)
    goals = commands.add_parser("goals", help="evaluate goals.toml")
    goals.add_argument("--milestone", default="M8")
    goals.add_argument("--results", type=Path)
    goals.add_argument("--skip-tests", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "goals":
        return goals_main(Path.cwd(), args.milestone, args.results, args.skip_tests)
    return 2


if __name__ == "__main__":
    sys.exit(main())
