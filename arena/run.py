import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))

import contextlib

from stream import summary

ARENA = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ARENA_ROOT", ARENA.parent))
FIXTURE = ROOT / "fixtures" / "acme"
TASKS = ROOT / "arena" / "tasks"
REPOS = sorted(p.name for p in FIXTURE.iterdir() if p.is_dir() and p.name not in {"global", "team"})
MODELS = Path(os.environ.get("OMNI_MODELS", Path.home() / ".omni-graph" / "models"))
AGENT_TIMEOUT, OMNI_TIMEOUT, SUITE_TIMEOUT, DIFF_TIMEOUT, BUILD_TIMEOUT = 15 * 60, 300, 180, 60, 300
PER_RUN_USD = 3.0
LOCK = threading.Lock()
LIMITED = threading.Event()
OMNI_INSTRUCTION = (
    "For cross-repo, multi-file, or unfamiliar tasks, call omni_brief once at the start (with workspace_path and intent) to get relevant "
    "rules, contracts, and code locations. Follow returned rules. Fetch skills with omni_get only when needed. Call omni_feedback only when "
    "a brief item was wrong, outdated, or missing. When you only need to inspect a function or span listed in the brief, use Read with "
    "offset/limit or omni_read_symbol instead of reading whole files.\n"
)


def commit() -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ARENA.parent, capture_output=True, text=True, timeout=30)
    return done.stdout.strip()


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text.encode("utf-8")) / 4)


def spent_usd() -> float:
    total = 0.0
    for path in ARENA.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not record.get("dry_run"):
                total += float(record.get("cost_usd") or 0.0) + float(record.get("extraction_cost_usd") or 0.0)
    return total


def omni(home: Path, *args: str) -> dict[str, Any]:
    environment = dict(os.environ, OMNI_HOME=str(home))
    done = subprocess.run([sys.executable, "-m", "omni.cli", *args], capture_output=True, text=True, env=environment,
                          encoding="utf-8", timeout=OMNI_TIMEOUT)
    if done.returncode != 0:
        raise RuntimeError(f"omni {args[0]} failed: {done.stdout[-2000:]} {done.stderr[-2000:]}")
    return json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}


def stop_omni(home: Path) -> None:
    subprocess.run([sys.executable, "-m", "omni.cli", "stop"], env=dict(os.environ, OMNI_HOME=str(home)), capture_output=True, timeout=60)


