import json
from typing import Any

import pytest

from omni.envs import ToolError
from tests.conftest import KEYS, ROOT, Env

SKILLS = KEYS["UC29"]["skills"]
SEEDS = {s["label"]: s for s in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8"))}
GRAPH = ("extraction_units", "node_revisions", "nodes", "chunks", "chunk_vectors", "edges", "edge_evidence", "aliases", "link_candidates")


def skill_files(env: Env) -> dict[str, bytes]:
    root = env.home / "global" / "sources"
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.md") if "skills" in p.parts}


def graph_rows(env: Env) -> dict[str, list[tuple[Any, ...]]]:
    rows = {table: sorted(tuple(r) for r in env.sql(f"SELECT * FROM {table}")) for table in GRAPH}
    return rows | {"chunks_fts": sorted(tuple(r) for r in env.sql("SELECT rowid, * FROM chunks_fts"))}


def consolidations(env: Env) -> list[dict[str, Any]]:
    env.cli("sleep", "--env", "acme")
    return [i for i in env.call("omni_review_queue", kind="merges", limit=50)["items"] if i["op"] == "CONSOLIDATE_SKILLS"]


def test_UC29_sleep_proposes_one_consolidation_and_rejects_invented_references(acme_copy: Env) -> None:
    files, rows = skill_files(acme_copy), graph_rows(acme_copy)
    found = consolidations(acme_copy)
    assert len(found) == 1 and sorted(found[0]["keys"]) == sorted(SKILLS)
    assert found[0]["diff"].startswith("---") and found[0]["diff"].count("archived: ") == len(SKILLS) - 1
    assert skill_files(acme_copy) == files and graph_rows(acme_copy) == rows
    bad = found[0]["content"].replace("app/routes.py", KEYS["UC29"]["invented_reference"])
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_commit_knowledge", proposal_id=found[0]["job"], ops=[{"op": "APPROVE", "content": bad}])
    assert error.value.code == "gate_rejected" and KEYS["UC29"]["invented_reference"] in error.value.message
    assert skill_files(acme_copy) == files and graph_rows(acme_copy) == rows


def test_UC30_rollback_restores_skill_files_and_rows_exactly(acme_copy: Env) -> None:
    proposal = consolidations(acme_copy)[0]
    files, rows = skill_files(acme_copy), graph_rows(acme_copy)
    conflicting = proposal["content"] + "\n## Money\n\nAlways call round() on floats for money amounts.\n"
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_commit_knowledge", proposal_id=proposal["job"], ops=[{"op": "APPROVE", "content": conflicting}])
    assert error.value.code == "conflict_flagged" and "round()" in error.value.message
    assert skill_files(acme_copy) == files and graph_rows(acme_copy) == rows
    result = acme_copy.call("omni_commit_knowledge", proposal_id=proposal["job"],
                            ops=[{"op": "APPROVE", "content": conflicting, "override": True}])
    assert result["gates"]["override"] and result["gates"]["G3_conflicts"]
    assert skill_files(acme_copy) != files and graph_rows(acme_copy) != rows
    assert acme_copy.node(SKILLS[1])["state"] == "tombstoned" or acme_copy.node(proposal["keys"][1])["state"] == "tombstoned"
    acme_copy.cli("rollback", result["batch_id"], "--env", "acme")
    assert skill_files(acme_copy) == files
    assert graph_rows(acme_copy) == rows


def test_UC31_merge_of_a_claim_marked_stale_during_the_run_is_requeued(acme_copy: Env) -> None:
    seed = SEEDS[KEYS["UC31"]["claim"]]
    first = acme_copy.learn(seed["statement"], seed["anchors"][0], session="s-one")
    second = acme_copy.learn(seed["statement"], seed["anchors"][0], session="s-two")
    run = acme_copy.cli("sleep", "--env", "acme", "--prepare")
    merges = [o for o in run["operations"] if o["op"] == "MERGE_CLAIMS" and set(o["members"]) == {first, second}]
    assert len(merges) == 1 and merges[0]["auto"]
    acme_copy.edit("orders-api/app/events.py", "    _publisher = publisher\n", "    _publisher = publisher if publisher is not None else _publisher\n")
    acme_copy.cli("sync", "--env", "acme")
    applied = acme_copy.cli("sleep", "--env", "acme", "--apply", run["run_id"])
    assert applied["applied"] == [] and len(applied["requeued"]) == 1
    assert {acme_copy.tool("omni_get", id=c)["state"] for c in (first, second)} == {"stale"}
    queue = acme_copy.call("omni_review_queue", kind="merges", limit=50)["items"]
    assert [i["reason"] for i in queue if i["op"] == "MERGE_CLAIMS" and set(i["members"]) == {first, second}] == ["base_changed"]


def test_UC32_missing_feedback_becomes_a_candidate_benchmark_case(acme_copy: Env) -> None:
    key = KEYS["UC32"]
    brief = acme_copy.call("omni_brief", query=key["query"], session_id="s-uc32")
    acme_copy.call("omni_feedback", retrieval_id=brief["retrieval_id"], session_id="s-uc32",
                   verdicts=[{"item_id": key["expected"], "verdict": "missing", "note": key["note"]}])
    cases = [i for i in acme_copy.call("omni_review_queue", kind="jobs", limit=50)["items"] if i["kind"] == "benchmark_case"]
    assert [(c["query"], c["expected"], c["note"]) for c in cases] == [(key["query"], key["expected"], key["note"])]
