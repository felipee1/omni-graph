import json
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "arena"))

from analyze import hypotheses, report, success  # noqa: E402

RAW = ROOT / "bench" / "results" / "raw"
EXPLORATORY = ROOT / "arena" / "exploratory-2026-12-01"
OUT = ROOT / "reports" / "evidence.json"
SEED, RESAMPLES = 20261130, 10_000
SYSTEMS = ["N0", "N1", "N2", "v2", "A1", "A2", "A3", "A4"]
NUMERIC = ["iterations", "peak_context_tokens", "mean_context_tokens", "final_context_tokens", "initial_context_tokens", "total_tokens",
           "non_cached_tokens", "input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "cost_usd",
           "seconds", "tool_calls_total", "omni_tool_calls", "exploration_tool_calls", "edit_tool_calls", "omni_context_tokens",
           "instruction_tokens", "extraction_llm_tokens", "extraction_local_tokens_indexed", "extraction_wall_seconds", "extraction_peak_rss_mb"]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def real(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in runs if not r.get("dry_run") and not r.get("infrastructure_failure") and not r.get("superseded")]


LEAN_BRIEF = "38531ba"


def includes(commit: str, ancestor: str = LEAN_BRIEF) -> bool:
    done = subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, commit], cwd=ROOT, capture_output=True, timeout=30)
    return done.returncode == 0


def git_commit() -> str:
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()


def solved(run: dict[str, Any]) -> float:
    if run.get("category") == "D":
        return 1.0 if float(run.get("answer_f1") or 0.0) >= 0.999 else 0.0
    return float(success(run))


def stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "mean": None, "median": None, "p95": None}
    return {"n": len(values), "mean": float(np.mean(values)), "median": float(statistics.median(values)), "p95": float(np.percentile(values, 95))}


def ci(values: list[float]) -> list[float | None]:
    if len(values) < 2:
        return [None, None]
    data = np.array(values)
    means = data[np.random.default_rng(SEED).integers(0, len(data), (RESAMPLES, len(data)))].mean(axis=1)
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]


def task_means(runs: list[dict[str, Any]], value: Any) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        grouped[run["task"]].append(float(value(run)))
    return {task: float(np.mean(v)) for task, v in grouped.items()}


def paired_delta(runs: list[dict[str, Any]], value: Any, first: str, second: str) -> dict[str, Any]:
    a = task_means([r for r in runs if r["condition"] == first], value)
    b = task_means([r for r in runs if r["condition"] == second], value)
    tasks = sorted(set(a) & set(b))
    deltas = [a[t] - b[t] for t in tasks]
    base = float(np.mean([b[t] for t in tasks])) if tasks else None
    diff = float(np.mean(deltas)) if deltas else None
    return {"tasks": len(tasks), "first": float(np.mean([a[t] for t in tasks])) if tasks else None, "second": base, "diff": diff,
            "relative": diff / base if diff is not None and base else None, "ci95": ci(deltas)}


def condition_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    solved_runs = sum(solved(r) for r in runs)
    cost = sum(float(r.get("cost_usd") or 0.0) for r in runs)
    extraction = sum(float(r.get("extraction_llm_tokens") or 0) for r in runs)
    found: dict[str, Any] = {"runs": len(runs), "tasks": len({r["task"] for r in runs}), "solved": solved_runs,
                             "pass_rate": solved_runs / len(runs) if runs else None,
                             "pass_rate_ci95": ci(list(task_means(runs, solved).values())),
                             "broke_rate": float(np.mean([1.0 if r.get("broke_repos") else 0.0 for r in runs])) if runs else None,
                             "violations_mean": float(np.mean([len(r.get("rule_violations") or []) for r in runs if r.get("category") == "B"] or [0])),
                             "answer_f1_mean": float(np.mean([float(r.get("answer_f1") or 0) for r in runs if r.get("category") == "D"] or [0])),
                             "cost_total_usd": cost, "cost_per_solved_usd": cost / solved_runs if solved_runs else None,
                             "extraction_llm_tokens_total": extraction}
    for name in NUMERIC:
        found[name] = stats([float(r.get(name) or 0) for r in runs])
    tokens = [float(r.get("total_tokens") or 0) for r in runs]
    found["token_totals"] = {"task_tokens_mean": float(np.mean(tokens)) if tokens else None,
                             "task_plus_amortized_extraction_mean": float(np.mean(tokens)) + extraction / len(runs) if runs else None,
                             "task_plus_full_extraction_mean": float(np.mean([t + float(r.get("extraction_llm_tokens") or 0) for t, r in zip(tokens, runs, strict=True)])) if runs else None}
    return found


