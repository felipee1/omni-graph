import argparse
import json
import math
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESAMPLES, SEED = 10_000, 20261130


def success(run: dict[str, Any]) -> float:
    if run["category"] == "B" and run.get("rule_violations"):
        return 0.0
    return 1.0 if run.get("hidden_passed") else 0.0


METRICS: dict[str, Callable[[dict[str, Any]], float]] = {
    "success": success,
    "broke": lambda run: 1.0 if run.get("broke_repos") else 0.0,
    "violations": lambda run: float(len(run.get("rule_violations") or [])),
    "f1": lambda run: float(run.get("answer_f1") or 0.0),
    "tokens": lambda run: float(run.get("tokens") or 0),
}


def per_task(runs: list[dict[str, Any]], categories: str, metric: str, condition: str) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        if run["category"] in categories and run["condition"] == condition:
            grouped[run["task"]].append(METRICS[metric](run))
    return {task: float(np.mean(values)) for task, values in grouped.items()}


def paired(runs: list[dict[str, Any]], categories: str, metric: str, first: str, second: str) -> tuple[np.ndarray, np.ndarray]:
    a, b = per_task(runs, categories, metric, first), per_task(runs, categories, metric, second)
    tasks = sorted(set(a) & set(b))
    return np.array([a[t] for t in tasks]), np.array([b[t] for t in tasks])


def bootstrap_lower(differences: np.ndarray) -> float:
    if len(differences) == 0:
        return float("nan")
    rng = np.random.default_rng(SEED)
    means = differences[rng.integers(0, len(differences), (RESAMPLES, len(differences)))].mean(axis=1)
    return float(np.percentile(means, 2.5))


def wilcoxon_p(differences: np.ndarray) -> float:
    nonzero = differences[differences != 0]
    n = len(nonzero)
    if n == 0:
        return 1.0
    ranks = np.argsort(np.argsort(np.abs(nonzero))) + 1.0
    for value in np.unique(np.abs(nonzero)):
        tied = np.abs(nonzero) == value
        ranks[tied] = ranks[tied].mean()
    statistic = ranks[nonzero > 0].sum()
    mean, spread = n * (n + 1) / 4, math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
    return float(math.erfc(abs(statistic - mean) / spread / math.sqrt(2))) if spread else 1.0


def difference(runs: list[dict[str, Any]], categories: str, metric: str, first: str, second: str) -> dict[str, float]:
    a, b = paired(runs, categories, metric, first, second)
    delta = a - b
    return {"first": float(a.mean()) if len(a) else float("nan"), "second": float(b.mean()) if len(b) else float("nan"),
            "diff": float(delta.mean()) if len(delta) else float("nan"), "lower": bootstrap_lower(delta), "p": wilcoxon_p(delta), "tasks": len(delta)}


def hypotheses(runs: list[dict[str, Any]]) -> list[dict[str, object]]:
    h1 = difference(runs, "A", "success", "C3", "C0")
    h2 = difference(runs, "A", "success", "C3", "C2")
    h3 = difference(runs, "AB", "broke", "C3", "C0")
    h4, h4b = difference(runs, "B", "violations", "C3", "C0"), difference(runs, "B", "violations", "C3", "C2")
    h5, h6 = difference(runs, "C", "success", "C3", "C0"), difference(runs, "D", "f1", "C3", "C0")
    h7, h7t = difference(runs, "E", "success", "C3", "C0"), difference(runs, "E", "tokens", "C3", "C0")
    h8, h8b = difference(runs, "A", "tokens", "C3", "C0"), difference(runs, "A", "tokens", "C3", "C2")
    return [
        {"id": "H1", "pass": h1["diff"] >= 0.25 and h1["lower"] > 0, "detail": h1},
        {"id": "H2", "pass": h2["lower"] > -0.05, "detail": h2},
        {"id": "H3", "pass": h3["first"] <= 0.5 * h3["second"], "detail": h3},
        {"id": "H4", "pass": h4["first"] <= 0.5 * h4["second"] and h4b["first"] <= h4b["second"], "detail": h4 | {"vs_C2": h4b["second"]}},
        {"id": "H5", "pass": h5["diff"] >= 0.30, "detail": h5},
        {"id": "H6", "pass": h6["diff"] >= 0.20, "detail": h6},
        {"id": "H7", "pass": h7["first"] >= h7["second"] - 0.05 and h7t["first"] <= 1.15 * h7t["second"], "detail": h7 | {"tokens": h7t}},
        {"id": "H8", "pass": h8["first"] <= h8["second"] and h8b["first"] <= h8b["second"], "detail": h8 | {"vs_C2": h8b["second"]}},
    ]


def report(results: list[dict[str, object]], runs: list[dict[str, Any]], source: Path) -> str:
    lines = ["# Arena results", "", f"Runs: {len(runs)} from `{source.name}`; dry runs and infrastructure failures excluded.", "",
             "| Hypothesis | Pass | C3 | Baseline | Difference | 95% lower bound | Wilcoxon p | Tasks |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in results:
        d = row["detail"]
        assert isinstance(d, dict)
        lines.append(f"| {row['id']} | {'yes' if row['pass'] else 'no'} | {d['first']:.3f} | {d['second']:.3f} | {d['diff']:+.3f} |"
                     f" {d['lower']:+.3f} | {d['p']:.3f} | {d['tasks']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=ROOT / "arena" / "results.jsonl")
    parser.add_argument("--out", type=Path, default=ROOT / "arena" / "report.md")
    args = parser.parse_args()
    runs = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [r for r in runs if not r.get("dry_run") and not r.get("infrastructure_failure")]
    results = hypotheses(runs)
    args.out.write_text(report(results, runs, args.results), encoding="utf-8")
    print(json.dumps([{"id": r["id"], "pass": r["pass"]} for r in results]))


if __name__ == "__main__":
    main()
