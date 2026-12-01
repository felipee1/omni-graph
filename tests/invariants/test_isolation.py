import asyncio

import pytest

from omni.envs import ToolError
from tests.conftest import Env, add_team, learn_seed_in
from tests.invariants.test_knowledge import mcp_call

QUERY = "can GET /v1/orders/{order_id} return old orders"
WRITES = ["DELETE FROM nodes", "/**/DELETE FROM nodes", "UPDATE nodes SET title = 'x'", "INSERT INTO meta VALUES ('k', 1)",
          "DROP TABLE nodes", "CREATE TABLE t (x)", "ATTACH DATABASE 'other.db' AS other", "PRAGMA user_version = 7",
          "PRAGMA journal_mode = DELETE", "SELECT 1; DELETE FROM nodes", "VACUUM"]


def two_environments(env: Env) -> tuple[str, str, str]:
    team = add_team(env)
    return team, learn_seed_in(env, "orders-api", "P5", "s-acme"), learn_seed_in(env, team, "P8", "s-team")


def test_INV08_no_tool_returns_items_from_another_environment(acme_copy: Env) -> None:
    team, acme_claim, team_claim = two_environments(acme_copy)
    for workspace, other in (("orders-api", "team"), (team, "acme")):
        foreign = {r[0] for r in acme_copy.sql("SELECT id FROM nodes", env=other)}
        found = {i["id"] for i in acme_copy.call("omni_brief", workspace=workspace, query=QUERY)["items"]}
        found |= {i["id"] for i in acme_copy.call("omni_search", workspace=workspace, query=QUERY, limit=50)["items"]}
        found |= {i.get("id") for i in acme_copy.call("omni_review_queue", workspace=workspace, limit=50)["items"]}
        assert not found & foreign
    for workspace, claim in (("orders-api", team_claim), (team, acme_claim)):
        with pytest.raises(ToolError):
            acme_copy.call("omni_get", workspace=workspace, id=claim)
    assert acme_copy.cli("sql", f"SELECT COUNT(*) FROM nodes WHERE id IN ('{team_claim}')", "--env", "acme")["rows"] == [[0]]


def test_INV09_sessions_in_two_environments_share_one_daemon(acme_copy: Env) -> None:
    team, acme_claim, team_claim = two_environments(acme_copy)
    acme_copy.service.close()
    try:
        answers = {workspace: asyncio.run(mcp_call(acme_copy, "omni_search", {"query": QUERY, "limit": 50, "workspace_path": str(acme_copy.repo(workspace))}))
                   for workspace in ("orders-api", team)}
    finally:
        acme_copy.cli("stop", check=False)
    acme_found = {i["id"] for i in answers["orders-api"]["result"]["items"]}
    team_found = {i["id"] for i in answers[team]["result"]["items"]}
    assert acme_claim in acme_found and team_claim not in acme_found
    assert team_claim in team_found and acme_claim not in team_found


def test_INV10_omni_sql_refuses_every_write(acme_copy: Env) -> None:
    count = acme_copy.cli("sql", "SELECT COUNT(*) FROM nodes", "--env", "acme")["rows"][0][0]
    for query in WRITES:
        assert acme_copy.cli("sql", query, "--env", "acme", check=False)["error"] == "read_only_violation", query
    assert acme_copy.cli("sql", "SELECT COUNT(*) FROM nodes", "--env", "acme")["rows"][0][0] == count
    assert not (acme_copy.base / "other.db").exists()


def test_INV21_global_sources_reach_every_environment_and_promotion_keeps_one_copy(acme_copy: Env) -> None:
    add_team(acme_copy)
    skill = acme_copy.home / "global" / "sources" / "skills" / "release-service.md"
    nodes = {env: acme_copy.sql("SELECT id, current_rev FROM nodes WHERE canonical_key = 'skill:release-service'", env=env)[0] for env in ("acme", "team")}
    skill.write_text(skill.read_text(encoding="utf-8") + "\nTag the release after the deploy succeeds.\n", encoding="utf-8", newline="\n")
    acme_copy.cli("sync")
    for env, (node_id, revision) in nodes.items():
        assert acme_copy.sql("SELECT current_rev FROM nodes WHERE id = ?", node_id, env=env)[0][0] != revision
    skill.rename(skill.with_name("release-a-service.md"))
    acme_copy.cli("sync")
    for env, (node_id, _) in nodes.items():
        assert acme_copy.sql("SELECT state FROM nodes WHERE id = ?", node_id, env=env)[0][0] == "active"
    skill.with_name("release-a-service.md").unlink()
    acme_copy.cli("sync")
    for env, (node_id, _) in nodes.items():
        assert acme_copy.sql("SELECT state FROM nodes WHERE id = ?", node_id, env=env)[0][0] == "tombstoned"
    statement = "Partner invoices are always issued in the partner's own currency."
    claim = acme_copy.learn(statement, confirmed=True)
    acme_copy.cli("promote", claim, "--env", "acme")
    for env in ("acme", "team"):
        live = acme_copy.sql("SELECT n.id FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.kind = 'claim'"
                             " AND n.state IN ('active', 'proposed', 'stale') AND json_extract(r.fields, '$.slots.statement') = ?", statement, env=env)
        assert len(live) == 1
