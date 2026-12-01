import pytest

from omni.envs import ToolError
from tests.conftest import KEYS, Env, add_team, learn_seed_in


def ids_in(env: Env, name: str) -> set[str]:
    return {r[0] for r in env.sql("SELECT id FROM nodes", env=name)}


def test_UC33_environments_with_conflicting_claims_never_mix(acme_copy: Env) -> None:
    key = KEYS["UC33"]
    team = add_team(acme_copy)
    acme_claim = learn_seed_in(acme_copy, "orders-api", key["acme_claim"], "s-acme")
    team_claim = learn_seed_in(acme_copy, team, key["team_claim"], "s-team")
    acme_ids, team_ids = ids_in(acme_copy, "acme"), ids_in(acme_copy, "team")
    for workspace, own, other, claim in (("orders-api", acme_ids, team_ids, acme_claim), (team, team_ids, acme_ids, team_claim)):
        brief = acme_copy.tool("omni_brief", workspace=workspace, query=key["query"])
        search = acme_copy.call("omni_search", workspace=workspace, query=key["query"], limit=50)
        found = {i["id"] for i in brief["items"]} | {i["id"] for i in search["items"]}
        assert claim in found and found <= own and not found & other
    with pytest.raises(ToolError):
        acme_copy.call("omni_get", workspace="orders-api", id=team_claim)
    assert acme_copy.cli("sql", f"SELECT COUNT(*) FROM nodes WHERE id = '{team_claim}'", "--env", "acme")["rows"] == [[0]]
    assert acme_copy.cli("sql", f"SELECT COUNT(*) FROM nodes WHERE id = '{acme_claim}'", "--env", "team")["rows"] == [[0]]


def test_UC34_promoted_rule_is_one_file_and_appears_once_per_environment(acme_copy: Env) -> None:
    key = KEYS["UC34"]
    add_team(acme_copy)
    root = acme_copy.home / "global" / "sources"
    before = set(root.rglob("*.md"))
    result = acme_copy.cli("promote", key["rule"], "--env", "acme")
    created = set(root.rglob("*.md")) - before
    assert [str(p) for p in created] == [result["path"]]
    acme_copy.cli("sync")
    copy_key = "rule:global/" + created.pop().relative_to(root).as_posix()
    for env in key["environments"]:
        live = acme_copy.sql("SELECT canonical_key FROM nodes WHERE canonical_key IN (?, ?) AND state IN ('active', 'proposed', 'stale')",
                             key["rule"], copy_key, env=env)
        assert [r[0] for r in live] == [copy_key]
    assert acme_copy.sql("SELECT state FROM nodes WHERE canonical_key = ?", key["rule"], env="acme")[0][0] == "superseded"
