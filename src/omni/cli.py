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
    bench = commands.add_parser("bench", help="run the benchmark")
    bench.add_argument("--suites", default="retrieval")
    bench.add_argument("--profile", default="en")
    bench.add_argument("--out", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "goals":
        return goals_main(Path.cwd(), args.milestone, args.results, args.skip_tests)
    if args.command == "bench":
        from omni.bench.runner import run_bench

        print(run_bench(Path.cwd(), set(args.suites.split(",")), args.profile, args.out))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
