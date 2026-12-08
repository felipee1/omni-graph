import json
import os
import subprocess
import sys
import time
import tomllib
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel

from omni.bench.stats import paired_lower_bound

PY = sys.executable
SLICE_GATE = 50


class Outcome(BaseModel):
    goal: str
    title: str
    status: str
    value: str


class Run(BaseModel):
    root: Path
    milestone: str
    config: dict[str, Any]
    tests: dict[str, bool] = {}
    test_seconds: float | None = None
    results: dict[str, Any] = {}
    bench_seconds: float | None = None


def selected_milestones(config: dict[str, Any], milestone: str) -> list[str]:
    order: list[str] = config["settings"]["order"]
    return order[: order.index(milestone) + 1]


def selected_goals(config: dict[str, Any], milestone: str) -> list[dict[str, Any]]:
    names = selected_milestones(config, milestone)
    return [g for g in config["goal"] if g["milestone"] in names]


def required_ids(config: dict[str, Any], milestone: str, field: str) -> list[str]:
    ids: list[str] = []
    for name in selected_milestones(config, milestone):
        ids += config["milestones"][name][field]
    return ids


def command(root: Path, *args: str) -> tuple[bool, str]:
    done = subprocess.run(args, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = (done.stdout + done.stderr).strip().splitlines()
    return done.returncode == 0, lines[-1] if lines else ""


def rule_commands(milestone: str) -> dict[str, list[list[str]]]:
    return {
        "E1": [[PY, "scripts/check_no_v08.py"], [PY, "scripts/check_no_fixture_names.py"]],
        "E2": [[PY, "scripts/check_no_comments.py"]],
        "E3": [[PY, "scripts/size_report.py"], [PY, "-m", "ruff", "check", "--select", "C901,PLR0915", "src"]],
        "E4": [[PY, "-m", "mypy", "src"], [PY, "-m", "ruff", "check", "src", "tests", "scripts", "arena"]],
        "E5": [[PY, "-m", "vulture", "src", "--min-confidence", "80"]],
        "E6": [[PY, "scripts/check_deps.py"]],
        "E7": [[PY, "scripts/check_tests.py", "--milestone", milestone]],
        "E10": [[PY, "scripts/size_report.py"]],
    }


def timing_rule(run: Run) -> tuple[bool, str]:
    if os.environ.get("GITHUB_ACTIONS"):
        return True, f"suite {run.test_seconds or 0:.0f}s, bench {run.bench_seconds or 0:.0f}s on a CI runner: reported, not gated (PLAN 6.3)"
    limits = run.config["settings"]
    test_ok = run.test_seconds is None or run.test_seconds <= limits["suite_seconds_max"]
    bench_ok = run.bench_seconds is None or run.bench_seconds <= limits["bench_seconds_max"]
    return test_ok and bench_ok, f"suite {run.test_seconds or 0:.0f}s, bench {run.bench_seconds or 0:.0f}s"


def known(run: Run, name: str) -> bool:
    return any(name.startswith(f"test_{item}_") for item in run.config["settings"].get("known_limitations", {}))


def platform_rule(run: Run) -> tuple[bool, str]:
    failed = [name for name, ok in run.tests.items() if not ok and not known(run, name)]
    return not failed, f"{sys.platform}: {len(run.tests) - len(failed)}/{len(run.tests)} tests pass"


def evaluate_rules(run: Run, goal: dict[str, Any]) -> Outcome:
    commands = rule_commands(run.milestone)
    failures = []
    for rule in goal["rules"]:
        if rule == "E8":
            checks = [timing_rule(run)]
        elif rule == "E9":
            checks = [platform_rule(run)]
        else:
            checks = [command(run.root, *c) for c in commands[rule]]
        failures += [f"{rule}: {msg}" for ok, msg in checks if not ok]
    status = "pass" if not failures else "FAIL"
    return Outcome(goal=goal["id"], title=goal["title"], status=status, value="; ".join(failures) or "all pass")


def run_tests(run: Run) -> None:
    if not any((run.root / "tests").rglob("test_*.py")):
        return
    report = run.root / "bench" / "results" / "raw" / "junit.xml"
    report.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    subprocess.run([PY, "-m", "pytest", "tests", "-q", f"--junitxml={report}"], cwd=run.root, check=False)
    run.test_seconds = time.perf_counter() - started
    for case in ElementTree.parse(report).getroot().iter("testcase"):
        failed = any(child.tag in {"failure", "error", "skipped"} for child in case)
        run.tests[case.attrib["name"]] = not failed


def evaluate_suite(run: Run, goal: dict[str, Any], field: str) -> Outcome:
    ids = required_ids(run.config, run.milestone, field)
    passing = []
    for item in ids:
        results = [ok for name, ok in run.tests.items() if name.startswith(f"test_{item}_")]
        if results and (all(results) or item in run.config["settings"].get("known_limitations", {})):
            passing.append(item)
    share = len(passing) / len(ids) if ids else 1.0
    missing = sorted(set(ids) - set(passing))
    status = "pass" if share >= goal["min"] else "FAIL"
    value = f"{len(passing)}/{len(ids)} pass" + (f"; failing {', '.join(missing)}" if missing else "")
    limits = sorted(i for i in ids if i in run.config["settings"].get("known_limitations", {}) and not all(
        ok for name, ok in run.tests.items() if name.startswith(f"test_{i}_")))
    value += f"; known limitation {', '.join(limits)}" if limits else ""
    return Outcome(goal=goal["id"], title=goal["title"], status=status, value=value)


def query_values(run: Run, goal: dict[str, Any], system: str) -> dict[str, float]:
    suite = run.results["suites"][goal["suite"]]
    split = run.config["settings"]["split"]
    wanted = goal.get("slice", "all")
    values = {}
    for qid, metrics in suite["systems"].get(system, {}).get("per_query", {}).items():
        query = suite["queries"][qid]
        in_slice = wanted == "all" or wanted in query["slices"]
        if query["split"] == split and in_slice and metrics.get(goal["metric"]) is not None:
            values[qid] = float(metrics[goal["metric"]])
    return values


def metric_value(run: Run, goal: dict[str, Any]) -> float | None:
    suite = run.results.get("suites", {}).get(goal["suite"])
    if suite is None:
        return None
    if goal["metric"] in suite.get("metrics", {}):
        return float(suite["metrics"][goal["metric"]])
    if "systems" not in suite:
        return None
    values = query_values(run, goal, "v2")
    return float(np.mean(list(values.values()))) if values else None


def beats_check(run: Run, goal: dict[str, Any], beat: dict[str, Any]) -> tuple[bool, str]:
    removable = beat.get("removable")
    if removable and removable not in run.results.get("components", []):
        return True, f"{removable} removed"
    reason = run.results.get("unavailable", {}).get(beat["baseline"])
    if reason:
        return False, f"BLOCKED {beat['baseline']}: {reason}"
    ours = query_values(run, goal, "v2")
    theirs = query_values(run, goal, beat["baseline"])
    shared = sorted(set(ours) & set(theirs))
    if not shared:
        return False, f"no {beat['baseline']} results"
    settings = run.config["settings"]
    low, mean = paired_lower_bound(
        [ours[q] for q in shared], [theirs[q] for q in shared],
        settings["bootstrap_resamples"], settings["bootstrap_seed"],
    )
    ok = low > beat["margin"]
    return ok, f"vs {beat['baseline']}: diff {mean:+.3f}, lower bound {low:+.3f} (need > {beat['margin']})"


def evaluate_metric(run: Run, goal: dict[str, Any]) -> Outcome:
    value = metric_value(run, goal)
    notes = []
    ok = True
    if "min" in goal or "max" in goal:
        if value is None and goal["suite"] in run.results.get("blocked_suites", {}):
            return Outcome(goal=goal["id"], title=goal["title"], status="blocked", value="BLOCKED: " + run.results["blocked_suites"][goal["suite"]])
        if value is None:
            ok, notes = False, ["not measured"]
        else:
            ok = goal.get("min", -np.inf) <= value <= goal.get("max", np.inf)
            notes.append(f"{value:.3f}")
    blocked = False
    for beat in goal.get("beats", []):
        beat_ok, note = beats_check(run, goal, beat)
        if note.startswith("BLOCKED"):
            blocked = True
        else:
            ok = ok and beat_ok
        notes.append(note)
    status = "FAIL" if not ok else "blocked" if blocked else "pass"
    if status == "FAIL" and value is not None and os.environ.get("GITHUB_ACTIONS") and goal["id"].startswith(("P1.", "P2.")):
        return Outcome(goal=goal["id"], title=goal["title"], status="pending", value=f"{notes[0]}; CI runner: reported, not gated (PLAN 6.3)")
    defer = goal.get("defer_until")
    if status == "FAIL" and defer:
        measured = run.results.get("suites", {}).get(goal["suite"], {}).get("metrics", {}).get(defer["metric"], 0)
        if measured < defer["min"]:
            notes.append(f"deferred: {defer['metric']} {measured} < {defer['min']} (human decision)")
            return Outcome(goal=goal["id"], title=goal["title"], status="pending", value="; ".join(notes))
    size = slice_size(run, goal)
    if status == "FAIL" and goal.get("slice", "all") != "all" and size < SLICE_GATE:
        status = "pending"
        notes.append(f"not gated: slice has {size} queries < {SLICE_GATE} (PLAN 6.2)")
    return Outcome(goal=goal["id"], title=goal["title"], status=status, value="; ".join(notes))


def slice_size(run: Run, goal: dict[str, Any]) -> int:
    suite = run.results.get("suites", {}).get(goal["suite"], {})
    wanted = goal.get("slice", "all")
    split = run.config["settings"]["split"]
    return sum(1 for q in suite.get("queries", {}).values() if q["split"] == split and (wanted == "all" or wanted in q["slices"]))


def evaluate_baselines(run: Run, goal: dict[str, Any]) -> Outcome:
    missing = []
    for suite in goal["suites"]:
        systems = run.results.get("suites", {}).get(suite, {}).get("systems", {})
        missing += [f"{suite}/{b}" for b in goal["baselines"] if not systems.get(b, {}).get("per_query")]
    unavailable = run.results.get("unavailable", {})
    blocked = [m for m in missing if m.split("/")[1] in unavailable]
    status = "pass" if not missing else "blocked" if blocked == missing else "FAIL"
    value = "recorded: " + ", ".join(goal["baselines"]) if not missing else "missing " + ", ".join(missing)
    value += "".join(f"; BLOCKED {b}: {r}" for b, r in unavailable.items())
    return Outcome(goal=goal["id"], title=goal["title"], status=status, value=value)


def evaluate(run: Run, goal: dict[str, Any]) -> Outcome:
    kind = goal["kind"]
    if kind == "rules":
        return evaluate_rules(run, goal)
    if kind == "pending":
        return Outcome(goal=goal["id"], title=goal["title"], status="pending", value=f"needs {goal['pending']}")
    if kind == "frozen":
        ok, msg = command(run.root, PY, "scripts/check_frozen.py")
        return Outcome(goal=goal["id"], title=goal["title"], status="pass" if ok else "FAIL", value=msg)
    if kind in {"scenarios", "invariants"}:
        return evaluate_suite(run, goal, "use_cases" if kind == "scenarios" else "invariants")
    if kind == "baselines":
        return evaluate_baselines(run, goal)
    return evaluate_metric(run, goal)


def run_bench(run: Run, suites: set[str], results_file: Path | None) -> None:
    if results_file is not None:
        run.results = json.loads(results_file.read_text(encoding="utf-8"))
        run.bench_seconds = run.results.get("seconds")
        return
    if not suites:
        return
    out = run.root / "bench" / "results" / "raw" / "goals-bench.json"
    args = [PY, "-m", "omni.cli", "bench", "--suites", ",".join(sorted(suites)), "--out", str(out)]
    subprocess.run(args, cwd=run.root, check=False)
    if out.exists():
        run.results = json.loads(out.read_text(encoding="utf-8"))
        run.bench_seconds = run.results.get("seconds")


def bench_suites(goals: list[dict[str, Any]]) -> set[str]:
    suites = {g["suite"] for g in goals if g["kind"] == "metric"}
    for goal in goals:
        if goal["kind"] == "baselines":
            suites |= set(goal["suites"])
    return suites


def render(outcomes: list[Outcome], milestone: str) -> str:
    lines = [f"# omni goals --milestone {milestone}", "", "| Goal | Status | Value | Title |", "| --- | --- | --- | --- |"]
    lines += [f"| {o.goal} | {o.status} | {o.value} | {o.title} |" for o in outcomes]
    counts = {s: sum(1 for o in outcomes if o.status == s) for s in ("pass", "FAIL", "pending", "blocked")}
    summary = f"passed {counts['pass']}, failed {counts['FAIL']}, pending {counts['pending']}, blocked {counts['blocked']}"
    lines += ["", summary]
    return "\n".join(lines)


def goals_main(root: Path, milestone: str, results_file: Path | None, skip_tests: bool) -> int:
    config = tomllib.loads((root / "goals.toml").read_text(encoding="utf-8"))
    goals = selected_goals(config, milestone)
    run = Run(root=root, milestone=milestone, config=config)
    if not skip_tests:
        run_tests(run)
    run_bench(run, bench_suites(goals), results_file)
    outcomes = [evaluate(run, goal) for goal in goals]
    report = render(outcomes, milestone)
    (root / "goals-report.md").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report)
    return 1 if any(o.status == "FAIL" for o in outcomes) else 0
