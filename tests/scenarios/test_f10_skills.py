from pathlib import Path

import pytest

from omni.envs import ToolError
from tests.conftest import Env

ROTATE = {"slug": "rotate-signing-keys", "summary": "Rotate the webhook signing keys without dropping deliveries.",
          "triggers": ["rotate the signing keys", "webhook key rotation"],
          "body": "## Steps\n\n1. Publish the new key next to the old one.\n2. Switch signing to the new key.\n3. Remove the old key a day later."}


def test_UC34_a_written_skill_is_live_in_brief_and_get_at_once(acme_copy: Env) -> None:
    result = acme_copy.tool("omni_write_skill", **ROTATE)
    assert result["status"] == "created"
    path = acme_copy.repo() / ".omni" / "skills" / "rotate-signing-keys.md"
    assert path.read_text(encoding="utf-8").startswith("---\nname: rotate-signing-keys\nsummary: Rotate the webhook")
    brief = acme_copy.tool("omni_brief", query="rotate the webhook signing keys", intent="edit")
    assert "skill:rotate-signing-keys" in {i["key"] for i in brief["items"] if i["kind"] == "skill"}
    assert "Remove the old key a day later" in acme_copy.tool("omni_get", id="skill:rotate-signing-keys")["playbook"]
    assert acme_copy.sql("SELECT value FROM meta WHERE key = 'pending_links'")[0][0] == 0
    assert acme_copy.cli("sync", "--env", "acme")["envs"]["acme"]["changed"] == 0


def test_UC34_a_near_duplicate_skill_is_refused_unless_allowed(acme_copy: Env) -> None:
    draft = {"slug": "quick-endpoint", "summary": "Checklist for adding a REST endpoint to a Python service.",
             "triggers": ["add an endpoint", "new REST route"], "body": "## Steps\n\n1. Add the route.\n2. Add a test."}
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_write_skill", **draft)
    assert error.value.code == "similar_skill"
    assert "skill:new-rest-endpoint" in {c["key"] for c in error.value.candidates}
    assert not (acme_copy.repo() / ".omni" / "skills" / "quick-endpoint.md").exists()
    assert acme_copy.tool("omni_write_skill", allow_similar=True, **draft)["status"] == "created"


def test_UC34_an_existing_skill_changes_only_with_overwrite(acme_copy: Env) -> None:
    acme_copy.call("omni_write_skill", **ROTATE)
    changed = {**ROTATE, "body": "## Steps\n\n1. Ask the platform team to rotate the keys."}
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_write_skill", **changed)
    assert error.value.code == "exists"
    result = acme_copy.call("omni_write_skill", overwrite=True, **changed)
    assert result["status"] == "updated"
    assert "Remove the old key a day later" in Path(result["previous"]).read_text(encoding="utf-8")
    playbook = acme_copy.tool("omni_get", id="skill:rotate-signing-keys")["playbook"]
    assert "Ask the platform team" in playbook and "Remove the old key" not in playbook
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_write_skill", workspace="billing-worker", overwrite=True, **changed)
    assert error.value.code == "exists"


def test_UC34_a_global_skill_lands_in_the_home_and_serves_every_project(acme_copy: Env) -> None:
    acme_copy.call("omni_write_skill", scope="global", **ROTATE)
    assert (acme_copy.home / "global" / "sources" / "skills" / "rotate-signing-keys.md").is_file()
    assert not (acme_copy.repo() / ".omni" / "skills" / "rotate-signing-keys.md").exists()
    got = acme_copy.tool("omni_get", workspace="billing-worker", id="skill:rotate-signing-keys")
    assert "Publish the new key" in got["playbook"]
    assert acme_copy.cli("sync", "--env", "acme")["envs"]["acme"]["changed"] == 0