def context_curve(runs: list[dict[str, Any]], minimum: int = 3) -> list[dict[str, float]]:
    curve = []
    for index in range(60):
        values = [r["turn_context_tokens"][index] for r in runs if len(r.get("turn_context_tokens") or []) > index]
        if len(values) < minimum:
            break
        curve.append({"turn": index + 1, "mean": float(np.mean(values)), "n": len(values)})
    return curve


def prompt_summary(task: str, limit: int = 160) -> str:
    text = " ".join((ROOT / "arena" / "tasks" / task / "prompt.md").read_text(encoding="utf-8").split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def badge(row: dict[str, Any]) -> str:
    if "C0" not in row or "C3" not in row:
        return "Not paired"
    a, b = row["C0"]["solved"] >= 0.5, row["C3"]["solved"] >= 0.5
    return {(True, True): "Both pass", (False, False): "Both fail", (False, True): "Omni win", (True, False): "Omni loss"}[(a, b)]


def per_task(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for task in sorted({r["task"] for r in runs}):
        group = [r for r in runs if r["task"] == task]
        row: dict[str, Any] = {"task": task, "category": group[0]["category"], "prompt": prompt_summary(task),
                               "prompt_hash_match": len({r["prompt_sha256"] for r in group}) == 1,
                               "reused_conditions": sorted({r["condition"] for r in group if r.get("reused_from")})}
        for condition in sorted({r["condition"] for r in group}):
            mine = [r for r in group if r["condition"] == condition]
            row[condition] = {"runs": len(mine), "solved": float(np.mean([solved(r) for r in mine])),
                              "broke": float(np.mean([1.0 if r.get("broke_repos") else 0.0 for r in mine])),
                              **{k: float(np.mean([float(r.get(k) or 0) for r in mine])) for k in
                                 ("iterations", "peak_context_tokens", "total_tokens", "cost_usd", "seconds", "extraction_llm_tokens", "answer_f1",
                                  "exploration_tool_calls", "omni_tool_calls")}}
        row["badge"] = badge(row)
        if "C0" in row and "C3" in row:
            row["delta"] = {k: row["C3"][k] - row["C0"][k] for k in ("iterations", "peak_context_tokens", "total_tokens", "cost_usd")}
        rows.append(row)
    return rows


def arena_section(runs: list[dict[str, Any]], source: str) -> dict[str, Any]:
    conditions = sorted({r["condition"] for r in runs})
    deltas = {}
    for other in [c for c in conditions if c != "C3"]:
        deltas[f"C3_vs_{other}"] = {name: paired_delta(runs, value, "C3", other) for name, value in {
            "pass_rate": solved, "iterations": lambda r: r.get("iterations") or 0, "peak_context_tokens": lambda r: r.get("peak_context_tokens") or 0,
            "mean_context_tokens": lambda r: r.get("mean_context_tokens") or 0, "total_tokens": lambda r: r.get("total_tokens") or 0,
            "non_cached_tokens": lambda r: r.get("non_cached_tokens") or 0, "cost_usd": lambda r: r.get("cost_usd") or 0,
            "exploration_tool_calls": lambda r: r.get("exploration_tool_calls") or 0, "broke": lambda r: 1.0 if r.get("broke_repos") else 0.0}.items()}
    hashes = defaultdict(set)
    for run in runs:
        hashes[run["task"]].add(run["prompt_sha256"])
    return {"source": source, "runs": len(runs), "max_attempt": max((int(r.get("attempt", 1)) for r in runs), default=0), "models": sorted({str(r.get("model_reported") or r.get("model")) for r in runs}),
            "commits": sorted({str(r.get("commit")) for r in runs}), "prompt_hash_mismatches": sorted(t for t, h in hashes.items() if len(h) > 1),
            "by_condition": {c: condition_summary([r for r in runs if r["condition"] == c]) for c in conditions},
            "by_category": {cat: {c: condition_summary([r for r in runs if r["condition"] == c and r["category"] == cat]) for c in conditions}
                            for cat in sorted({r["category"] for r in runs})},
            "deltas": deltas, "hypotheses": hypotheses(runs) if runs else [],
            "context_curves": {c: context_curve([r for r in runs if r["condition"] == c]) for c in conditions}, "per_task": per_task(runs)}


def engine_section() -> dict[str, Any]:
    merged = RAW / "goals-m7-perf.json"
    data = json.loads(merged.read_text(encoding="utf-8")) if merged.exists() else {}
    suites = data.get("suites", {})
    retrieval: dict[str, Any] = {}
    if "retrieval" in suites:
        queries, systems = suites["retrieval"]["queries"], suites["retrieval"]["systems"]
        for system in [s for s in SYSTEMS if s in systems]:
            rows = systems[system]["per_query"]
            test = [q for q, m in queries.items() if m["split"] == "test"]
            entry: dict[str, Any] = {}
            for name, members in [("all", test)] + [(s, [q for q in test if s in queries[q]["slices"]]) for s in sorted({x for m in queries.values() for x in m["slices"]})]:
                scored = [q for q in members if "ndcg@10" in rows.get(q, {})]
                silent = [q for q in members if "silence" in rows.get(q, {})]
                entry[name] = {k: float(np.mean([rows[q][k] for q in scored])) for k in ("ndcg@10", "recall@20", "mrr")} if scored else {}
                entry[name] |= {"queries": len(scored)} | ({"silence": float(np.mean([rows[q]["silence"] for q in silent])), "silent_queries": len(silent)} if silent else {})
            retrieval[system] = entry
    goals = []
    report = ROOT / "goals-report.md"
    if report.exists():
        for line in report.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and re.match(r"^[A-Z]\d", cells[0]):
                goals.append({"goal": cells[0], "status": cells[1], "value": "|".join(cells[2:-1]), "title": cells[-1]})
    return {"source": merged.name if merged.exists() else None, "commit": data.get("commit"), "date": data.get("date"), "machine": data.get("machine"),
            "retrieval": retrieval, "brief": suites.get("brief", {}).get("metrics"),
            "subsystems": {k: suites[k].get("metrics") for k in ("linking", "contracts", "impact", "dedup", "staleness", "compaction", "rollback", "doctor") if k in suites},
            "perf": suites.get("perf", {}).get("metrics"), "index_memory_mb": suites.get("perf", {}).get("index_memory_mb"),
            "goals": goals, "goals_report": report.name if report.exists() else None}


def longitudinal_section(records: list[dict[str, Any]]) -> dict[str, Any]:
    days: dict[int, dict[str, Any]] = defaultdict(dict)
    cumulative: dict[str, float] = defaultdict(float)
    for record in sorted(records, key=lambda r: (r["day"], r["condition"])):
        spent = float(record.get("total_tokens") or 0) + float(record.get("extraction_llm_tokens") or 0)
        cumulative[record["condition"]] += spent
        days[record["day"]]["theme"] = record.get("theme")
        days[record["day"]][record["condition"]] = {
            "passed": bool(record.get("passed")), "broke_repos": record.get("broke_repos"), "iterations": record.get("iterations"),
            "peak_context_tokens": record.get("peak_context_tokens"), "total_tokens": record.get("total_tokens"), "cost_usd": record.get("cost_usd"),
            "extraction_llm_tokens": record.get("extraction_llm_tokens", 0), "extraction_cost_usd": record.get("extraction_cost_usd", 0.0),
            "cumulative_tokens_with_learning": cumulative[record["condition"]], "instruction_tokens": record.get("instruction_tokens"),
            "store_before": record.get("store_before"), "store_after": record.get("store_after"), "learned": record.get("learned"),
            "lesson": record.get("lesson"), "sync_seconds": record.get("sync_seconds"), "consolidation": record.get("consolidation"),
            "omni_tool_calls": record.get("omni_tool_calls"), "exploration_tool_calls": record.get("exploration_tool_calls"),
            "prompt_sha256": record.get("prompt_sha256"), "seconds": record.get("seconds"),
            "setup_extraction": {k: record[k] for k in ("extraction_wall_seconds", "extraction_peak_rss_mb", "extraction_local_tokens_indexed",
                                                        "extraction_nodes", "extraction_edges") if k in record}}
    hashes_ok = all(len({r.get("prompt_sha256") for r in records if r["day"] == d}) == 1 for d in {r["day"] for r in records})
    l3 = [r for r in records if r["condition"] == "L3"]
    return {"records": len(records), "prompt_hashes_identical_per_day": hashes_ok, "days": {str(k): v for k, v in sorted(days.items())},
            "lean_brief_l3": bool(l3) and all(includes(str(r.get("commit"))) for r in l3)}


def run_card(run: dict[str, Any]) -> dict[str, Any]:
    return {"condition": run.get("condition"), "solved": solved(run), "iterations": run.get("iterations"), "peak_context_tokens": run.get("peak_context_tokens"),
            "total_tokens": run.get("total_tokens"), "cost_usd": run.get("cost_usd"), "seconds": run.get("seconds"), "broke_repos": run.get("broke_repos"),
            "answer_f1": run.get("answer_f1"), "tools": [t["tool"] for t in run.get("trace", []) if t.get("main")][:40],
            "exploration_tool_calls": run.get("exploration_tool_calls"), "omni_tool_calls": run.get("omni_tool_calls"),
            "omni_context_tokens": run.get("omni_context_tokens"), "initial_context_tokens": run.get("initial_context_tokens"),
            "hidden_log": str(run.get("hidden_log", ""))[-800:],
            "receipts": [r | {"text": r["text"][:2500]} for r in run.get("receipts", [])[:2]], "final_message": str(run.get("final_message", ""))[:1500],
            "diff": str(run.get("diff", ""))[:3000], "prompt_sha256": run.get("prompt_sha256")}


def receipts_section(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pairs = []
    for task in sorted({r["task"] for r in runs}):
        c0 = [r for r in runs if r["task"] == task and r["condition"] == "C0"]
        c3 = [r for r in runs if r["task"] == task and r["condition"] == "C3"]
        if c0 and c3:
            a, b = c0[0], c3[0]
            gain = solved(b) - solved(a)
            saving = (float(a.get("total_tokens") or 0) - float(b.get("total_tokens") or 0)) / max(1.0, float(a.get("total_tokens") or 1))
            pairs.append((task, a["category"], gain, saving, a, b))
    chosen, used = [], set()
    slots = [("Cross-repo change (category A)", "A"), ("Rule following (category B)", "B"), ("Learned knowledge (category C)", "C"),
             ("Question answering or simple task efficiency (categories D and E)", "DE")]
    for label, categories in slots:
        options = sorted([p for p in pairs if p[1] in categories and p[0] not in used], key=lambda p: (-p[2], -p[3]))
        if options and (options[0][2] > 0 or options[0][3] > 0):
            task, _, gain, saving, a, b = options[0]
            used.add(task)
            chosen.append({"label": label, "task": task, "kind": "win", "solved_gain": gain, "token_saving": saving, "C0": run_card(a), "C3": run_card(b)})
    worst = sorted([p for p in pairs if p[0] not in used], key=lambda p: (p[2], p[3]))
    if worst:
        task, _, gain, saving, a, b = worst[0]
        chosen.append({"label": "Honest failure, tie or limitation", "task": task, "kind": "loss" if gain < 0 or saving < 0 else "tie",
                       "solved_gain": gain, "token_saving": saving, "C0": run_card(a), "C3": run_card(b)})
    for item in chosen:
        item["prompt"] = (ROOT / "arena" / "tasks" / item["task"] / "prompt.md").read_text(encoding="utf-8")
        item["prompt_hash_match"] = item["C0"]["prompt_sha256"] == item["C3"]["prompt_sha256"]
    return chosen


def reused_runs(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fresh = {r["task"] for r in results if r["condition"] == "C2"}
    old = real(load_jsonl(EXPLORATORY / "results.jsonl"))
    return [r | {"reused_from": EXPLORATORY.name} for r in old if r["condition"] == "C2" and r["attempt"] == 1 and r["task"] not in fresh]


def main() -> None:
    results = real(load_jsonl(ROOT / "arena" / "results.jsonl"))
    pilot = real(load_jsonl(ROOT / "arena" / "pilot.jsonl"))
    longitudinal = real(load_jsonl(ROOT / "arena" / "longitudinal.jsonl") + load_jsonl(ROOT / "arena" / "longitudinal-l3.jsonl"))
    dry = load_jsonl(ROOT / "arena" / "dry-run.jsonl")
    reused = reused_runs(results) if results else []
    arena_runs, source = (results + reused, "arena/results.jsonl" + (f" + {len(reused)} reused C2 runs" if reused else "")) if results else (pilot, "arena/pilot.jsonl (pilot only)")
    if arena_runs:
        (ROOT / "arena" / "report.md").write_text(report(hypotheses(arena_runs), arena_runs, Path(source.split(" ")[0])), encoding="utf-8")
    paid = [r for path in (ROOT / "arena").glob("*.jsonl") for r in load_jsonl(path) if not r.get("dry_run")]
    spent = sum(float(r.get("cost_usd") or 0) + float(r.get("extraction_cost_usd") or 0) for r in paid)
    stamps = sorted(str(r["started_at"]) for r in results + pilot + longitudinal if r.get("started_at"))
    evidence = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "commit": git_commit(), "spent_usd": spent,
                "window": [stamps[0], stamps[-1]] if stamps else None,
                "completed": {"pilot": len(pilot), "arena": len(results), "arena_reused": len(reused), "longitudinal": len(longitudinal)},
                "planned": {"pilot": 10, "arena_c0_c3_one_attempt": 48, "arena_full": 216, "longitudinal": 15},
                "dry_run": {"records": len(dry), "failures": sum(1 for r in dry if r.get("infrastructure_failure")),
                            "prompt_hash_mismatches": sorted({r["task"] for r in dry for o in dry if o["task"] == r["task"] and o["prompt_sha256"] != r["prompt_sha256"]})},
                "engine": engine_section(), "arena": arena_section(arena_runs, source),
                "pilot": {"runs": len(pilot), "note": "pilot runs (PLAN 7.4: not reused for the analysis)"} if results else None,
                "longitudinal": longitudinal_section(longitudinal), "receipts": receipts_section(arena_runs)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(evidence, indent=1, default=str), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
