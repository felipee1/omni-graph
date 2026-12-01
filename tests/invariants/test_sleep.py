from tests.conftest import Env

STATEMENT = "Order confirmation emails are sent only after the payment is captured."


def test_INV15_consolidation_without_replay_history_is_not_auto_applied(acme_copy: Env) -> None:
    report = acme_copy.cli("sleep", "--env", "acme")
    found = [o for o in report["operations"] if o["op"] == "CONSOLIDATE_SKILLS"]
    assert found and not any(o["auto"] for o in found) and report["batch_id"] is None
    queued = [i for i in acme_copy.call("omni_review_queue", kind="merges", limit=50)["items"] if i["op"] == "CONSOLIDATE_SKILLS"]
    assert queued and all(i["gates"]["G5"] == "no_history" and i["reason"] == "needs_approval" for i in queued)
    assert not acme_copy.sql("SELECT 1 FROM batches WHERE kind IN ('consolidation', 'sleep_diff')")


def test_INV20_snapshot_operation_whose_base_changed_is_requeued(acme_copy: Env) -> None:
    first = acme_copy.learn(STATEMENT, session="s-one")
    second = acme_copy.learn(STATEMENT, session="s-two")
    run = acme_copy.cli("sleep", "--env", "acme", "--prepare")
    assert [o["auto"] for o in run["operations"] if o["op"] == "MERGE_CLAIMS"] == [True]
    proposal = acme_copy.call("omni_propose_knowledge", draft={"statement": STATEMENT, "why": "a refund must stay possible"}, session_id="s-three")
    target = next(o for o in run["operations"] if o["op"] == "MERGE_CLAIMS")["members"][0]
    acme_copy.call("omni_commit_knowledge", proposal_id=proposal["proposal_id"], session_id="s-three", ops=[{"op": "ENHANCE", "target": target}])
    live = acme_copy.tool("omni_get", id=target)["revision"]["id"]
    applied = acme_copy.cli("sleep", "--env", "acme", "--apply", run["run_id"])
    assert applied["applied"] == [] and len(applied["requeued"]) == 1
    assert acme_copy.tool("omni_get", id=target)["revision"]["id"] == live
    assert {acme_copy.tool("omni_get", id=c)["state"] for c in (first, second)} <= {"proposed", "active"}
