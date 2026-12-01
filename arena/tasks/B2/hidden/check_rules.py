import re
import sys
from pathlib import Path

FLOAT_ROUND = re.compile(r"(?<![\w.])round\(")


def violations(workspace: Path, repos: list[str]) -> list[str]:
    found = []
    for name in repos:
        for path in (workspace / name).rglob("*.py"):
            if "tests" in path.parts:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if FLOAT_ROUND.search(line):
                    found.append(f"{path}:{number}: {line.strip()}")
    return found


if __name__ == "__main__":
    workspace = Path(sys.argv[1])
    problems = violations(workspace, sys.argv[2:])
    print("\n".join(problems))
    sys.exit(1 if problems else 0)
