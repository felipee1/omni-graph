import json
import sys
import tomllib
from pathlib import Path

from omni.bench.goals import Run, metric_value

ROOT = Path(__file__).resolve().parent.parent
GOALS = ("Q1", "Q2", "Q3", "Q4", "Q5", "L1", "L2", "L3")
TOLERANCE = 0.05


def verdict(goal: dict, acme: float | None, zeta: float | None) -> tuple[bool, str]:
    if acme is None or zeta is None:
        return False, "missing"
    if "max" in goal:
        return zeta <= acme + TOLERANCE and zeta <= goal["max"] + TOLERANCE, f"max {goal['max']}"
    floor = goal.get("min", float("-inf"))
    return zeta >= acme - TOLERANCE and zeta >= floor - TOLERANCE, f"min {floor}"


def main() -> int:
    config = tomllib.loads((ROOT / "goals.toml").read_text(encoding="utf-8"))
    acme, zeta = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
    rows = ["| Goal | Acme | Zeta | Limit | X1 |", "| --- | --- | --- | --- | --- |"]
    passed = True
    for goal in config["goal"]:
        if goal["kind"] != "metric" or not goal["id"].startswith(GOALS):
            continue
        values = [metric_value(Run(root=ROOT, milestone="M8", config=config, results=data), goal) for data in (acme, zeta)]
        ok, limit = verdict(goal, *values)
        passed &= ok
        shown = ["n/a" if v is None else f"{v:.3f}" for v in values]
        rows.append(f"| {goal['id']} | {shown[0]} | {shown[1]} | {limit} | {'pass' if ok else 'FAIL'} |")
    print("\n".join(rows))
    print(f"\nX1: {'pass' if passed else 'FAIL'} (each Zeta value within {TOLERANCE} of Acme and of its threshold)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
