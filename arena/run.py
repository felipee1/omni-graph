import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "acme"
TASKS = ROOT / "arena" / "tasks"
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


def prepare(task: Path, condition: str, target: Path) -> Path:
    spec = tomllib.loads((task / "workspace.toml").read_text(encoding="utf-8"))
    workspace = target / "workspace"
    for name in spec["conditions"][condition]:
        shutil.copytree(FIXTURE / name, workspace / name)
    instruction = spec.get("instructions", {}).get(condition)
    if instruction == "rules-and-knowledge":
        (workspace / "CLAUDE.md").write_text(knowledge_dump(), encoding="utf-8")
    if instruction == "omni":
        (workspace / "CLAUDE.md").write_text(OMNI_INSTRUCTION, encoding="utf-8")
        config = {"mcpServers": {"omni": {"command": "omni", "args": ["mcp"]}}}
        (workspace / ".mcp.json").write_text(json.dumps(config), encoding="utf-8")
    return workspace


def agent(workspace: Path, prompt: str) -> dict[str, object]:
    started = time.perf_counter()
    command = ["claude", "-p", prompt, "--output-format", "json", "--dangerously-skip-permissions"]
    try:
        done = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=LIMIT_SECONDS)
        output = json.loads(done.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        output = {"error": str(error)}
    return {"seconds": time.perf_counter() - started, "agent": output}


def judge(task: Path, workspace: Path) -> dict[str, object]:
    full = workspace.parent / "judge"
    shutil.copytree(FIXTURE, full)
    for repo in workspace.iterdir():
        if repo.is_dir():
            shutil.rmtree(full / repo.name, ignore_errors=True)
            shutil.copytree(repo, full / repo.name)
    env = dict(os.environ, ARENA_WORKSPACE=str(full))
    hidden = task / "hidden"
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", str(hidden)], env=env, capture_output=True, text=True)
    result: dict[str, object] = {"hidden_passed": tests.returncode == 0, "hidden_log": tests.stdout[-4000:]}
    key = task / "key.json"
    repos = json.loads(key.read_text(encoding="utf-8")).get("rule_repos") if key.exists() else None
    if repos:
        check = subprocess.run([sys.executable, str(hidden / "check_rules.py"), str(full), *repos], capture_output=True, text=True)
        result["rule_violations"] = check.stdout.strip().splitlines()
    return result


def run_one(task: Path, condition: str, attempt: int, out: Path) -> None:
    with tempfile.TemporaryDirectory() as temp:
        workspace = prepare(task, condition, Path(temp))
        record = {"task": task.name, "condition": condition, "attempt": attempt}
        record |= agent(workspace, (task / "prompt.md").read_text(encoding="utf-8"))
        record |= judge(task, workspace)
    with out.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conditions", default="C0,C1,C2,C3")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--tasks", default="")
    parser.add_argument("--out", type=Path, default=ROOT / "arena" / "results.jsonl")
    args = parser.parse_args()
    wanted = set(filter(None, args.tasks.split(",")))
    for task in sorted(TASKS.iterdir()):
        if wanted and task.name not in wanted:
            continue
        for condition in args.conditions.split(","):
            for attempt in range(1, args.attempts + 1):
                run_one(task, condition, attempt, args.out)


if __name__ == "__main__":
    main()
