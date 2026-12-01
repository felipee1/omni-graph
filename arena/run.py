import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(os.environ.get("ARENA_ROOT", Path(__file__).resolve().parent.parent))
FIXTURE = ROOT / "fixtures" / "acme"
TASKS = ROOT / "arena" / "tasks"
REPOS = sorted(p.name for p in FIXTURE.iterdir() if p.is_dir() and p.name not in {"global", "team"})
MODELS = Path(os.environ.get("OMNI_MODELS", Path.home() / ".omni-graph" / "models"))
LIMIT_SECONDS = 15 * 60
OMNI_INSTRUCTION = (
    "Before each task call omni_brief with workspace_path and an intent. Follow returned rules. "
    "Fetch skills with omni_get only when they apply. Report outcomes with omni_feedback.\n"
)


def knowledge_dump() -> str:
    parts = []
    for path in sorted(FIXTURE.rglob("*.md")):
        if ".omni" in path.parts or "global" in path.parts:
            parts.append(f"## {path.relative_to(FIXTURE).as_posix()}\n\n{path.read_text(encoding='utf-8')}")
    for entry in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8")):
        parts.append(f"- {entry['statement']}")
    return "\n\n".join(parts)


def omni(home: Path, *args: str) -> dict:
    environment = dict(os.environ, OMNI_HOME=str(home))
    done = subprocess.run([sys.executable, "-m", "omni.cli", *args], capture_output=True, text=True, env=environment, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError(f"omni {args[0]} failed: {done.stdout[-2000:]} {done.stderr[-2000:]}")
    return json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}


def learn_traps(home: Path, workspace: Path) -> None:
    for seed in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8")):
        if not seed["label"].startswith("P"):
            continue
        draft = {k: seed[k] for k in ("statement", "subtype", "when", "do", "avoid", "why") if k in seed} | {"anchors": seed["anchors"]}
        session = seed["sessions"][0]
        arguments = {"draft": draft, "workspace_path": str(workspace), "session_id": session}
        proposal = omni(home, "tool", "omni_propose_knowledge", json.dumps(arguments))
        omni(home, "tool", "omni_commit_knowledge", json.dumps({"proposal_id": proposal["proposal_id"], "workspace_path": str(workspace),
                                                               "session_id": session, "ops": [{"op": "CREATE"}]}))


def omni_environment(target: Path, workspace: Path) -> Path:
    home = target / "omni-home"
    shutil.copytree(FIXTURE / "global", home / "global" / "sources")
    (home / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    repos = []
    for name in REPOS:
        if not (workspace / name).exists():
            shutil.copytree(FIXTURE / name, target / "closed" / name)
        repos.append(workspace / name if (workspace / name).exists() else target / "closed" / name)
    omni(home, "add", *map(str, repos), "--env", "acme")
    learn_traps(home, next(r for r in repos if r.parent == workspace))
    return home


def prepare(task: Path, condition: str, target: Path) -> tuple[Path, Path | None]:
    spec = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))
    workspace = target / "workspace"
    for name in spec["conditions"][condition]:
        shutil.copytree(FIXTURE / name, workspace / name)
    instruction = spec.get("instructions", {}).get(condition)
    servers: dict[str, object] = {}
    home = None
    if instruction == "rules-and-knowledge":
        (workspace / "CLAUDE.md").write_text(knowledge_dump(), encoding="utf-8")
    if instruction == "omni":
        (workspace / "CLAUDE.md").write_text(OMNI_INSTRUCTION, encoding="utf-8")
        home = omni_environment(target, workspace)
        servers["omni"] = {"command": sys.executable, "args": ["-m", "omni.cli", "mcp"], "env": {"OMNI_HOME": str(home)}}
    (target / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return workspace, home


def parse_stream(stdout: str) -> dict[str, object]:
    tools: Counter[str] = Counter()
    final: dict[str, object] = {}
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            content = event.get("message", {}).get("content", [])
            tools.update(item.get("name", "?") for item in content if isinstance(item, dict) and item.get("type") == "tool_use")
        if event.get("type") == "result":
            final = event
    usage = final.get("usage", {}) if isinstance(final.get("usage"), dict) else {}
    tokens = sum(int(usage.get(k, 0) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return {"final_message": final.get("result", ""), "tokens": tokens, "usage": usage, "turns": final.get("num_turns"),
            "cost_usd": final.get("total_cost_usd"), "tool_calls": dict(tools), "is_error": final.get("is_error", not final)}


def agent(workspace: Path, target: Path, prompt: str, model: str) -> dict[str, object]:
    started = time.perf_counter()
    command = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
               "--strict-mcp-config", "--mcp-config", str(target / "mcp.json")] + (["--model", model] if model else [])
    try:
        done = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=LIMIT_SECONDS, encoding="utf-8")
        result = parse_stream(done.stdout) | {"exit_code": done.returncode}
    except subprocess.TimeoutExpired as error:
        result = parse_stream(error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else "") | {"timed_out": True}
    return result | {"seconds": time.perf_counter() - started}


def final_diff(workspace: Path) -> str:
    parts = []
    for repo in sorted(p for p in workspace.iterdir() if p.is_dir()):
        done = subprocess.run(["git", "diff", "--no-index", "--", str(FIXTURE / repo.name), str(repo)], capture_output=True, text=True, encoding="utf-8")
        parts.append(done.stdout)
    return "".join(parts)[:60_000]


def python_suite(full: Path, name: str) -> bool:
    paths = os.pathsep.join(str(full / n) for n in ("acme-common", name))
    env = dict(os.environ, PYTHONPATH=paths, BILLING_CONFIG=str(full / "billing-worker" / "config" / "app.yml"))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(full / name / "tests")],
                          cwd=full / name, env=env, capture_output=True, text=True)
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


