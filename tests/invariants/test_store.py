import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

from tests.conftest import ROOT, Env


def residue(env: Env, node_ids: list[str]) -> dict[str, int]:
    marks = ",".join("?" * len(node_ids))
    chunks = env.sql(f"SELECT c.rid FROM chunks c JOIN node_revisions r ON r.id = c.revision_id WHERE r.node_id IN ({marks})", *node_ids)
    edges = env.sql(f"SELECT id FROM edges WHERE src IN ({marks}) OR dst IN ({marks})", *node_ids, *node_ids)
    fts = env.sql(f"SELECT rowid FROM chunks_fts WHERE rowid IN ({','.join(str(c[0]) for c in chunks) or '0'})")
    return {"chunks": len(chunks), "edges": len(edges), "fts": len(fts)}


def file_node_ids(env: Env, project: str, path: str) -> list[str]:
    return [r[0] for r in env.sql("SELECT id FROM nodes WHERE canonical_key LIKE ?", f"{project}:{path}%")]


def assert_healthy(env: Env) -> None:
    report = env.cli("doctor", "--env", "acme")
    assert report["findings"] == []
    chunks = env.sql("SELECT COUNT(*) FROM chunks")[0][0]
    assert env.sql("SELECT COUNT(*) FROM chunks_fts")[0][0] == chunks


def test_INV01_deleted_file_leaves_no_derived_rows(acme_copy: Env) -> None:
    ids = file_node_ids(acme_copy, "billing-worker", "worker/invoices.py")
    assert residue(acme_copy, ids)["chunks"] > 0
    (acme_copy.repo("billing-worker") / "worker" / "invoices.py").unlink()
    acme_copy.cli("sync", "--env", "acme")
    assert residue(acme_copy, ids) == {"chunks": 0, "edges": 0, "fts": 0}
    marks = ",".join("?" * len(ids))
    assert {r[0] for r in acme_copy.sql(f"SELECT state FROM nodes WHERE id IN ({marks})", *ids)} == {"tombstoned"}
    assert not acme_copy.sql(f"SELECT 1 FROM chunk_vectors v JOIN chunks c ON c.rid = v.chunk_rid JOIN node_revisions r"
                             f" ON r.id = c.revision_id WHERE r.node_id IN ({marks})", *ids)
    assert_healthy(acme_copy)


def test_INV02_edited_section_serves_only_the_new_revision(acme_copy: Env) -> None:
    key = "doc:billing-worker/docs/runbook.md#Billing worker runbook>Due dates"
    node = acme_copy.node(key)
    acme_copy.edit("billing-worker/docs/runbook.md", "Invoices are due 14 days after issue.", "Invoices are due on the zephyrine day.")
    acme_copy.cli("sync", "--env", "acme")
    after = acme_copy.node(key)
    assert node is not None and after is not None and after["id"] == node["id"]
    assert after["current_rev"] != node["current_rev"]
    assert acme_copy.sql("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH 'zephyrine'")
    assert not acme_copy.sql("SELECT c.rid FROM chunks c WHERE c.revision_id = ?", node["current_rev"])
    assert_healthy(acme_copy)


def test_INV05_renamed_file_without_edits_keeps_ids(acme_copy: Env) -> None:
    before = {r["title"]: r["id"] for r in acme_copy.sql("SELECT id, title FROM nodes WHERE canonical_key LIKE 'doc:billing-worker/docs/runbook.md#%'")}
    runbook = acme_copy.repo("billing-worker") / "docs"
    (runbook / "runbook.md").rename(runbook / "operations.md")
    acme_copy.cli("sync", "--env", "acme")
    after = {r["title"]: r["id"] for r in acme_copy.sql("SELECT id, title FROM nodes WHERE state = 'active'"
                                                        " AND canonical_key LIKE 'doc:billing-worker/docs/operations.md#%'")}
    assert after == before


def test_INV06_unchanged_input_writes_zero_rows(acme_copy: Env) -> None:
    first = acme_copy.checkpoint_hash()
    target = acme_copy.repo("orders-api") / "app" / "orders.py"
    os.utime(target, (time.time() + 5, time.time() + 5))
    acme_copy.cli("sync", "--env", "acme")
    acme_copy.cli("sync", "--env", "acme")
    assert acme_copy.checkpoint_hash() == first


def test_INV07_removed_project_leaves_no_rows(acme_copy: Env) -> None:
    project = acme_copy.sql("SELECT id FROM projects WHERE name = 'analytics'")[0][0]
    acme_copy.cli("remove", "analytics", "--env", "acme")
    for table in ("nodes", "extraction_units"):
        assert not acme_copy.sql(f"SELECT 1 FROM {table} WHERE project_id = ?", project)
    assert not acme_copy.sql("SELECT 1 FROM nodes WHERE canonical_key LIKE 'analytics:%' OR canonical_key LIKE 'doc:analytics/%'")
    assert not acme_copy.sql("SELECT 1 FROM projects WHERE id = ?", project)
    assert_healthy(acme_copy)


