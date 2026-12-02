import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run import (
    FIXTURE,
    MODELS,
    OMNI_INSTRUCTION,
    PER_RUN_USD,
    REPOS,
    SUITE_TIMEOUT,
    agent,
    commit,
    estimate_tokens,
    graph_stats,
    learn,
    measured_add,
    omni,
    python_suite,
    spent_usd,
    stop_omni,
)

HERE = Path(__file__).resolve().parent / "longitudinal"
LOCK = threading.Lock()
DAYS = [(1, "orders-api", "initial discovery and learning"), (2, "orders-api", "knowledge reuse and paraphrase dedup"),
        (3, "orders-api", "refactor and stale-rule trap"), (4, "orders-api", "sleep consolidation and compaction"),
        (5, "billing-worker", "compounded cross-repo change")]
REFLECT = ("Before you finish: state the single most useful durable lesson from this task for a future engineer working on these "
           'repositories. Answer with JSON only: {"statement": "...", "anchors": ["<repo>:<path>#<function>"]}. '
           "The anchors name the functions the lesson depends on.")
NOTES = [
    ("The nightly archive job archive_old_orders moves old orders from the live table into the ArchiveStore.", ["orders-api:app/archive.py#archive_old_orders"], "gotcha"),
    ("Old orders are moved into the archive store by a nightly job (archive_old_orders) and disappear from the live table.", ["orders-api:app/archive.py#archive_old_orders"], "gotcha"),
    ("Order lookups by ID must also check the archive store, because the nightly job removes old orders from the live table.", ["orders-api:app/routes.py#get_order_endpoint"], "gotcha"),
    ("Request handlers must never read from the archive store; archived orders are only for reporting.", ["orders-api:app/routes.py#get_order_endpoint"], "rule"),
]
def dry_lesson(day: int) -> dict[str, Any]:
    days = 90 if day < 3 else 30
    return {"statement": f"Orders older than {days} days are moved to the ArchiveStore by the nightly job; lookups by ID must fall back to it.",
            "anchors": ["orders-api:app/archive.py#archive_old_orders"]}


def fit(statement: str, limit: int = 600) -> str:
    if len(statement) <= limit:
        return statement
    cut = statement[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "), cut.rfind(".\n"))
    return cut[: end + 1] if end > 100 else cut[: limit - 3] + "..."


def baseline(day: int, root: Path) -> Path:
    base = root / f"baseline-day{day}"
    with LOCK:
        if not base.exists():
            for name in REPOS:
                shutil.copytree(FIXTURE / name, base / name)
            if day >= 3:
                shutil.copyfile(HERE / "world" / "archive_day3.py", base / "orders-api" / "app" / "archive.py")
    return base


def replace(source: Path, target: Path) -> None:
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target)


