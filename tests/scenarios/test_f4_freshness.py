import shutil

import pytest

from omni.envs import ToolError
from omni.tools import dispatch
from tests.conftest import KEYS, Env


def test_UC15_edited_body_is_served_with_the_same_id(acme_copy: Env) -> None:
    key = KEYS["UC15"]
    before = acme_copy.tool("omni_get", id=key["symbol"])
    acme_copy.edit(key["path"], key["old"], key["new"])
    report = acme_copy.cli("sync", "--env", "acme")
    assert report["seconds"] <= key["sync_seconds_max"]
    code = acme_copy.tool("omni_read_symbol", id=key["symbol"])
    assert key["marker"] in code["code"]
    assert code["drift"] is False
    after = acme_copy.tool("omni_get", id=key["symbol"])
    assert after["id"] == before["id"]
    assert key["marker"] in after["body"] or after["revision"]["version"] > before["revision"]["version"]


def test_UC15_a_repository_added_again_at_a_new_path_serves_code_from_there(acme_copy: Env) -> None:
    key = KEYS["UC15"]
    old, new = acme_copy.base / "repos" / "orders-api", acme_copy.base / "moved" / "orders-api"
    shutil.copytree(old, new)
    acme_copy.cli("add", str(new), "--env", "acme")
    shutil.rmtree(old)
    arguments = {"workspace_path": str(new), "id": key["symbol"]}
    assert "def create_order" in dispatch(acme_copy.service, "omni_read_symbol", arguments)["code"]
    (new / key["path"].split("/", 1)[1]).unlink()
    with pytest.raises(ToolError) as error:
        dispatch(acme_copy.service, "omni_read_symbol", arguments)
    assert error.value.code == "not_found"


def test_UC16_deleted_file_disappears_from_every_tool(acme_copy: Env) -> None:
    key = KEYS["UC16"]
    ids = [acme_copy.tool("omni_get", workspace="storefront", id=symbol)["id"] for symbol in key["symbols"]]
    (acme_copy.base / "repos" / key["path"]).unlink()
    acme_copy.cli("sync", "--env", "acme")
    for symbol in key["symbols"]:
        with pytest.raises(ToolError) as error:
            acme_copy.tool("omni_get", workspace="storefront", id=symbol)
        assert error.value.code == "not_found"
    marks = ",".join("?" * len(ids))
    assert not acme_copy.sql(f"SELECT 1 FROM edges WHERE src IN ({marks}) OR dst IN ({marks})", *ids, *ids)
    assert not acme_copy.sql("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH 'renderOrderTotal'")


def test_UC17_renamed_file_keeps_node_ids(acme_copy: Env) -> None:
    key = KEYS["UC17"]
    before = {name: acme_copy.tool("omni_get", id=f"{key['old_path'].split('/', 1)[1]}#{name}")["id"] for name in key["symbols"]}
    (acme_copy.base / "repos" / key["old_path"]).rename(acme_copy.base / "repos" / key["new_path"])
    acme_copy.cli("sync", "--env", "acme")
    project, new_path = key["new_path"].split("/", 1)
    for name, node_id in before.items():
        after = acme_copy.tool("omni_get", id=f"{project}:{new_path}#{name}")
        assert after["id"] == node_id
        assert after["location"]["path"] == key["new_path"]


def test_UC20_second_sync_writes_nothing(acme_copy: Env) -> None:
    acme_copy.cli("sync", "--env", "acme")
    first = acme_copy.checkpoint_hash()
    report = acme_copy.cli("sync", "--env", "acme")
    assert report["envs"]["acme"]["changed"] == 0
    assert acme_copy.checkpoint_hash() == first


def test_UC18_reformatting_the_anchor_keeps_the_claim_active(acme_copy: Env) -> None:
    key = KEYS["UC18"]
    claim = acme_copy.learn(key["claim"], key["anchor"])
    acme_copy.edit(key["path"], key["old"], key["new"])
    acme_copy.cli("sync", "--env", "acme")
    assert acme_copy.tool("omni_get", id=claim)["state"] in {"proposed", "active"}


def test_UC19_logic_change_marks_anchored_claim_stale(acme_copy: Env) -> None:
    key = KEYS["UC19"]
    claim = acme_copy.learn(key["claim"], key["anchor"])
    acme_copy.edit(key["path"], key["old"], key["new"])
    acme_copy.cli("sync", "--env", "acme")
    assert acme_copy.tool("omni_get", id=claim)["state"] == "stale"
    queue = acme_copy.tool("omni_review_queue", kind="stale")["items"]
    assert any(item["claim"] == claim and item["reason"] for item in queue)
