import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from omni.envs import ToolError, normal_root
from omni.tools import dispatch
from tests.conftest import KEYS, Env

SYMBOL = KEYS["UC15"]["symbol"]


def exported(env: Env, out: Path) -> Path:
    env.tool("omni_brief", query="how is an order created")
    env.cli("export", "--env", "acme", "--out", str(out))
    return out


def newcomer(base: Path, source: Env, repos: list[str]) -> Env:
    home = base / "home"
    home.mkdir(parents=True)
    shutil.copy(source.home / "config.toml", home / "config.toml")
    shutil.copytree(source.home / "global", home / "global")
    for name in repos:
        shutil.copytree(source.repo(name), base / "elsewhere" / name)
    return Env(base)


def test_UC33_an_export_keeps_the_graph_and_drops_personal_logs(acme_copy: Env, tmp_path: Path) -> None:
    out = exported(acme_copy, tmp_path / "acme.omni.db")
    assert acme_copy.sql("SELECT COUNT(*) FROM retrievals")[0][0] > 0
    copy = sqlite3.connect(out)
    for table in ("retrievals", "retrieval_items", "jobs"):
        assert copy.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    for query in ("SELECT COUNT(*) FROM nodes", "SELECT COUNT(*) FROM chunk_vectors", "SELECT COUNT(*) FROM edges",
                  "SELECT COUNT(*) FROM nodes WHERE kind = 'contract'", "SELECT COUNT(*) FROM nodes WHERE kind = 'claim'"):
        assert copy.execute(query).fetchone()[0] == acme_copy.sql(query)[0][0] > 0, query
    info = dict(copy.execute("SELECT key, value FROM export_info").fetchall())
    assert info["export_profile"] == acme_copy.service.profile and info["export_model_id"] == acme_copy.service.model_id


def test_UC33_an_import_at_new_paths_answers_and_syncs_without_reindexing(acme_copy: Env, tmp_path: Path) -> None:
    out = exported(acme_copy, tmp_path / "acme.omni.db")
    names = [r[0] for r in acme_copy.sql("SELECT name FROM projects ORDER BY name")]
    team = newcomer(tmp_path / "team", acme_copy, names)
    repos = tmp_path / "team" / "elsewhere"
    result = team.cli("import", str(out), "--env", "acme", "--repos-root", str(repos))
    assert result["projects_remapped"] == names and result["projects_uncloned"] == [] and result["doctor_findings"] == 0
    registry = json.loads((team.home / "registry.json").read_text(encoding="utf-8"))
    assert sorted(e["name"] for e in registry.values()) == names and all(Path(e["path"]).parent == repos.resolve() for e in registry.values())
    assert all(r[0].startswith(normal_root(repos)) for r in team.sql("SELECT root_path FROM projects"))
    workspace = str(repos / "orders-api")
    assert dispatch(team.service, "omni_brief", {"query": "how is an order created", "workspace_path": workspace})["items"]
    assert "def create_order" in dispatch(team.service, "omni_read_symbol", {"id": SYMBOL, "workspace_path": workspace})["code"]
    synced = team.cli("sync", "--env", "acme")
    assert synced["envs"]["acme"]["changed"] == 0 and synced["seconds"] < 2
    team.service.close()


def test_UC33_an_uncloned_project_still_answers_briefs_and_reads_fail_cleanly(acme_copy: Env, tmp_path: Path) -> None:
    out = exported(acme_copy, tmp_path / "acme.omni.db")
    team = newcomer(tmp_path / "team", acme_copy, ["orders-api"])
    result = team.cli("import", str(out), "--env", "acme", "--repos-root", str(tmp_path / "team" / "elsewhere"))
    assert result["projects_remapped"] == ["orders-api"] and "billing-worker" in result["projects_uncloned"]
    workspace = str(tmp_path / "team" / "elsewhere" / "orders-api")
    brief = dispatch(team.service, "omni_brief", {"query": "billing worker invoice for a created order", "workspace_path": workspace})
    assert any(str(i["key"]).startswith("billing-worker:") for i in brief["items"])
    with pytest.raises(ToolError) as error:
        dispatch(team.service, "omni_read_symbol", {"id": "billing-worker:worker/handlers.py#handle_order_created", "workspace_path": workspace})
    assert error.value.code == "not_found"
    team.service.close()