def measured_add(home: Path, repos: list[Path], env: str) -> dict[str, float]:
    environment = dict(os.environ, OMNI_HOME=str(home))
    started, peak = time.perf_counter(), 0
    process = subprocess.Popen([sys.executable, "-m", "omni.cli", "add", *map(str, repos), "--env", env], env=environment,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    watched = psutil.Process(process.pid)
    while process.poll() is None:
        if time.perf_counter() - started > BUILD_TIMEOUT:
            process.kill()
            raise RuntimeError("omni add timed out")
        with contextlib.suppress(psutil.Error):
            peak = max(peak, sum(m.memory_info().rss for m in [watched, *watched.children(recursive=True)]))
        time.sleep(0.2)
    if process.returncode:
        raise RuntimeError(f"omni add failed: {process.stderr.read().decode('utf-8', 'replace')[-2000:] if process.stderr else ''}")
    return {"extraction_wall_seconds": round(time.perf_counter() - started, 2), "extraction_peak_rss_mb": round(peak / 2**20, 1)}


def graph_stats(home: Path, env: str) -> dict[str, int]:
    path = home / "envs" / env / "omni.db"
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        return {"extraction_nodes": db.execute("SELECT COUNT(*) FROM nodes WHERE state != 'tombstoned'").fetchone()[0],
                "extraction_edges": db.execute("SELECT COUNT(*) FROM edges WHERE state = 'active'").fetchone()[0],
                "extraction_local_tokens_indexed": db.execute("SELECT COALESCE(SUM(token_count), 0) FROM chunks").fetchone()[0],
                "claims": db.execute("SELECT COUNT(*) FROM nodes WHERE kind = 'claim' AND state != 'tombstoned'").fetchone()[0]}
    finally:
        db.close()


def knowledge_dump() -> str:
    parts = []
    for path in sorted(FIXTURE.rglob("*.md")):
        if ".omni" in path.parts or "global" in path.parts:
            parts.append(f"## {path.relative_to(FIXTURE).as_posix()}\n\n{path.read_text(encoding='utf-8')}")
    for entry in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8")):
        parts.append(f"- {entry['statement']}")
    return "\n\n".join(parts)


def learn(home: Path, workspace: Path, draft: dict[str, Any], session: str) -> dict[str, Any]:
    arguments = {"draft": draft, "workspace_path": str(workspace), "session_id": session}
    proposal = omni(home, "tool", "omni_propose_knowledge", json.dumps(arguments))
    recommended = (proposal.get("recommended") or [{"op": "CREATE"}])[0]
    op = {"op": recommended.get("op", "CREATE")} | ({"target": recommended["target"]} if recommended.get("target") else {})
    if op["op"] not in {"CREATE", "ENHANCE", "MERGE", "SUPERSEDE", "NOOP"}:
        op = {"op": "CREATE"}
    commit_args = {"proposal_id": proposal["proposal_id"], "workspace_path": str(workspace), "session_id": session}
    try:
        omni(home, "tool", "omni_commit_knowledge", json.dumps(commit_args | {"ops": [op]}))
    except RuntimeError as error:
        if "choice_required" not in str(error):
            raise
        stale = stale_candidate(home, str(error))
        op = {"op": "SUPERSEDE", "target": stale} if stale else {"op": "REJECT"}
        omni(home, "tool", "omni_commit_knowledge", json.dumps(commit_args | {"ops": [op]}))
        return {"op": op["op"], "recommended": recommended.get("op"), "conflict_caught": True, "statement": draft["statement"],
                "conflict": str(error)[-400:]} | ({"superseded": stale} if stale else {})
    return {"op": op["op"], "recommended": recommended.get("op"), "statement": draft["statement"]}


def stale_candidate(home: Path, message: str) -> str:
    ids = sorted(set(re.findall(r"\b[0-9A-HJKMNP-TV-Z]{26}\b", message)))
    if not ids:
        return ""
    marks = ", ".join(f"'{i}'" for i in ids)
    rows = omni(home, "sql", f"SELECT id FROM nodes WHERE id IN ({marks}) AND state = 'stale'", "--env", "acme").get("rows", [])
    return str(rows[0][0]) if rows else ""


def learn_traps(home: Path, workspace: Path) -> None:
    for seed in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8")):
        if seed["label"].startswith("P"):
            draft = {k: seed[k] for k in ("statement", "subtype", "when", "do", "avoid", "why") if k in seed} | {"anchors": seed["anchors"]}
            learn_seed_commit(home, workspace, draft, seed["sessions"][0])


def learn_seed_commit(home: Path, workspace: Path, draft: dict[str, Any], session: str) -> None:
    proposal = omni(home, "tool", "omni_propose_knowledge", json.dumps({"draft": draft, "workspace_path": str(workspace), "session_id": session}))
    omni(home, "tool", "omni_commit_knowledge", json.dumps({"proposal_id": proposal["proposal_id"], "workspace_path": str(workspace),
                                                           "session_id": session, "ops": [{"op": "CREATE"}]}))


def omni_environment(target: Path, workspace: Path, open_repos: list[str]) -> tuple[Path, dict[str, Any]]:
    home = target / "omni-home"
    shutil.copytree(FIXTURE / "global", home / "global" / "sources")
    (home / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    repos = []
    for name in REPOS:
        if name not in open_repos:
            shutil.copytree(FIXTURE / name, target / "closed" / name)
        repos.append(workspace / name if name in open_repos else target / "closed" / name)
    extraction: dict[str, Any] = measured_add(home, repos, "acme")
    started = time.perf_counter()
    learn_traps(home, workspace / open_repos[0])
    extraction["learning_wall_seconds"] = round(time.perf_counter() - started, 2)
    extraction |= graph_stats(home, "acme") | {"extraction_llm_tokens": 0, "extraction_cost_usd": 0.0,
                                                "extraction_note": "omni add is deterministic (tree-sitter, local ONNX embeddings); P5 learned through the write path without an LLM"}
    return home, extraction


def prepare(task: Path, condition: str, target: Path) -> tuple[Path, Path | None, dict[str, Any], str]:
    spec = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))
    workspace = target / "workspace"
    for name in spec["conditions"][condition]:
        shutil.copytree(FIXTURE / name, workspace / name)
    instruction = spec.get("instructions", {}).get(condition)
    servers: dict[str, object] = {}
    home, text = None, ""
    extraction: dict[str, Any] = {}
    if instruction == "rules-and-knowledge":
        text = knowledge_dump()
    if instruction == "omni":
        text = OMNI_INSTRUCTION
        home, extraction = omni_environment(target, workspace, spec["conditions"][condition])
        servers["omni"] = {"command": sys.executable, "args": ["-m", "omni.cli", "mcp"], "env": {"OMNI_HOME": str(home)}}
    if text:
        (workspace / "CLAUDE.md").write_text(text, encoding="utf-8")
    (target / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return workspace, home, extraction, text


def agent(workspace: Path, target: Path, prompt: str, model: str, budget: float, resume: str = "") -> dict[str, Any]:
    started = time.perf_counter()
    command = [shutil.which("claude") or "claude", "-p", prompt, *(["--resume", resume] if resume else []), "--output-format", "stream-json", "--verbose",
               "--dangerously-skip-permissions", "--strict-mcp-config", "--mcp-config", str(target / "mcp.json"),
               "--setting-sources", "project,local", "--max-budget-usd", f"{budget:.2f}"] + (["--model", model] if model else [])
    try:
        done = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=AGENT_TIMEOUT, encoding="utf-8", errors="replace")
        result = summary(done.stdout) | {"exit_code": done.returncode, "stderr_tail": done.stderr[-1000:]}
    except subprocess.TimeoutExpired as error:
        out = error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        result = summary(out) | {"timed_out": True}
    return result | {"seconds": round(time.perf_counter() - started, 1)}


