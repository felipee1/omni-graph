import json
import os
import re
import subprocess
import sys
from pathlib import Path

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


def test_UC42_cli_standing_skill_names_only_real_subcommands() -> None:
    from omni.cli import QUERIES

    text = (Path(__file__).resolve().parents[2] / "src" / "omni" / "skills" / "omni-cli-standing.md").read_text(encoding="utf-8")
    used = {word.split()[1] for word in text.split("`") if word.startswith("omni ")}
    assert used and used <= set(QUERIES)