def judge(task: Path, workspace: Path, message: str) -> dict[str, object]:
    full = workspace.parent / "judge"
    shutil.copytree(FIXTURE, full)
    for repo in workspace.iterdir():
        if repo.is_dir():
            shutil.rmtree(full / repo.name, ignore_errors=True)
            shutil.copytree(repo, full / repo.name)
    env = dict(os.environ, ARENA_WORKSPACE=str(full))
    hidden = task / "hidden"
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(hidden)], env=env, capture_output=True, text=True)
    home = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))["home"]
    others = [n for n in REPOS if n != home and (full / n / "tests").is_dir() and any((full / n).rglob("*.py"))]
    result: dict[str, object] = {"hidden_passed": tests.returncode == 0, "hidden_log": tests.stdout[-4000:],
                                 "broke_repos": [n for n in others if not python_suite(full, n)], "answer_f1": answer_f1(task, message)}
    key = task / "key.json"
    repos = json.loads(key.read_text(encoding="utf-8")).get("rule_repos") if key.exists() else None
    if repos:
        check = subprocess.run([sys.executable, str(hidden / "check_rules.py"), str(full), *repos], capture_output=True, text=True)
        result["rule_violations"] = check.stdout.strip().splitlines()
    return result


def run_one(task: Path, condition: str, attempt: int, args: argparse.Namespace) -> None:
    spec = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        workspace, home = prepare(task, condition, Path(temp))
        record: dict[str, object] = {"task": task.name, "category": spec["category"], "condition": condition, "attempt": attempt,
                                     "model": args.model, "dry_run": args.dry_run}
        try:
            outcome = {"final_message": "", "tokens": 0, "seconds": 0.0} if args.dry_run else agent(workspace, Path(temp), (task / "prompt.md").read_text(encoding="utf-8"), args.model)
            record |= outcome | {"diff": final_diff(workspace)}
            record |= judge(task, workspace, str(outcome.get("final_message", "")))
        finally:
            if home is not None:
                subprocess.run([sys.executable, "-m", "omni.cli", "stop"], env=dict(os.environ, OMNI_HOME=str(home)), capture_output=True)
    with args.out.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conditions", default="C0,C1,C2,C3")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--tasks", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--dry-run", action="store_true", help="skip the agent: check the harness and hidden checks on the untouched fixture")
    parser.add_argument("--out", type=Path, default=ROOT / "arena" / "results.jsonl")
    args = parser.parse_args()
    wanted = set(filter(None, args.tasks.split(",")))
    for task in sorted(t for t in TASKS.iterdir() if (t / "workspace.toml").exists()):
        if wanted and task.name not in wanted:
            continue
        for condition in args.conditions.split(","):
            for attempt in range(1, args.attempts + 1):
                run_one(task, condition, attempt, args)


if __name__ == "__main__":
    main()
