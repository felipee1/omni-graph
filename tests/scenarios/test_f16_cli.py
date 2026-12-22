import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.conftest import Env


def omni(env: Env, cwd: Path, *args: str) -> str:
    done = subprocess.run([sys.executable, "-m", "omni.cli", *args], capture_output=True, text=True, encoding="utf-8", cwd=cwd,
                          env=dict(os.environ, OMNI_HOME=str(env.home)))
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return done.stdout


def daemon_pid(env: Env) -> int:
    return int(json.loads((env.home / "daemon.json").read_text(encoding="utf-8"))["pid"])


def test_UC42_query_commands_answer_from_the_warm_daemon_with_the_mcp_text(acme_copy: Env) -> None:
    repo = acme_copy.repo()
    try:
        brief = omni(acme_copy, repo, "brief", "round cents for an order total", "--intent", "edit")
        pid = daemon_pid(acme_copy)
        assert brief.lstrip().startswith("#") and "round_cents" in brief and '"items"' not in brief
        hits = json.loads(omni(acme_copy, repo, "search", "round_cents", "--limit", "3", "--json"))["result"]
        symbol = next(h["id"] for h in hits["items"] if h["key"].endswith("#round_cents"))
        assert len(hits["items"]) <= 3
        read = omni(acme_copy, repo, "read", symbol)
        assert re.search(r":L\d+-L\d+$", read.splitlines()[0]) and "def round_cents" in read
        impact = json.loads(omni(acme_copy, repo, "impact", symbol, "--depth", "1"))["result"]
        assert {"known", "coverage"} <= impact.keys()
        assert json.loads(omni(acme_copy, repo, "get", symbol))["result"]["id"] == symbol
        caller = next(iter(impact["known"].values()))[0]["id"]
        assert json.loads(omni(acme_copy, repo, "trace", caller, symbol))["result"]["paths"]
        elsewhere = omni(acme_copy, acme_copy.base, "brief", "round cents", "--workspace", str(repo))
        assert "round_cents" in elsewhere and daemon_pid(acme_copy) == pid
    finally:
        acme_copy.cli("stop", check=False)


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "src" / "omni" / "skills" / "omnigraph" / "SKILL.md"


def setup(cwd: Path, *args: str) -> dict[str, Any]:
    done = subprocess.run([sys.executable, "-m", "omni.cli", "setup", *args], capture_output=True, text=True, encoding="utf-8",
                          cwd=cwd, check=True)
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def test_UC42_official_skill_names_only_real_subcommands_and_ships_in_the_repo() -> None:
    from omni.cli import QUERIES

    text = SKILL.read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert text.startswith("---\n") and "\nname: omnigraph\n" in front and "\ndescription: " in front
    used = {word.split()[1] for word in text.split("`") if word.startswith("omni ")}
    assert used and used <= set(QUERIES) | {"sync"}
    for copy in (".claude", "plugins/omnigraph"):
        assert (ROOT / copy / "skills" / "omnigraph" / "SKILL.md").read_text(encoding="utf-8") == text


def test_UC42_setup_installs_the_skill_for_every_agent_without_mcp(tmp_path: Path) -> None:
    result = setup(tmp_path, "--agent", "all", "--path", str(tmp_path))
    assert result["scope"] == "project" and result["mcp_enabled"] is False and "mcp" not in result
    for folder in (".claude", ".agents", ".cursor"):
        assert (tmp_path / folder / "skills" / "omnigraph" / "SKILL.md").read_text(encoding="utf-8") == SKILL.read_text(encoding="utf-8")
    assert not (tmp_path / ".mcp.json").exists() and not (tmp_path / ".cursor" / "mcp.json").exists()
    edited = tmp_path / ".claude" / "skills" / "omnigraph" / "SKILL.md"
    edited.write_text("mine", encoding="utf-8")
    assert setup(tmp_path, "--path", str(tmp_path))["skills"][0]["status"].startswith("kept")
    assert edited.read_text(encoding="utf-8") == "mine"


def test_UC42_setup_mcp_merges_the_server_and_keeps_existing_ones(tmp_path: Path) -> None:
    config = tmp_path / ".cursor" / "mcp.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "other"}}}), encoding="utf-8")
    result = setup(tmp_path, "--agent", "cursor", "--scope", "project", "--path", str(tmp_path), "--mcp")
    assert result["mcp_enabled"] is True and result["mcp"][0]["status"] == "merged"
    servers = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    assert servers == {"other": {"command": "other"}, "omni": {"command": "omni", "args": ["mcp"]}}


def test_UC42_cli_queries_never_import_mcp_and_omni_mcp_explains_the_optional_extra(tmp_path: Path) -> None:
    probe = "import sys, omni.cli, omni.client, omni.setup; print('mcp' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout.strip() == "False"
    (tmp_path / "mcp.py").write_text("raise ImportError('not installed')", encoding="utf-8")
    done = subprocess.run([sys.executable, "-m", "omni.cli", "mcp"], capture_output=True, text=True, cwd=tmp_path,
                          env=dict(os.environ, PYTHONPATH=str(tmp_path), OMNI_HOME=str(tmp_path / "home")))
    assert done.returncode == 1 and "Traceback" not in done.stderr
    assert done.stderr.strip() == 'MCP support is optional and disabled by default. Install it with: uv tool install "omni-graph[mcp]"'