def scale_repos(target: Path) -> list[Path]:
    subprocess.run([sys.executable, str(ROOT / "fixtures" / "scale" / "generate.py"), str(target), "--repos", "2", "--modules", "60",
                    "--functions", "20", "--sections", "50"], check=True)
    return sorted(p for p in target.iterdir() if p.is_dir())


def killed_sync(env: Env, repos: list[Path]) -> None:
    environment = dict(os.environ, OMNI_HOME=str(env.home))
    process = subprocess.Popen([sys.executable, "-m", "omni.cli", "add", *map(str, repos), "--env", "acme"], env=environment)
    deadline = time.time() + 120
    while time.time() < deadline and process.poll() is None:
        count = env.sql("SELECT COUNT(*) FROM extraction_units u JOIN projects p ON p.id = u.project_id WHERE p.name LIKE 'svc-%'")[0][0]
        if count >= 10:
            break
        time.sleep(0.05)
    children = psutil.Process(process.pid).children(recursive=True)
    for child in children:
        child.kill()
    process.kill()
    process.wait()
    psutil.wait_procs(children, timeout=10)


def test_INV11_killed_reconciliation_leaves_a_consistent_database_and_resumes(acme_copy: Env, tmp_path: Path) -> None:
    repos = scale_repos(tmp_path / "scale")
    killed_sync(acme_copy, repos)
    partial = acme_copy.sql("SELECT COUNT(*) FROM extraction_units u JOIN projects p ON p.id = u.project_id WHERE p.name LIKE 'svc-%'")[0][0]
    assert partial < 2 * 61 + 2 * 2
    assert_healthy(acme_copy)
    early = [r[0] for r in acme_copy.sql("SELECT u.id FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                                         " WHERE p.name LIKE 'svc-%' AND u.role = 'code' AND u.locator LIKE 'app/module_%'")]
    acme_copy.cli("add", *map(str, repos), "--env", "acme")
    assert early and all(acme_copy.sql("SELECT 1 FROM edge_evidence WHERE unit_id = ? AND producer = 'resolver'", unit) for unit in early)
    assert acme_copy.sql("SELECT value FROM meta WHERE key = 'pending_links'")[0][0] == 0
    done = acme_copy.sql("SELECT COUNT(*) FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                         " WHERE p.name LIKE 'svc-%' AND u.state = 'active'")[0][0]
    assert done == 2 * (60 + 2)
    assert_healthy(acme_copy)


def test_INV16_vector_matrix_matches_storage_after_a_kill(acme_copy: Env, tmp_path: Path) -> None:
    killed_sync(acme_copy, scale_repos(tmp_path / "scale"))
    report = acme_copy.cli("doctor", "--env", "acme")
    assert not [f for f in report["findings"] if "vector" in f]
    chunks = acme_copy.sql("SELECT COUNT(*) FROM chunks c JOIN node_revisions r ON r.id = c.revision_id JOIN nodes n ON n.id = r.node_id"
                           " WHERE n.searchable = 1")[0][0]
    assert acme_copy.sql("SELECT COUNT(*) FROM chunk_vectors")[0][0] == chunks


def test_INV17_tombstoned_symbol_loses_chunks_fts_vectors_and_edges(acme_copy: Env) -> None:
    node = acme_copy.node("orders-api:app/orders.py#mark_order_paid")
    assert node is not None and residue(acme_copy, [node["id"]])["edges"] > 0
    text = (acme_copy.repo() / "app" / "orders.py").read_text(encoding="utf-8")
    (acme_copy.repo() / "app" / "orders.py").write_text(text.split("\n\ndef mark_order_paid")[0] + "\n", encoding="utf-8")
    acme_copy.cli("sync", "--env", "acme")
    assert residue(acme_copy, [node["id"]]) == {"chunks": 0, "edges": 0, "fts": 0}
    assert acme_copy.node("orders-api:app/orders.py#mark_order_paid")["state"] == "tombstoned"
    assert_healthy(acme_copy)


def test_INV19_title_change_rewrites_fts_rows(acme_copy: Env) -> None:
    acme_copy.edit("orders-api/.omni/rules/money.md", "title: Money is rounded with round_cents", "title: Cents are rounded half-up")
    acme_copy.cli("sync", "--env", "acme")
    node = acme_copy.node("rule:orders-api/.omni/rules/money.md")
    assert node is not None and node["title"] == "Cents are rounded half-up"
    rows = acme_copy.sql("SELECT f.title FROM chunks_fts f JOIN chunks c ON c.rid = f.rowid WHERE c.revision_id = ?", node["current_rev"])
    assert rows and {r[0] for r in rows} == {"Cents are rounded half-up"}
