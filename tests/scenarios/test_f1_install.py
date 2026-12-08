import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import jsonschema
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.conftest import FIXTURE, KEYS, MODELS, REPOS, ROOT, Env

CALL = re.compile(r"^(omni_\w+) (\{.*\})$")


def skill_calls() -> list[tuple[str, dict[str, Any]]]:
    calls = []
    for path in sorted((ROOT / "src" / "omni" / "skills").glob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = CALL.match(line.strip())
            if match:
                calls.append((match.group(1), json.loads(match.group(2))))
    return calls


async def through_mcp(env: Env) -> tuple[list[Any], str]:
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "omni.cli", "mcp"], env={**os.environ, "OMNI_HOME": str(env.home)})
    async with stdio_client(parameters) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        result = await session.call_tool("omni_search", {"query": "round_cents", "workspace_path": str(env.repo("orders-api"))})
        text = result.content[0].text
        return tools, text


def uvx(wheel: Path, home: Path, *args: str) -> dict[str, Any]:
    environment = dict(os.environ, OMNI_HOME=str(home))
    done = subprocess.run(["uvx", "--from", str(wheel), *args], capture_output=True, text=True, env=environment, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-2000:]
    return dict(json.loads(done.stdout))


def test_UC01_uvx_install_indexes_acme_within_budget_and_doctor_is_clean(tmp_path: Path) -> None:
    built = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path / "dist"), str(ROOT)], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr[-2000:]
    wheel = next((tmp_path / "dist").glob("omni_graph-*.whl"))
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text(f'models_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    assert uvx(wheel, home, "omni-graph", "init")["profile"] == "en"
    for name in REPOS:
        shutil.copytree(FIXTURE / name, tmp_path / "repos" / name)
    started = time.perf_counter()
    uvx(wheel, home, "omni", "add", *[str(tmp_path / "repos" / name) for name in REPOS], "--env", "acme")
    assert time.perf_counter() - started <= 60
    assert uvx(wheel, home, "omni", "doctor", "--env", "acme")["findings"] == []


def test_UC01_nightly_mutation_stats_become_the_c2_score(tmp_path: Path) -> None:
    stats, results = tmp_path / "stats.json", tmp_path / "results.json"
    stats.write_text(json.dumps({"killed": 70, "timeout": 5, "survived": 20, "no_tests": 5, "skipped": 3}), encoding="utf-8")
    results.write_text(json.dumps({"suites": {"retrieval": {"metrics": {"ndcg@10": 0.7}}}}), encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "mutation_score.py"), str(stats), str(results)], check=True, capture_output=True)
    suites = json.loads(results.read_text(encoding="utf-8"))["suites"]
    assert suites["mutation"]["metrics"] == {"score": 0.75, "mutants": 100}
    assert suites["retrieval"]["metrics"] == {"ndcg@10": 0.7}
    shard = tmp_path / "shard.json"
    shard.write_text(json.dumps({"killed": 10, "survived": 0, "timeout": 0, "no_tests": 0, "check_was_interrupted_by_user": False}), encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "mutation_score.py"), str(stats), str(shard), str(results)], check=True, capture_output=True)
    assert json.loads(results.read_text(encoding="utf-8"))["suites"]["mutation"]["metrics"] == {"score": 85 / 110, "mutants": 110}


def test_UC02_mcp_lists_every_tool_and_skill_calls_validate(acme_copy: Env) -> None:
    try:
        tools, answer = asyncio.run(through_mcp(acme_copy))
    finally:
        acme_copy.cli("stop", check=False)
    names = [t.name for t in tools]
    assert sorted(names) == sorted(KEYS["UC02"]["tools"])
    assert len(names) == KEYS["UC02"]["tool_count"]
    schemas = {t.name: t.input_schema for t in tools}
    calls = skill_calls()
    assert {name for name, _ in calls} >= {"omni_brief", "omni_get", "omni_feedback", "omni_review_queue"}
    for name, arguments in calls:
        jsonschema.validate(arguments, schemas[name])
    tools_md = acme_copy.cli_text("tools", "--markdown")
    assert tools_md.strip() == (ROOT / "TOOLS.md").read_text(encoding="utf-8").strip()
    assert "acme_common/money.py#round_cents" in answer
