import json

from tests.conftest import KEYS, ROOT, Env

SEEDS = {s["label"]: s for s in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8"))}


def rank_of(items: list[dict], node_id: str) -> int:
    return next((i for i, item in enumerate(items) if item["id"] == node_id), len(items))


def test_UC25_retrieval_alone_changes_no_trust_and_no_rank(acme_copy: Env) -> None:
    key = KEYS["UC25"]
    claim = acme_copy.learn(SEEDS[key["claim"]]["statement"], SEEDS[key["claim"]]["anchors"][0])
    before = acme_copy.tool("omni_get", id=claim)["trust"]
    ranks = []
    for _ in range(key["briefs"]):
        found = acme_copy.call("omni_search", query=key["query"])["items"]
        acme_copy.call("omni_brief", query=key["query"])
        ranks.append(rank_of(found, claim))
    assert acme_copy.tool("omni_get", id=claim)["trust"] == before
    assert len(set(ranks)) == 1


def test_UC26_incorrect_verdict_lowers_trust_without_deleting(acme_copy: Env) -> None:
    key = KEYS["UC26"]
    doubted = acme_copy.learn(SEEDS[key["claim"]]["statement"], SEEDS[key["claim"]]["anchors"][0], session="s-a")
    trusted = acme_copy.learn(SEEDS[key["claim"]]["statement"], SEEDS[key["claim"]]["anchors"][0], session="s-b", confirmed=True)
    before = acme_copy.tool("omni_get", id=doubted)["trust"]["lower_bound"]
    brief = acme_copy.call("omni_brief", query=key["query"], session_id="s-user")
    acme_copy.tool("omni_feedback", retrieval_id=brief["retrieval_id"], session_id="s-user",
                   verdicts=[{"item_id": doubted, "verdict": "incorrect", "note": "billing also reads line_count"}])
    after = acme_copy.tool("omni_get", id=doubted)
    assert after["trust"]["lower_bound"] < before
    assert after["state"] in {"proposed", "active"}
    found = acme_copy.call("omni_search", query=key["query"])["items"]
    assert rank_of(found, doubted) > rank_of(found, trusted)


def test_UC27_user_confirmation_verifies_and_agent_claims_need_two_sessions(acme_copy: Env) -> None:
    confirmed = acme_copy.learn(SEEDS["L4"]["statement"], SEEDS["L4"]["anchors"][0], confirmed=True)
    assert acme_copy.tool("omni_get", id=confirmed)["trust"]["verified"]
    agent = acme_copy.learn(SEEDS[KEYS["UC27"]["claim"]]["statement"], SEEDS[KEYS["UC27"]["claim"]]["anchors"][0], session="s-agent")
    brief = acme_copy.call("omni_brief", query=SEEDS["L3"]["statement"])
    for _ in range(20):
        acme_copy.call("omni_feedback", retrieval_id=brief["retrieval_id"], session_id="s-one", verdicts=[{"item_id": agent, "verdict": "helpful"}])
    assert not acme_copy.tool("omni_get", id=agent)["trust"]["verified"]
    for index in range(15):
        acme_copy.call("omni_feedback", retrieval_id=brief["retrieval_id"], session_id=f"s-{index}",
                       verdicts=[{"item_id": agent, "verdict": "helpful"}])
    assert acme_copy.tool("omni_get", id=agent)["trust"]["verified"]


def test_UC28_unanchored_evidence_decays_and_rule_files_do_not(acme_copy: Env) -> None:
    key = KEYS["UC28"]
    claim = acme_copy.learn(key["claim"], subtype="fact", confirmed=True)
    fresh = acme_copy.tool("omni_get", id=claim)["trust"]
    rule = acme_copy.tool("omni_get", id=key["rule"])["trust"]
    acme_copy.advance(key["days"])
    aged = acme_copy.tool("omni_get", id=claim)["trust"]
    assert aged["lower_bound"] < fresh["lower_bound"]
    assert fresh["verified"] and not aged["verified"]
    assert acme_copy.tool("omni_get", id=key["rule"])["trust"] == rule