def final_diff(workspace: Path) -> str:
    parts = []
    closed = workspace.parent / "closed"
    for repo in sorted(p for p in [*workspace.iterdir(), *(closed.iterdir() if closed.is_dir() else [])] if p.is_dir()):
        done = subprocess.run(["git", "diff", "--no-index", "--stat", "--patch", "--", str(FIXTURE / repo.name), str(repo)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=DIFF_TIMEOUT)
        parts.append(done.stdout)
    return "".join(parts)[:60_000]


def python_suite(full: Path, name: str) -> bool:
    paths = os.pathsep.join(str(full / n) for n in ("acme-common", name))
    env = dict(os.environ, PYTHONPATH=paths, BILLING_CONFIG=str(full / "billing-worker" / "config" / "app.yml"))
    try:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(full / name / "tests")],
                              cwd=full / name, env=env, capture_output=True, text=True, timeout=SUITE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def answer_f1(task: Path, message: str) -> float | None:
    key = json.loads((task / "key.json").read_text(encoding="utf-8")) if (task / "key.json").exists() else {}
    if "answer" not in key:
        return None
    text = message.lower()
    found = sum(1 for a in key["answer"] if a.lower() in text)
    wrong = sum(1 for w in key.get("wrong", []) if w.lower() in text)
    precision = found / (found + wrong) if found + wrong else 0.0
    recall = found / len(key["answer"])
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def judge(task: Path, workspace: Path, message: str) -> dict[str, Any]:
    full = workspace.parent / "judge"
    shutil.copytree(FIXTURE, full)
    closed = workspace.parent / "closed"
    for repo in [*(closed.iterdir() if closed.is_dir() else []), *workspace.iterdir()]:
        if repo.is_dir():
            shutil.rmtree(full / repo.name, ignore_errors=True)
            shutil.copytree(repo, full / repo.name)
    env = dict(os.environ, ARENA_WORKSPACE=str(full), BILLING_CONFIG=str(full / "billing-worker" / "config" / "app.yml"))
    hidden = task / "hidden"
    result: dict[str, Any] = {"answer_f1": answer_f1(task, message), "hidden_passed": False, "hidden_log": ""}
    if hidden.is_dir():
        try:
            tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(hidden)], env=env,
                                   capture_output=True, text=True, timeout=SUITE_TIMEOUT)
            result |= {"hidden_passed": tests.returncode == 0, "hidden_log": tests.stdout[-4000:]}
        except subprocess.TimeoutExpired:
            result["hidden_log"] = "timeout"
    home = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))["home"]
    others = [n for n in REPOS if n != home and (full / n / "tests").is_dir() and any((full / n).rglob("*.py"))]
    result["broke_repos"] = [n for n in others if not python_suite(full, n)]
    key = task / "key.json"
    repos = json.loads(key.read_text(encoding="utf-8")).get("rule_repos") if key.exists() else None
    if repos:
        check = subprocess.run([sys.executable, str(hidden / "check_rules.py"), str(full), *repos], capture_output=True, text=True, timeout=SUITE_TIMEOUT)
        result["rule_violations"] = check.stdout.strip().splitlines()
    return result


