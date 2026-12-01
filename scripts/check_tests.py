import argparse
import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"^test_((?:UC|INV)\d{2})_\w+$")


def test_names() -> list[tuple[str, str]]:
    names = []
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                names.append((str(path.relative_to(ROOT)), node.name))
    return names


def required_ids(milestone: str) -> set[str]:
    goals = tomllib.loads((ROOT / "goals.toml").read_text(encoding="utf-8"))
    order = goals["settings"]["order"]
    required: set[str] = set()
    for name in order[: order.index(milestone) + 1]:
        table = goals["milestones"][name]
        required |= set(table["use_cases"]) | set(table["invariants"])
    return required


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--milestone", default="M8")
    args = parser.parse_args()
    findings = []
    covered = set()
    for path, name in test_names():
        match = NAME.match(name)
        if match:
            covered.add(match.group(1))
        else:
            findings.append(f"{path}: {name} is not named by a use-case or invariant ID")
    for missing in sorted(required_ids(args.milestone) - covered):
        findings.append(f"{missing}: no scenario test")
    for finding in findings:
        print(finding)
    print(f"E7 tests up to {args.milestone}: {len(covered)} IDs covered, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
