import time

from omni.autosync import drain_embeds, lazy_sync
from omni.doctor import run_doctor
from omni.envs import Service
from omni.retrieve import dense
from tests.conftest import Env

SKILL = "---\nname: purge-zebra-cache\nsummary: Purge the zebra cache after a price import.\ntriggers: [\"purge the zebra cache\"]\n---\n\n## Steps\n\n1. Run the purge job.\n"
CODE = "\n\ndef flush_zebra_queue(limit: int) -> int:\n    return limit\n"


def pending(env: Env) -> int:
    return int(env.sql("SELECT COUNT(*) FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_rid = c.rid)")[0][0])


def test_UC35_edits_are_found_lexically_at_once_and_embedded_in_the_background(acme_copy: Env) -> None:
    (acme_copy.repo() / ".omni" / "skills").mkdir(parents=True, exist_ok=True)
    (acme_copy.repo() / ".omni" / "skills" / "purge-zebra-cache.md").write_text(SKILL, encoding="utf-8")
    with (acme_copy.repo() / "app" / "orders.py").open("a", encoding="utf-8") as handle:
        handle.write(CODE)
    brief = acme_copy.tool("omni_brief", query="flush_zebra_queue", intent="edit")
    assert any(i["key"] and i["key"].endswith("#flush_zebra_queue") for i in brief["items"])
    found = acme_copy.tool("omni_search", query="purge the zebra cache")
    assert "skill:purge-zebra-cache" in {i["key"] for i in found["items"]}
    assert [r[0] for r in acme_copy.sql("SELECT state FROM jobs WHERE kind = 'embed'")] == ["open"]
    assert pending(acme_copy) > 0
    assert run_doctor(acme_copy.service, "acme") == []
    assert acme_copy.cli("doctor", "--env", "acme")["pending_embed"] > 0
    while drain_embeds(acme_copy.service, "acme"):
        pass
    assert [r[0] for r in acme_copy.sql("SELECT state FROM jobs WHERE kind = 'embed'")] == ["done"]
    assert pending(acme_copy) == 0
    assert acme_copy.sql("SELECT value FROM meta WHERE key = 'pending_links'")[0][0] == 0
    service, db = acme_copy.service, acme_copy.service.db("acme")
    symbol = acme_copy.sql("SELECT id FROM nodes WHERE canonical_key LIKE '%#flush_zebra_queue' AND state = 'active'")[0][0]
    hits = dense(db, service.vector_index("acme"), service.embedder, "flush the zebra queue")
    assert symbol in {node for _, node in hits}
    assert run_doctor(service, "acme") == []
    assert acme_copy.cli("sync", "--env", "acme")["envs"]["acme"]["changed"] == 0


def test_UC35_an_unchanged_workspace_writes_nothing_and_waits_for_the_interval(acme_copy: Env) -> None:
    config = acme_copy.home / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + "auto_sync_seconds = 1\n", encoding="utf-8")
    acme_copy.service.close()
    acme_copy.service = Service(acme_copy.home)
    workspace, db = str(acme_copy.repo()), acme_copy.service.db("acme")
    lazy_sync(acme_copy.service, "acme", workspace)
    before, epoch = db.total_changes, acme_copy.sql("SELECT value FROM meta WHERE key = 'vector_epoch'")[0][0]
    time.sleep(1.1)
    report = lazy_sync(acme_copy.service, "acme", workspace)
    assert (report.changed, report.deleted, db.total_changes) == (0, 0, before)
    assert acme_copy.sql("SELECT value FROM meta WHERE key = 'vector_epoch'")[0][0] == epoch
    with (acme_copy.repo() / "app" / "orders.py").open("a", encoding="utf-8") as handle:
        handle.write(CODE)
    assert lazy_sync(acme_copy.service, "acme", workspace).changed == 0
    time.sleep(1.1)
    assert lazy_sync(acme_copy.service, "acme", workspace).changed == 1
    assert acme_copy.sql("SELECT COUNT(*) FROM jobs WHERE kind = 'embed'")[0][0] == 1