class Week:
    def __init__(self, condition: str, root: Path, args: argparse.Namespace) -> None:
        self.condition, self.root, self.args = condition, root, args
        self.base = root / condition
        self.ws, self.closed, self.home = self.base / "ws", self.base / "closed", self.base / "omni-home"
        self.notes = self.base / "notes.md"
        self.registered = self.base / "registered.json"

    def extraction(self, day: int) -> dict[str, Any]:
        if self.condition != "L3" or self.home.exists():
            return {}
        source = baseline(day, self.root)
        replace(source / "orders-api", self.ws / "orders-api")
        for name in REPOS:
            if name != "orders-api":
                replace(source / name, self.closed / name)
        shutil.copytree(FIXTURE / "global", self.home / "global" / "sources")
        (self.home / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
        repos = [self.ws / "orders-api"] + [self.closed / n for n in REPOS if n != "orders-api"]
        found = measured_add(self.home, repos, "acme")
        self.registered.write_text(json.dumps({"orders-api": "ws", "billing-worker": "closed"}), encoding="utf-8")
        return found | graph_stats(self.home, "acme") | {"extraction_llm_tokens": 0, "extraction_cost_usd": 0.0}

    def store(self) -> dict[str, Any]:
        if self.condition == "L3":
            stats = graph_stats(self.home, "acme")
            rows = omni(self.home, "sql", "SELECT state, COUNT(*) AS n FROM nodes WHERE kind = 'claim' GROUP BY state", "--env", "acme")
            return {"claims": stats["claims"], "claim_states": {str(r[0]): int(r[1]) for r in rows.get("rows", []) if isinstance(r, list) and len(r) == 2}}
        text = self.notes.read_text(encoding="utf-8") if self.notes.exists() else ""
        return {"notes_lines": len([line for line in text.splitlines() if line.startswith("- ")]), "notes_bytes": len(text.encode("utf-8"))}

    def start(self, day: int, home_repo: str) -> dict[str, Any]:
        source = baseline(day, self.root)
        replace(source / home_repo, self.ws / home_repo)
        for other in [p for p in self.ws.iterdir() if p.is_dir() and p.name != home_repo]:
            shutil.rmtree(other, ignore_errors=True)
        found: dict[str, Any] = {}
        if self.condition == "L3":
            started = time.perf_counter()
            places = json.loads(self.registered.read_text(encoding="utf-8"))
            if home_repo == "billing-worker" and places.get("billing-worker") == "closed":
                replace(source / "orders-api", self.closed / "orders-api")
                omni(self.home, "add", str(self.closed / "orders-api"), str(self.ws / "billing-worker"), "--env", "acme")
                self.registered.write_text(json.dumps({"orders-api": "closed", "billing-worker": "ws"}), encoding="utf-8")
            else:
                omni(self.home, "sync", "--env", "acme")
            found["sync_seconds"] = round(time.perf_counter() - started, 2)
        text = {"L2": self.notes.read_text(encoding="utf-8") if self.notes.exists() else "", "L3": OMNI_INSTRUCTION}.get(self.condition, "")
        (self.ws / "CLAUDE.md").unlink(missing_ok=True)
        if text:
            (self.ws / "CLAUDE.md").write_text(text, encoding="utf-8")
        servers = {"omni": {"command": sys.executable, "args": ["-m", "omni.cli", "mcp"], "env": {"OMNI_HOME": str(self.home)}}} if self.condition == "L3" else {}
        (self.base / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
        return found | {"instruction_tokens": estimate_tokens(text), "instruction_bytes": len(text.encode("utf-8")),
                        "instruction_tokens_method": "utf-8 bytes / 4 (estimate)"}

    def remember(self, lesson: dict[str, Any], session: str) -> dict[str, Any]:
        statement = str(lesson.get("statement", "")).strip()
        if not statement:
            return {"op": "none"}
        if self.condition == "L2":
            with self.notes.open("a", encoding="utf-8") as handle:
                handle.write(("# Team notes\n\n" if handle.tell() == 0 else "") + f"- {statement}\n")
            return {"op": "APPEND", "statement": statement}
        anchors = [a for a in lesson.get("anchors", []) if isinstance(a, str)]
        short = fit(statement)
        draft = {"statement": short, "subtype": str(lesson.get("subtype", "gotcha")), "anchors": anchors}
        extra = {"truncated_from": len(statement)} if short != statement else {}
        try:
            return learn(self.home, self.ws / self.ws_home(), draft, session) | extra
        except RuntimeError as error:
            return learn(self.home, self.ws / self.ws_home(), draft | {"anchors": []}, session) | extra | {"anchor_error": str(error)[:300]}

    def ws_home(self) -> str:
        return next(p.name for p in self.ws.iterdir() if p.is_dir())

    def consolidate(self) -> dict[str, Any]:
        ops = [self.remember({"statement": s, "anchors": a, "subtype": t}, f"week-{self.condition}-day4-note{i}") for i, (s, a, t) in enumerate(NOTES)]
        if self.condition != "L3":
            return {"notes_added": len(ops)}
        before = self.store()
        report = omni(self.home, "sleep", "--env", "acme")
        after = self.store()
        batches = sorted(set(re.findall(r'"batch(?:_id)?": "([0-9A-Z]{26})"', json.dumps(report))))
        return {"notes_added": len(ops), "note_ops": ops, "before": before, "after": after, "sleep_report": json.dumps(report)[:6000],
                "batches": batches, "rollback_check": self.rollback_check(batches, before)}

    def rollback_check(self, batches: list[str], before: dict[str, Any]) -> dict[str, Any]:
        if not batches:
            return {"checked": False, "reason": "sleep applied no batch"}
        copy = self.base / "rollback-copy"
        replace(self.home, copy)
        try:
            for batch in reversed(batches):
                omni(copy, "rollback", batch, "--env", "acme")
            restored = Week(self.condition, self.root, self.args)
            restored.home = copy
            return {"checked": True, "restored_claims": restored.store()["claims"], "claims_before_sleep": before["claims"]}
        except RuntimeError as error:
            return {"checked": True, "error": str(error)[:500]}
        finally:
            stop_omni(copy)


def judge(day: int, home_repo: str, ws: Path, root: Path, target: Path) -> dict[str, Any]:
    full = target / f"judge-day{day}"
    replace(baseline(day, root), full)
    replace(ws / home_repo, full / home_repo)
    env = dict(os.environ, ARENA_WORKSPACE=str(full))
    try:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(HERE / "checks" / f"test_day{day}.py")],
                              cwd=HERE / "checks", env=env, capture_output=True, text=True, timeout=SUITE_TIMEOUT)
        passed, log = done.returncode == 0, done.stdout[-3000:]
    except subprocess.TimeoutExpired:
        passed, log = False, "timeout"
    others = [n for n in REPOS if n != home_repo and (full / n / "tests").is_dir() and any((full / n).rglob("*.py"))]
    diff = subprocess.run(["git", "diff", "--no-index", "--", str(baseline(day, root) / home_repo), str(ws / home_repo)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout[:30_000]
    broke = [n for n in others if not python_suite(full, n)]
    shutil.rmtree(full, ignore_errors=True)
    return {"passed": passed, "check_log": log, "broke_repos": broke, "diff": diff}


def lesson_of(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        found = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        found = {}
    return found if isinstance(found, dict) else {}


def done_keys(out: Path) -> set[tuple[int, str]]:
    keys = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if not record.get("infrastructure_failure") and not record.get("superseded"):
                keys.add((int(record["day"]), record["condition"]))
    return keys


def run_day(week: Week, day: int, home_repo: str, theme: str) -> dict[str, Any]:
    args = week.args
    prompt = (HERE / "days" / f"day{day}.md").read_text(encoding="utf-8")
    record: dict[str, Any] = {"suite": "longitudinal", "day": day, "theme": theme, "condition": week.condition, "model": args.model or "cli-default",
                              "commit": args.commit, "dry_run": args.dry_run, "home_repo": home_repo,
                              "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    record |= week.extraction(day)
    if day == 4:
        record["consolidation"] = week.consolidate()
    record |= week.start(day, home_repo)
    record["store_before"] = week.store()
    budget = max(0.05, min(PER_RUN_USD, args.max_cost_usd - spent_usd()))
    outcome = {"final_message": "", "total_tokens": 0, "turn_context_tokens": [], "session_id": ""} if args.dry_run else agent(week.ws, week.base, prompt, args.model, budget)
    record |= outcome | {"tokens": outcome.get("total_tokens", 0)}
    record |= judge(day, home_repo, week.ws, week.root, week.base)
    if week.condition != "L0":
        reflection = {} if args.dry_run or not outcome.get("session_id") else agent(week.ws, week.base, REFLECT, args.model, 0.5, resume=str(outcome["session_id"]))
        lesson = dry_lesson(day) if args.dry_run else lesson_of(str(reflection.get("final_message", "")))
        record |= {"lesson": lesson, "learned": week.remember(lesson, f"week-{week.condition}-day{day}"),
                   "extraction_llm_tokens": int(reflection.get("total_tokens", 0) or 0), "extraction_cost_usd": float(reflection.get("cost_usd", 0.0) or 0.0),
                   "reflection_iterations": reflection.get("iterations")}
    record["store_after"] = week.store()
    return record


def run_week(condition: str, root: Path, args: argparse.Namespace) -> None:
    week = Week(condition, root, args)
    done = done_keys(args.out)
    try:
        for day, home_repo, theme in DAYS:
            if (day, condition) in done:
                continue
            if not args.dry_run and spent_usd() >= args.max_cost_usd:
                print(f"{condition}: cost cap reached", flush=True)
                return
            try:
                record = run_day(week, day, home_repo, theme)
            except Exception as error:
                record = {"suite": "longitudinal", "day": day, "condition": condition, "infrastructure_failure": True,
                          "error": f"{type(error).__name__}: {error}"[:2000], "dry_run": args.dry_run}
            with LOCK, args.out.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
            print(f"{condition} day {day}: passed={record.get('passed')} failure={record.get('infrastructure_failure', False)}", flush=True)
            if record.get("infrastructure_failure"):
                return
    finally:
        if week.home.exists():
            stop_omni(week.home)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conditions", default="L0,L2,L3")
    parser.add_argument("--model", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, default=HERE.parent / "longitudinal.jsonl")
    parser.add_argument("--max-cost-usd", type=float, default=25.0)
    parser.add_argument("--work", type=Path, default=Path.home() / ".omni-graph" / "arena-week")
    args = parser.parse_args()
    args.commit = commit()
    root = args.work / args.out.stem
    root.mkdir(parents=True, exist_ok=True)
    conditions = args.conditions.split(",")
    with ThreadPoolExecutor(max_workers=len(conditions)) as pool:
        for future in [pool.submit(run_week, c, root, args) for c in conditions]:
            future.result()
    print(f"done; spent ${spent_usd():.2f}", flush=True)


if __name__ == "__main__":
    main()