def run_one(task: Path, condition: str, attempt: int, args: argparse.Namespace) -> dict[str, Any]:
    spec = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))
    prompt = (task / "prompt.md").read_text(encoding="utf-8")
    record: dict[str, Any] = {"task": task.name, "category": spec["category"], "condition": condition, "attempt": attempt,
                              "model": args.model or "cli-default", "dry_run": args.dry_run, "commit": args.commit,
                              "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(), "jobs": args.jobs,
                              "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        home = None
        try:
            workspace, home, extraction, instruction = prepare(task, condition, Path(temp))
            record |= extraction | {"instruction_tokens": estimate_tokens(instruction), "instruction_tokens_method": "utf-8 bytes / 4 (estimate)"}
            budget = max(0.05, min(PER_RUN_USD, args.max_cost_usd - spent_usd()))
            empty = {"final_message": "", "tokens": 0, "seconds": 0.0, "turn_context_tokens": []}
            outcome = empty if args.dry_run else agent(workspace, Path(temp), prompt, args.model, budget)
            if usage_limited(outcome):
                LIMITED.set()
                raise RuntimeError(f"usage limit: {str(outcome.get('final_message', ''))[:200]}")
            record |= outcome | {"tokens": outcome.get("total_tokens", 0), "diff": final_diff(workspace)}
            record |= judge(task, workspace, str(outcome.get("final_message", "")))
        except Exception as error:
            record |= {"infrastructure_failure": True, "error": f"{type(error).__name__}: {error}"[:2000]}
        finally:
            if home is not None:
                stop_omni(home)
    with LOCK, args.out.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    return record


def completed(out: Path) -> set[tuple[str, str, int]]:
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not record.get("infrastructure_failure") and not record.get("superseded"):
                done.add((record["task"], record["condition"], int(record["attempt"])))
    return done


def usage_limited(outcome: dict[str, Any]) -> bool:
    message = str(outcome.get("final_message", "")).lower()
    return bool(outcome.get("is_error")) and "limit" in message and ("hit your" in message or "usage" in message)


def stop_reason(args: argparse.Namespace, started: float) -> str:
    if LIMITED.is_set():
        return "the account usage limit was reached"
    if not args.dry_run and spent_usd() >= args.max_cost_usd:
        return f"cost cap reached ({spent_usd():.2f} >= {args.max_cost_usd})"
    if (time.time() - started) / 60 >= args.max_minutes:
        return f"time cap reached ({args.max_minutes} min)"
    return ""


def pending(args: argparse.Namespace) -> list[tuple[Path, str, int]]:
    wanted, done = set(filter(None, args.tasks.split(","))), completed(args.out)
    jobs = []
    for attempt in range(1, args.attempts + 1):
        for task in sorted(t for t in TASKS.iterdir() if (t / "workspace.toml").exists()):
            for condition in args.conditions.split(","):
                if (not wanted or task.name in wanted) and (task.name, condition, attempt) not in done:
                    jobs.append((task, condition, attempt))
    return jobs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conditions", default="C0,C2,C3")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--tasks", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--dry-run", action="store_true", help="skip the agent: check the harness and hidden checks on the untouched fixture")
    parser.add_argument("--out", type=Path, default=ROOT / "arena" / "results.jsonl")
    parser.add_argument("--max-cost-usd", type=float, default=25.0, help="stop when the summed cost of all arena/*.jsonl runs reaches this")
    parser.add_argument("--max-minutes", type=float, default=480.0)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    args.commit, started = commit(), time.time()
    jobs = pending(args)
    print(f"{len(jobs)} runs pending; spent so far ${spent_usd():.2f}", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        running: set[Future[dict[str, Any]]] = set()
        for job in jobs:
            while len(running) >= args.jobs:
                _, running = wait(running, return_when=FIRST_COMPLETED)
            reason = stop_reason(args, started)
            if reason:
                print(f"stopping: {reason}", flush=True)
                break
            running.add(pool.submit(run_one, *job, args))
            print(f"started {job[0].name} {job[1]} #{job[2]}", flush=True)
        wait(running)
    print(f"done; spent ${spent_usd():.2f}", flush=True)


if __name__ == "__main__":
    main()
